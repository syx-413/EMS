# -*- coding: utf-8 -*-
"""通用 Modbus RTU 协议栈离线测试，全部输入输出都由测试构造。"""

from __future__ import annotations

import errno
import struct
import unittest
from unittest.mock import patch

from protocols.cms_modbus import CmsModbusClient
from protocols.libmodbus import (
    EMBBADCRC,
    EMBBADSLAVE,
    EMBMDATA,
    EMBTIMEOUT,
    EMBXILADD,
    ModbusError,
    ModbusRtu,
    append_crc,
    bytes_to_registers,
    crc16_modbus,
    f32_to_registers,
    i32_to_registers,
    modbus_get_slave,
    modbus_new_rtu,
    modbus_read_registers,
    modbus_set_response_timeout,
    modbus_set_slave,
    modbus_strerror,
    registers_to_f32,
    registers_to_i32,
    registers_to_u32,
    u32_to_registers,
)


class FakeSerial:
    """模拟 pyserial 的最小接口，读写仅发生在内存中。"""

    # 预装设备应答，允许限制每次读出的字节数，并独立记录发送数据。
    def __init__(self, incoming: bytes = b"", chunk_size: int | None = None):
        self.incoming = bytearray(incoming)
        self.chunk_size = chunk_size
        self.written: list[bytes] = []
        self.timeout = 0.5
        self.is_open = True

    # 只取走实际返回的字节，输入耗尽时用空字节串模拟无数据。
    def read(self, size: int = 1) -> bytes:
        if not self.incoming:
            return b""
        length = size
        if self.chunk_size is not None:
            length = min(length, self.chunk_size)
        data = bytes(self.incoming[:length])
        del self.incoming[:length]
        return data

    # 按发送顺序保存不可变副本，供断言核对请求内容。
    def write(self, data: bytes) -> int:
        self.written.append(bytes(data))
        return len(data)

    # 内存中的写入立即完成，无需等待串口驱动刷新。
    def flush(self) -> None:
        pass

    # 预置字节代表下一次设备应答，故清理旧串口缓存时必须保留它们。
    def reset_input_buffer(self) -> None:
        pass

    # 只更新打开标志，供客户端判断连接是否仍可复用。
    def close(self) -> None:
        self.is_open = False


# 把站号和协议数据单元拼成带 CRC 的模拟应答。
def rtu(slave: int, pdu: bytes) -> bytes:
    return append_crc(bytes((slave,)) + pdu)


# 注入内存串口，按用例控制分段和回显，禁用与真实硬件有关的帧间等待。
def make_ctx(
    incoming: bytes = b"",
    timeout: float = 0.05,
    chunk_size: int | None = None,
    echo: bool = False,
) -> ModbusRtu:
    ctx = ModbusRtu("COM_TEST")
    ctx.set_slave(1)
    ctx.set_response_timeout(timeout)
    ctx.set_echo(echo)
    ctx.set_inter_frame_enabled(False)
    ctx._ser = FakeSerial(incoming, chunk_size)
    return ctx


# 从模拟串口读取最近一次实际发出的字节，避免只检查返回值。
def last_request(ctx: ModbusRtu) -> bytes:
    assert isinstance(ctx._ser, FakeSerial)
    return ctx._ser.written[-1]


# 验证通用 RTU 库的组帧、解码和错误映射。写操作仅在内存串口上测试。
class LibmodbusRtuTests(unittest.TestCase):
    # 对照已知 CMS 请求，分别检查 CRC 数值和发送时的低字节优先顺序。
    def test_crc_known_cms_request(self) -> None:
        request = bytes.fromhex("0103A6690014")
        self.assertEqual(crc16_modbus(request), 0x51B7)
        self.assertEqual(append_crc(request).hex(), "0103a6690014b751")
        self.assertTrue(append_crc(request).endswith(bytes.fromhex("B751")))

    # 核对 03H 请求的起始地址、数量和应答寄存器的字节序。
    def test_read_holding_registers(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("03041234ABCD")))
        self.assertEqual(ctx.read_registers(0xA669, 2), [0x1234, 0xABCD])
        self.assertTrue(last_request(ctx).hex().startswith("0103a6690002"))

    # 输入寄存器应该使用 04H，避免与结构相近的 03H 混淆。
    def test_read_input_registers(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("040400010002")))
        self.assertEqual(ctx.read_input_registers(0x10, 2), [1, 2])
        self.assertEqual(last_request(ctx)[1], 0x04)

    # 线圈从每个字节的最低位开始解包，跨字节后只保留请求的位数。
    def test_read_bits_lsb_first(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("0102A502")))
        self.assertEqual(ctx.read_bits(0, 10), [1, 0, 1, 0, 0, 1, 0, 1, 0, 1])

    # 三个离散输入只取低三位，尾部的填充位不能当成额外输入。
    def test_read_input_bits(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("020105")))
        self.assertEqual(ctx.read_input_bits(0, 3), [1, 0, 1])

    # 强制每次只返回一个字节，验证接收端可以重新拼出完整报文。
    def test_partial_serial_reads_are_reassembled(self) -> None:
        response = rtu(1, bytes.fromhex("030400010002"))
        ctx = make_ctx(response, chunk_size=1)
        self.assertEqual(ctx.read_registers(0, 2), [1, 2])

    # 用模拟回执检查单寄存器写请求的地址和 16 位数值。
    def test_write_single_register(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("0600101234")))
        self.assertEqual(ctx.write_register(0x10, 0x1234), 1)
        self.assertTrue(last_request(ctx).hex().startswith("010600101234"))

    # 核对单线圈置位的协议编码为 FF00。
    def test_write_single_coil(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("050020FF00")))
        self.assertEqual(ctx.write_bit(0x20, True), 1)
        self.assertEqual(last_request(ctx)[0:6].hex(), "01050020ff00")

    # 核对多寄存器请求同时包含寄存器数量、字节数与按序排列的数据。
    def test_write_multiple_registers(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("1000100002")))
        self.assertEqual(ctx.write_registers(0x10, [0x1234, 0xABCD]), 2)
        self.assertTrue(
            last_request(ctx).hex().startswith("011000100002041234abcd")
        )

    # 检查三个线圈打包到一个字节后的位序与有效数量。
    def test_write_multiple_coils(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("0F00200003")))
        self.assertEqual(ctx.write_bits(0x20, [1, 0, 1]), 3)
        self.assertTrue(last_request(ctx).hex().startswith("010f002000030105"))

    # 设备拒绝地址时应同时保留异常码、库错误号和中文解释。
    def test_exception_response_is_mapped(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("8302")))
        with self.assertRaises(ModbusError) as caught:
            ctx.read_registers(0, 1)
        self.assertEqual(caught.exception.errno, EMBXILADD)
        self.assertEqual(caught.exception.exception_code, 2)
        self.assertIn("非法数据地址", str(caught.exception))
        self.assertEqual(modbus_strerror(EMBXILADD), "非法数据地址")

    # 只翻转校验字段，验证损坏报文会单独归类为 CRC 错误。
    def test_bad_crc_is_rejected(self) -> None:
        response = bytearray(rtu(1, bytes.fromhex("030400010002")))
        response[-1] ^= 0xFF
        ctx = make_ctx(bytes(response))
        with self.assertRaises(ModbusError) as caught:
            ctx.read_registers(0, 2)
        self.assertEqual(caught.exception.errno, EMBBADCRC)

    # 应答即使校验正确也必须来自请求指向的设备。
    def test_wrong_slave_is_rejected(self) -> None:
        ctx = make_ctx(rtu(2, bytes.fromhex("030400010002")))
        with self.assertRaises(ModbusError) as caught:
            ctx.read_registers(0, 2)
        self.assertEqual(caught.exception.errno, EMBBADSLAVE)

    # 模拟串口始终无数据时，读取应按配置超时并返回对应错误号。
    def test_timeout(self) -> None:
        ctx = make_ctx(b"", timeout=0.01)
        with self.assertRaises(ModbusError) as caught:
            ctx.read_registers(0, 1)
        self.assertEqual(caught.exception.errno, EMBTIMEOUT)

    # 请求三个寄存器却仅收到两个时，不能把短数据交给调用方。
    def test_byte_count_mismatch(self) -> None:
        ctx = make_ctx(rtu(1, bytes.fromhex("030400010002")))
        with self.assertRaises(ModbusError) as caught:
            ctx.read_registers(0, 3)
        self.assertEqual(caught.exception.errno, EMBMDATA)

    # 模拟先收到本机发送内容再收到设备回复，启用回显处理后应只解析后者。
    def test_local_echo(self) -> None:
        request = append_crc(bytes.fromhex("010300000002"))
        response = rtu(1, bytes.fromhex("030400010002"))
        ctx = make_ctx(request + response, echo=True)
        self.assertEqual(ctx.read_registers(0, 2), [1, 2])

    # 站号 0 的广播没有应答，发送完成后无需进入等待逻辑。
    def test_broadcast_write_does_not_wait_for_response(self) -> None:
        ctx = make_ctx(b"", timeout=0.01)
        ctx.set_slave(0)
        self.assertEqual(ctx.write_register(0x10, 0x1234), 1)
        self.assertEqual(last_request(ctx)[0], 0)

    # 通过兼容 libmodbus 风格的函数接口检查上下文配置和读数。
    def test_c_style_api(self) -> None:
        ctx = modbus_new_rtu("COM_TEST")
        modbus_set_slave(ctx, 1)
        modbus_set_response_timeout(ctx, 0.05)
        ctx._ser = FakeSerial(rtu(1, bytes.fromhex("0304000A000B")))
        self.assertEqual(modbus_get_slave(ctx), 1)
        self.assertEqual(modbus_read_registers(ctx, 0x20, 2), [10, 11])

    # 走 CMS 客户端的串口路径，只替换底层串口对象，核对 20 个原始值和请求帧。
    def test_cms_client_uses_new_rtu_stack(self) -> None:
        raw = [
            0x0005,
            0,
            50,
            760,
            0,
            25,
            22,
            3,
            2650,
            2630,
            20,
            850,
            600,
            200,
            250,
            100,
            120,
            0,
            0,
            1500,
        ]
        payload = struct.pack(">20H", *raw)
        response = rtu(1, bytes((0x03, len(payload))) + payload)
        fake = FakeSerial(response)
        client = CmsModbusClient(port="COM_TEST", simulate=False, timeout=0.05)

        with patch("protocols.libmodbus._load_serial") as load_serial:
            load_serial.return_value.Serial.return_value = fake
            data = client.read_all()

        self.assertIsNotNone(data)
        assert data is not None
        self.assertEqual(data.raw, raw)
        self.assertEqual(data.source, "real")
        self.assertEqual(client.ok_count, 1)
        self.assertEqual(fake.written[0].hex(), "0103a6690014b751")
        client.close()

    # 分别模拟端口消失、权限不足和端口忙，错误说明应给出相应提示且只出现一次端口名。
    def test_serial_open_failures_explain_how_to_reconnect(self) -> None:
        for port, code, detail in (
            ("/dev/pts/4", errno.ENOENT, "更新路径"),
            ("/dev/ttyUSB0", errno.ENOENT, "重新选择串口"),
            ("COM3", errno.EACCES, "检查串口权限"),
            ("COM3", errno.EBUSY, "串口正被占用"),
        ):
            with self.subTest(port=port, code=code), patch("protocols.libmodbus._load_serial") as serial:
                serial.return_value.Serial.side_effect = OSError(code, "error")
                client = CmsModbusClient(port=port, simulate=False)
                self.assertIsNone(client.read_all())
                self.assertIn(detail, client.last_error)
                self.assertEqual(client.last_error.count(port), 1)

    # 分别检查有符号和无符号 32 位数，并验证交换寄存器顺序后仍可正确还原。
    def test_32_bit_encoders_round_trip(self) -> None:
        signed = -123456
        self.assertEqual(registers_to_i32(i32_to_registers(signed)), signed)
        unsigned = 0xFEDCBA98
        self.assertEqual(registers_to_u32(u32_to_registers(unsigned)), unsigned)
        swapped = i32_to_registers(signed, word_order="little")
        self.assertEqual(registers_to_i32(swapped, word_order="little"), signed)
        self.assertNotEqual(swapped, i32_to_registers(signed))

    # 先核对已知单精度浮点值的位模式，再检查两种寄存器顺序的往返转换。
    def test_float_encoder_round_trip(self) -> None:
        value = 123.5
        regs = f32_to_registers(value)
        self.assertEqual(regs, [0x42F7, 0x0000])
        self.assertEqual(registers_to_f32(regs), value)
        self.assertAlmostEqual(
            registers_to_f32(
                f32_to_registers(value, word_order="little"),
                word_order="little",
            ),
            value,
        )

    # 字节序作用于单个 16 位寄存器内部，切换后两个寄存器本身的位置应保持不变。
    def test_register_byte_helpers(self) -> None:
        self.assertEqual(bytes_to_registers(bytes.fromhex("1234ABCD")), [0x1234, 0xABCD])
        self.assertEqual(
            bytes_to_registers(bytes.fromhex("3412CDAB"), byte_order="little"),
            [0x1234, 0xABCD],
        )


if __name__ == "__main__":
    unittest.main()
