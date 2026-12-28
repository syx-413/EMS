# -*- coding: utf-8 -*-
"""纯 Python Modbus RTU 主站（libmodbus 风格接口）。

串口通信需要 pyserial。离线编解码和 CRC 校验只用 Python 标准库。
本库支持 01H、02H、03H、04H、05H、06H、0FH、10H。
EMS 的 CMS 和 PCS 客户端仅使用其中的 03H 和 04H 读请求。

以下两段示例均按 CMS 的默认通信参数读取数据。请先确认串口名和波特率。
    from protocols.libmodbus import ModbusRtu
    ctx = ModbusRtu("COM3", 115200, "N", 8, 1)
    ctx.set_slave(1)
    ctx.set_response_timeout(0.5)
    ctx.set_debug(True)
    with ctx:
        regs = ctx.read_registers(0xA669, 20)

采用兼容 libmodbus 命名方式的函数时，寄存器列表由读取函数直接返回。

    from protocols import libmodbus as mb

    ctx = mb.modbus_new_rtu("COM3", 115200, "N", 8, 1)
    mb.modbus_set_slave(ctx, 1)
    mb.modbus_set_response_timeout(ctx, 0.5)
    mb.modbus_connect(ctx)
    try:
        regs = mb.modbus_read_registers(ctx, 0xA669, 20)
    finally:
        mb.modbus_close(ctx)

通信失败会抛出 ModbusError，可通过异常的 errno 和 modbus_strerror 查询错误说明。
参数检查还可能抛出 ValueError。
"""

from __future__ import annotations

import errno
import math
import struct
import time
from typing import Any, Iterable, Literal, Optional, Sequence


# ---------------- libmodbus 兼容错误码 ----------------
MODBUS_ENOBASE = 112345678

EMBXILFUN         = MODBUS_ENOBASE + 0x01         # 非法功能码
EMBXILADD         = MODBUS_ENOBASE + 0x02         # 非法数据地址
EMBXILVAL         = MODBUS_ENOBASE + 0x03         # 非法数据值
EMBXSFAIL         = MODBUS_ENOBASE + 0x04         # 从站设备故障
EMBXACK           = MODBUS_ENOBASE + 0x05         # 确认
EMBXSBUSY         = MODBUS_ENOBASE + 0x06         # 从站设备忙
EMBXNEGP          = MODBUS_ENOBASE + 0x07         # 否定确认
EMBXGATEWAYPATH   = MODBUS_ENOBASE + 0x0A         # 网关路径不可用
EMBXGATEWAYTARGET = MODBUS_ENOBASE + 0x0B         # 网关目标设备无响应

EMBBADCRC         = MODBUS_ENOBASE + 0x10         # CRC 校验失败
EMBBADDATA        = MODBUS_ENOBASE + 0x11         # 数据内容不合法
EMBBADEXC         = MODBUS_ENOBASE + 0x12         # 意外的异常响应
EMBUNKEXC         = MODBUS_ENOBASE + 0x13         # 未知异常码
EMBMDATA          = MODBUS_ENOBASE + 0x14         # 数据长度不符
EMBBADSLAVE       = MODBUS_ENOBASE + 0x15         # 响应从站地址不符
EMBTIMEOUT        = MODBUS_ENOBASE + 0x16         # 响应超时
EMBUNKNOWN        = MODBUS_ENOBASE + 0x17         # 其他错误

_ERROR_TEXT = {
    EMBXILFUN: "非法功能码",
    EMBXILADD: "非法数据地址",
    EMBXILVAL: "非法数据值",
    EMBXSFAIL: "从站设备故障",
    EMBXACK: "确认",
    EMBXSBUSY: "从站设备忙",
    EMBXNEGP: "否定确认",
    EMBXGATEWAYPATH: "网关路径不可用",
    EMBXGATEWAYTARGET: "网关目标设备无响应",
    EMBBADCRC: "CRC 校验失败",
    EMBBADDATA: "响应数据不合法",
    EMBBADEXC: "意外的异常响应",
    EMBUNKEXC: "未知异常码",
    EMBMDATA: "数据长度不符",
    EMBBADSLAVE: "响应从站地址不符",
    EMBTIMEOUT: "响应超时",
    EMBUNKNOWN: "未知错误",
}

_EXCEPTION_TEXT = {
    0x01: "非法功能码",
    0x02: "非法数据地址",
    0x03: "非法数据值",
    0x04: "从站设备故障",
    0x05: "确认",
    0x06: "从站设备忙",
    0x07: "否定确认",
    0x08: "存储奇偶校验错误",
    0x0A: "网关路径不可用",
    0x0B: "网关目标设备无响应",
}


def modbus_strerror(errno: int) -> str:
    """对应 C 版 modbus_strerror()。"""
    return _ERROR_TEXT.get(errno, f"未知错误({errno})")


class ModbusError(Exception):
    """Modbus 通信错误;"""

    def __init__(
        self,
        message: str,
        errno: int = EMBUNKNOWN,
        exception_code: Optional[int] = None,
    ) -> None:
        """errno 是本库错误编号,exception_code 仅在收到从站异常响应时携带原始异常码。"""
        super().__init__(message)
        self.errno = errno
        self.exception_code = exception_code

    def __str__(self) -> str:
        """提供可直接显示的错误描述，程序判断错误类型应使用错误编号。"""
        return str(self.args[0])


# ---------------- 协议常量 ----------------
FUNC_READ_COILS                 = 0x01
FUNC_READ_DISCRETE_INPUTS       = 0x02
FUNC_READ_HOLDING_REGISTERS     = 0x03
FUNC_READ_INPUT_REGISTERS       = 0x04
FUNC_WRITE_SINGLE_COIL          = 0x05
FUNC_WRITE_SINGLE_REGISTER      = 0x06
FUNC_WRITE_MULTIPLE_COILS       = 0x0F
FUNC_WRITE_MULTIPLE_REGISTERS   = 0x10

MAX_READ_BITS                   = 2000
MAX_READ_REGISTERS              = 125
MAX_WRITE_BITS                  = 1968
MAX_WRITE_REGISTERS             = 123


# ---------------- CRC 与基础编码 ----------------
# CRC 计算覆盖从站号、功能码及数据，不包含帧尾已有的 CRC。计算结果与线上低字节优先的次序分开处理。
def crc16_modbus(data: bytes) -> int:
    """计算 Modbus RTU CRC16,返回 16 位无符号整数。"""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def append_crc(frame_without_crc: bytes) -> bytes:
    """在帧尾追加 CRC16.低字节在前。"""
    crc = crc16_modbus(frame_without_crc)
    return frame_without_crc + bytes((crc & 0xFF, crc >> 8))


def verify_crc(frame: bytes) -> bool:
    """校验完整 RTU 帧（含末尾 2 字节 CRC)。"""
    if len(frame) < 4:
        return False
    expected = crc16_modbus(frame[:-2])
    received = frame[-2] | (frame[-1] << 8)
    return expected == received

# ---------------- 数据类型转换 ----------------
def u16(value: int) -> int:
    """截取低 16 位。若要求越界时报错，应使用 _check_word 校验。"""
    return value & 0xFFFF


def s16(value: int) -> int:
    """把 16 位寄存器值解释为有符号数。"""
    value = u16(value)
    return value - 0x10000 if value & 0x8000 else value


def registers_to_bytes(
    registers: Sequence[int], byte_order: str = "big"
) -> bytes:
    """寄存器列表 -> 字节串;byte_order 控制每个寄存器内部的高低字节。"""
    _check_order("byte_order", byte_order)
    out = bytearray()
    for reg in registers:
        value = _check_word(reg)
        if byte_order == "big":
            out.extend((value >> 8, value & 0xFF))
        else:
            out.extend((value & 0xFF, value >> 8))
    return bytes(out)

#---------------- 字节串 -> 寄存器列表 ----------------
def bytes_to_registers(data: bytes, byte_order: str = "big") -> list[int]:
    """字节串 -> 寄存器列表;len(data) 必须为偶数。"""
    _check_order("byte_order", byte_order)
    if len(data) % 2:
        raise ValueError("寄存器数据长度必须为偶数")
    regs: list[int] = []
    for i in range(0, len(data), 2):
        pair = data[i : i + 2]
        regs.append(int.from_bytes(pair, "big" if byte_order == "big" else "little"))
    return regs


def _check_order(name: str, value: str) -> None:
    """验证字序或字节序，避免拼写错误悄悄改变测量结果。"""
    if value not in ("big", "little"):
        raise ValueError(f"{name} 只能是 'big' 或 'little'")


def _validated_byte_order(value: str) -> Literal["big", "little"]:
    """将合法的字节序收窄为整数与字节串转换所接受的两种取值。"""
    _check_order("byte_order", value)
    return "big" if value == "big" else "little"


def _check_word(value: int) -> int:
    """校验单个原始寄存器只能包含 16 位无符号整数，越界直接报错。"""
    if not 0 <= int(value) <= 0xFFFF:
        raise ValueError(f"寄存器值超出 16 位范围: {value}")
    return int(value)


# ---------------- 32 位数据编码解码 ----------------
# word_order 指两个寄存器谁在前，byte_order 指每个寄存器内部的字节次序。两者可以独立交换。
def _decode_two_words(
    registers: Sequence[int], word_order: str, byte_order: str
) -> bytes:
    """先按字节序还原每个寄存器，再按字序拼成供 struct 解码的四个字节。"""
    _check_order("word_order", word_order)
    byte_order = _validated_byte_order(byte_order)
    if len(registers) != 2:
        raise ValueError("32 位数据必须正好占 2 个寄存器")
    first = _check_word(registers[0]).to_bytes(2, byte_order)
    second = _check_word(registers[1]).to_bytes(2, byte_order)
    return first + second if word_order == "big" else second + first


def _encode_two_words(raw: bytes, word_order: str, byte_order: str) -> list[int]:
    """将四字节数据拆成两个寄存器，与 _decode_two_words 的排列规则互逆。"""
    _check_order("word_order", word_order)
    byte_order = _validated_byte_order(byte_order)
    if len(raw) != 4:
        raise ValueError("内部错误：32 位编码必须为 4 字节")
    high = int.from_bytes(raw[:2], byte_order)
    low = int.from_bytes(raw[2:], byte_order)
    return [high, low] if word_order == "big" else [low, high]


def u32_to_registers(
    value: int, word_order: str = "big", byte_order: str = "big"
) -> list[int]:
    """无符号 32 位整数 -> 2 个寄存器。"""
    if not 0 <= int(value) <= 0xFFFFFFFF:
        raise ValueError(f"无符号 32 位值越界: {value}")
    return _encode_two_words(struct.pack(">I", int(value)), word_order, byte_order)


def registers_to_u32(
    registers: Sequence[int], word_order: str = "big", byte_order: str = "big"
) -> int:
    """2 个寄存器 -> 无符号 32 位整数。"""
    return struct.unpack(">I", _decode_two_words(registers, word_order, byte_order))[0]


def i32_to_registers(
    value: int, word_order: str = "big", byte_order: str = "big"
) -> list[int]:
    """有符号 32 位整数 -> 2 个寄存器。"""
    if not -0x80000000 <= int(value) <= 0x7FFFFFFF:
        raise ValueError(f"有符号 32 位值越界: {value}")
    return _encode_two_words(struct.pack(">i", int(value)), word_order, byte_order)


def registers_to_i32(
    registers: Sequence[int], word_order: str = "big", byte_order: str = "big"
) -> int:
    """2 个寄存器 -> 有符号 32 位整数。"""
    return struct.unpack(">i", _decode_two_words(registers, word_order, byte_order))[0]


def f32_to_registers(
    value: float, word_order: str = "big", byte_order: str = "big"
) -> list[int]:
    """IEEE-754 单精度浮点数 -> 2 个寄存器。"""
    return _encode_two_words(struct.pack(">f", float(value)), word_order, byte_order)


def registers_to_f32(
    registers: Sequence[int], word_order: str = "big", byte_order: str = "big"
) -> float:
    """2 个寄存器 -> IEEE-754 单精度浮点数。"""
    return struct.unpack(">f", _decode_two_words(registers, word_order, byte_order))[0]


# ---------------- 内部工具 ----------------
def _bits_to_bytes(values: Sequence[int]) -> bytes:
    """按地址升序从每个字节的最低位开始打包，末字节剩余位补零。"""
    out = bytearray((len(values) + 7) // 8)
    for index, value in enumerate(values):
        if value not in (0, 1, False, True):
            raise ValueError(f"线圈值只能是 0/1: {value}")
        if value:
            out[index >> 3] |= 1 << (index & 7)
    return bytes(out)


def _bytes_to_bits(data: bytes, count: int) -> list[int]:
    """仅解出请求的 count 位，忽略最后一个字节中的填充位。"""
    if len(data) * 8 < count:
        raise ModbusError(
            f"位数据长度不足: {len(data)} 字节，需要 {count} 位", EMBMDATA
        )
    return [(data[i >> 3] >> (i & 7)) & 1 for i in range(count)]


def _check_address(address: int) -> int:
    """检查报文中的 16 位起始偏移量。点表地址基准由具体设备的协议模块处理。"""
    if not 0 <= int(address) <= 0xFFFF:
        raise ValueError(f"寄存器/线圈地址超出范围: {address}")
    return int(address)


def _check_count(count: int, maximum: int, what: str) -> int:
    """用当前功能码的数量上限校验请求，禁止零长度读写。"""
    if not 1 <= int(count) <= maximum:
        raise ValueError(f"{what}数量必须在 1..{maximum}: {count}")
    return int(count)


def _load_serial() -> Any:
    """延迟加载 pyserial,让离线解析和模拟采集在没有串口依赖时也能使用。"""
    try:
        import serial  # pyright: ignore[reportMissingImports]
    except ImportError as exc:  # pragma: no cover - 部署环境缺少依赖时
        raise ModbusError(
            "未安装 pyserial: pip install pyserial", EMBUNKNOWN
        ) from exc
    return serial


# =====================================================================
#           上下文
# =====================================================================
class ModbusRtu:
    """Modbus RTU 主站上下文。

    libmodbus (C)                         本类 (Python)
    -----------------------------------   ------------------------------------
    ctx = modbus_new_rtu(dev,b,p,d,s)     ctx = ModbusRtu(dev, b, p, d, s)
    modbus_set_slave(ctx, 1)              ctx.set_slave(1)
    modbus_set_response_timeout(ctx,..)   ctx.set_response_timeout(0.5)
    modbus_set_debug(ctx, TRUE)           ctx.set_debug(True)
    modbus_connect(ctx)                   ctx.connect()
    modbus_flush(ctx)                     ctx.flush()
    modbus_read_registers(ctx,a,n,dst)    regs = ctx.read_registers(a, n)
    modbus_read_input_registers(...)      regs = ctx.read_input_registers(a, n)
    modbus_read_bits(ctx,a,n,dst)         bits = ctx.read_bits(a, n)
    modbus_read_input_bits(ctx,a,n,dst)   bits = ctx.read_input_bits(a, n)
    modbus_write_register(ctx,a,v)        ctx.write_register(a, v)
    modbus_write_registers(ctx,a,n,src)   ctx.write_registers(a, values)
    modbus_write_bit(ctx,a,v)             ctx.write_bit(a, v)
    modbus_write_bits(ctx,a,n,src)        ctx.write_bits(a, values)
    modbus_close(ctx); modbus_free(ctx)   ctx.close()

    另外提供 ctx.set_echo(True)，用于兼容部分 RS485 转换器把本机发送帧
    回显到接收端的情况。
    """

    # 同一串口上的事务应串行执行，避免不同请求清空彼此的输入或读走对方的响应。
    def __init__(
        self,
        device: str,
        baud: int = 9600,
        parity: str = "N",
        data_bit: int = 8,
        stop_bit: int = 1,
    ) -> None:
        """保存串口格式和超时设置，显式调用 connect 或进入 with 语句时才打开设备。"""
        parity = str(parity).upper()
        if not device:
            raise ValueError("串口设备名不能为空")
        if int(baud) <= 0:
            raise ValueError(f"波特率必须大于 0: {baud}")
        if parity not in ("N", "E", "O"):
            raise ValueError("parity 只能是 N / E / O")
        if int(data_bit) not in (5, 6, 7, 8):
            raise ValueError("data_bit 只能是 5 / 6 / 7 / 8")
        if int(stop_bit) not in (1, 2):
            raise ValueError("stop_bit 只能是 1 / 2")

        self.device = device
        self.baud = int(baud)
        self.parity = parity
        self.data_bit = int(data_bit)
        self.stop_bit = int(stop_bit)

        self._slave = 1
        self._response_timeout = 0.5
        self._debug = False
        self._echo = False
        self._inter_frame_enabled = True
        self._last_frame_end = 0.0
        self._ser: Optional[Any] = None
        self._read_cancelled = False

    # ---- 配置 ----
    def set_slave(self, slave: int) -> None:
        """对应 modbus_set_slave()；0 表示广播地址。"""
        if not 0 <= int(slave) <= 255:
            raise ValueError(f"从站地址必须在 0..255: {slave}")
        self._slave = int(slave)

    def get_slave(self) -> int:
        """返回请求中使用的站号，0 表示广播。"""
        return self._slave

    def set_response_timeout(self, seconds: float) -> None:
        """对应 modbus_set_response_timeout()，单位为秒。"""
        if not math.isfinite(float(seconds)) or float(seconds) <= 0:
            raise ValueError("响应超时必须是大于 0 的有限数值")
        self._response_timeout = float(seconds)

    def get_response_timeout(self) -> float:
        """返回等待整帧响应的超时设置，单位为秒。"""
        return self._response_timeout

    def set_debug(self, enabled: bool) -> None:
        """对应 modbus_set_debug()；打开后打印原始 TX/RX 帧。"""
        self._debug = bool(enabled)

    def set_echo(self, enabled: bool) -> None:
        """启用/关闭本机发送回显。部分 RS485 转换器需要打开。"""
        self._echo = bool(enabled)

    def set_inter_frame_enabled(self, enabled: bool) -> None:
        """是否在两次事务之间等待 RTU 3.5 字符静默时间。"""
        self._inter_frame_enabled = bool(enabled)

    @property
    def connected(self) -> bool:
        """仅判断本地串口是否打开。远端设备是否在线要根据有效响应判断。"""
        return self._ser is not None and bool(getattr(self._ser, "is_open", True))

    @property
    def inter_frame_delay(self) -> float:
        """根据起始位、数据位、校验位和停止位计算 3.5 个字符的发送时间，单位为秒。"""
        parity_bits = 0 if self.parity == "N" else 1
        bits_per_char = 1 + self.data_bit + parity_bits + self.stop_bit
        return 3.5 * bits_per_char / self.baud

    # ---- 连接与关闭 ----
    def connect(self) -> None:
        """按当前参数打开串口并清除残留输入。已打开时复用现有连接。"""
        if self.connected:
            return
        serial = _load_serial()
        try:
            self._ser = serial.Serial(
                port=self.device,
                baudrate=self.baud,
                bytesize=self.data_bit,
                parity=self.parity,
                stopbits=self.stop_bit,
                timeout=self._response_timeout,
                write_timeout=self._response_timeout,
            )
        except Exception as exc:
            self._ser = None
            code = getattr(exc, "errno", None)
            if code == errno.ENOENT and self.device.startswith("/dev/pts/"):
                reason = "虚拟串口不存在，请重新建立串口对并在串口配置中更新路径"
            elif code in (errno.ENOENT, errno.ENODEV):
                reason = "设备不存在，请检查连接并重新选择串口"
            elif code in (errno.EACCES, errno.EPERM):
                reason = "访问被拒绝，请检查串口权限或是否被其他程序占用"
            elif code == errno.EBUSY:
                reason = "串口正被占用，请先关闭占用该端口的程序"
            else:
                reason = str(exc)
            raise ModbusError(f"无法打开串口 {self.device}：{reason}", EMBUNKNOWN) from exc
        self._flush_input()

    def cancel_read(self) -> None:
        """由另一线程打断 pyserial 的等待，串口仍由读线程负责关闭。"""
        ser = self._ser
        if ser is not None:
            self._read_cancelled = True
            try:
                ser.cancel_read()
            except (AttributeError, OSError, TypeError):
                # 部分驱动不支持取消，或读取已结束且串口刚好关闭。
                pass

    def close(self) -> None:
        """解除串口引用并清除取消标记，允许在退出路径上重复调用。"""
        ser = self._ser
        self._ser = None
        self._read_cancelled = False
        if ser is not None:
            try:
                ser.close()
            except Exception:
                pass

    def flush(self) -> None:
        """对应 modbus_flush()：清空接收缓冲区。"""
        self._flush_input()

    def _flush_input(self) -> None:
        """尽量丢弃上次事务残留的字节。清空缓冲区不能替代对响应帧的校验。"""
        ser = self._ser
        if ser is None:
            return
        try:
            ser.reset_input_buffer()
        except Exception:
            pass

    def __enter__(self) -> "ModbusRtu":
        """进入上下文时连接，允许连续完成多次事务。"""
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        """无论请求是否抛出异常都释放串口，原异常继续交给调用者处理。"""
        self.close()

    # ---- 调试与发送 ----
    def _debug_frame(self, tag: str, frame: bytes) -> None:
        """调试模式按实际线序输出长度和十六进制内容，便于与串口抓取结果对照。"""
        if self._debug:
            print(f"{tag} [{len(frame)}]: {frame.hex(' ').upper()}", flush=True)

    def _wait_inter_frame(self) -> None:
        """仅等待尚未满足的帧间静默时间，首个请求无需等待。"""
        if not self._inter_frame_enabled or self._last_frame_end <= 0:
            return
        remaining = self._last_frame_end + self.inter_frame_delay - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)

    def _timeout_error(self, partial: bytes = b"") -> ModbusError:
        """构造带有本次分段读取结果的超时异常，便于区分无应答与半帧。"""
        detail = f"，已收到 {partial.hex(' ').upper()}" if partial else ""
        return ModbusError(
            f"等待响应超时 {self._response_timeout:.3f}s{detail}", EMBTIMEOUT
        )

    def _read_exact(self, size: int, deadline: float) -> bytes:
        """合并分段到达的字节，直到收齐 size 个字节或到达单调时钟的截止时间。"""
        ser = self._ser
        if ser is None:
            raise ModbusError("未连接，请先 connect()", EMBUNKNOWN)
        # 假设要收 8 个字节，串口可能分 3、2、3 个字节送来。
        # 每次 read 只取还缺的字节数，三次共用同一个截止时间。
        buf = bytearray()
        while len(buf) < size:
            # cancel_read 也可能返回半帧，不能继续等剩余字节到超时。
            if self._read_cancelled:
                raise ModbusError("串口读取已取消", EMBUNKNOWN)
            # 每次只等待剩余时间。若按分片重新计算完整超时，断续到达的数据会拖长整帧等待。
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise self._timeout_error(bytes(buf))
            try:
                ser.timeout = remaining
            except Exception:
                pass
            try:
                chunk = ser.read(size - len(buf))
            except Exception as exc:
                self.close()
                raise ModbusError(f"串口读取失败: {exc}", EMBUNKNOWN) from exc
            if not chunk:
                raise self._timeout_error(bytes(buf))
            buf.extend(chunk)
        return bytes(buf)

    def _write_request(self, frame: bytes) -> None:
        """发送完整 RTU 帧并等候发送缓冲区排空。短写时关闭连接并报告错误。"""
        ser = self._ser
        if ser is None:
            raise ModbusError("未连接，请先 connect()", EMBUNKNOWN)
        try:
            written = ser.write(frame)
            # 短写后的设备接收状态不确定，不在这里自动重发请求。
            if written != len(frame):
                raise OSError(f"仅写入 {written}/{len(frame)} 字节")
            ser.flush()
        except Exception as exc:
            self.close()
            raise ModbusError(f"串口写入失败: {exc}", EMBUNKNOWN) from exc

    # ---- 响应解析 ----
    def _exception_error(self, exception_code: int) -> ModbusError:
        """将从站异常码映射为库错误编号，同时保留原值供上层诊断。"""
        text = _EXCEPTION_TEXT.get(
            exception_code, f"未知异常码 0x{exception_code:02X}"
        )
        errno = (
            MODBUS_ENOBASE + exception_code
            if 0x01 <= exception_code <= 0x7F
            else EMBUNKEXC
        )
        return ModbusError(
            f"Modbus 异常响应 0x{exception_code:02X}: {text}",
            errno,
            exception_code=exception_code,
        )

    def _check_crc(self, frame: bytes) -> None:
        """按帧末尾两个字节校验完整性，失败时在异常中保留原始报文。"""
        if not verify_crc(frame):
            raise ModbusError(
                f"CRC 校验失败: {frame.hex(' ').upper()}", EMBBADCRC
            )

    def _recv_response(
        self, expected_function: int, expected_data_len: Optional[int]
    ) -> bytes:
        """区分异常帧、固定长度的写响应和带字节数的读响应，返回校验后的完整帧。"""
        # 帧头、长度、数据和 CRC 共用一个截止时间。
        deadline = time.monotonic() + self._response_timeout
        header = self._read_exact(2, deadline)
        slave, function = header

        if slave != self._slave:
            raise ModbusError(
                f"从站地址不符: 收到 {slave}, 期望 {self._slave}", EMBBADSLAVE
            )

        # 异常响应的功能码最高位置 1，随后的一个字节是异常码，不能当作数据长度。
        if function == (expected_function | 0x80):
            rest = self._read_exact(3, deadline)
            frame = header + rest
            self._debug_frame("RX", frame)
            self._check_crc(frame)
            raise self._exception_error(rest[0])

        if function != expected_function:
            raise ModbusError(
                f"功能码不符: 收到 0x{function:02X}, "
                f"期望 0x{expected_function:02X}",
                EMBBADEXC,
            )

        # 本库支持的写响应固定为 8 字节，已经读过从站和功能码，所以还需读取 6 字节。
        if expected_data_len is None:
            rest = self._read_exact(6, deadline)
            frame = header + rest
            self._debug_frame("RX", frame)
            self._check_crc(frame)
            return frame

        # 读响应的长度字段以字节计，不含地址、功能码、长度字段本身和末尾 CRC。
        byte_count_raw = self._read_exact(1, deadline)
        byte_count = byte_count_raw[0]
        if byte_count > 250:
            raise ModbusError(f"响应字节数不合法: {byte_count}", EMBMDATA)
        rest = self._read_exact(byte_count + 2, deadline)
        frame = header + byte_count_raw + rest
        self._debug_frame("RX", frame)
        self._check_crc(frame)
        if byte_count != expected_data_len:
            raise ModbusError(
                f"响应数据长度不符: 收到 {byte_count} 字节, "
                f"期望 {expected_data_len} 字节",
                EMBMDATA,
            )
        return frame

    # ---------------- 事务处理 ----------------
    def _transact(
        self, pdu: bytes, expected_data_len: Optional[int] = None
    ) -> bytes:
        """完成一次请求与响应，读取时返回纯数据区，写入时核对回显字段。调用方需串行调用。"""
        if not self.connected:
            raise ModbusError("未连接，请先 connect()", EMBUNKNOWN)
        if self._slave == 0 and expected_data_len is not None:
            raise ModbusError("广播地址不能用于读取", EMBBADSLAVE)

        request = append_crc(bytes((self._slave,)) + pdu)
        self._wait_inter_frame()
        self._flush_input()
        self._debug_frame("TX", request)

        try:
            self._write_request(request)
            # 回显模式会先读走与请求完全相同的帧。无回显的转换器若启用此项，会误把设备应答当成回显。
            if self._echo:
                echo_deadline = time.monotonic() + self._response_timeout
                echo = self._read_exact(len(request), echo_deadline)
                self._debug_frame("ECHO", echo)
                if echo != request:
                    raise ModbusError(
                        f"本机回显与请求不符: {echo.hex(' ').upper()}", EMBBADDATA
                    )

            # 广播写入没有响应。这里返回只代表本机发出了帧，不能据此确认某台设备已执行。
            if self._slave == 0:
                return b""

            response = self._recv_response(pdu[0], expected_data_len)
        finally:
            # 超时或校验失败也要更新帧间计时，防止紧接着发起下一次事务。
            self._read_cancelled = False
            self._last_frame_end = time.monotonic()

        if expected_data_len is not None:
            return response[3:-2]

        # 写单点时回显地址和值，写多点时只回显起始地址与数量，因此按响应长度截取请求前缀。
        body = response[1:-2]
        expected = pdu[: len(body)]
        if body != expected:
            raise ModbusError(
                f"写响应回显不符: 收到 {body.hex(' ').upper()}, "
                f"期望 {expected.hex(' ').upper()}",
                EMBBADDATA,
            )
        return body

    # ---- 读取线圈和寄存器 ----
    def read_bits(self, address: int, count: int) -> list[int]:
        """用 01H 读取连续线圈，按地址递增返回 count 个 0 或 1。"""
        address = _check_address(address)
        count = _check_count(count, MAX_READ_BITS, "线圈")
        pdu = bytes((FUNC_READ_COILS,)) + struct.pack(">HH", address, count)
        data = self._transact(pdu, (count + 7) // 8)
        return _bytes_to_bits(data, count)

    def read_input_bits(self, address: int, count: int) -> list[int]:
        """用 02H 读取离散输入，count 以位为单位，末字节的填充位会被丢弃。"""
        address = _check_address(address)
        count = _check_count(count, MAX_READ_BITS, "离散输入")
        pdu = bytes((FUNC_READ_DISCRETE_INPUTS,)) + struct.pack(
            ">HH", address, count
        )
        data = self._transact(pdu, (count + 7) // 8)
        return _bytes_to_bits(data, count)

    def read_registers(self, address: int, count: int) -> list[int]:
        """用 03H 读取保持寄存器，返回原始无符号值，正负号和倍率交给设备点表处理。"""
        address = _check_address(address)
        count = _check_count(count, MAX_READ_REGISTERS, "寄存器")
        pdu = bytes((FUNC_READ_HOLDING_REGISTERS,)) + struct.pack(
            ">HH", address, count
        )
        data = self._transact(pdu, count * 2)
        return list(struct.unpack(f">{count}H", data))

    def read_input_registers(self, address: int, count: int) -> list[int]:
        """用 04H 读取输入寄存器，address 是报文偏移，count 是寄存器个数。"""
        address = _check_address(address)
        count = _check_count(count, MAX_READ_REGISTERS, "寄存器")
        pdu = bytes((FUNC_READ_INPUT_REGISTERS,)) + struct.pack(
            ">HH", address, count
        )
        data = self._transact(pdu, count * 2)
        return list(struct.unpack(f">{count}H", data))

    # 下列写接口属于通用 RTU 库。当前 CMS 和 PCS 采集只调用上面的 03H、04H 读取接口。
    # ---- 写单点 ----
    def write_bit(self, address: int, value: int | bool) -> int:
        """用 05H 写单个线圈，布尔值转换为协议规定的 FF00 或 0000。"""
        address = _check_address(address)
        if value not in (0, 1, False, True):
            raise ValueError(f"线圈值只能是 0/1: {value}")
        raw_value = 0xFF00 if value else 0x0000
        pdu = bytes((FUNC_WRITE_SINGLE_COIL,)) + struct.pack(
            ">HH", address, raw_value
        )
        self._transact(pdu)
        return 1

    def write_register(self, address: int, value: int) -> int:
        """用 06H 写单个保持寄存器，值须在无符号 16 位范围内。"""
        address = _check_address(address)
        value = _check_word(value)
        pdu = bytes((FUNC_WRITE_SINGLE_REGISTER,)) + struct.pack(
            ">HH", address, value
        )
        self._transact(pdu)
        return 1

    # ---- 写多点 ----
    def write_bits(self, address: int, values: Iterable[int | bool]) -> int:
        """用 0FH 写多个连续线圈，返回发送的有效位数。"""
        address = _check_address(address)
        bits = list(values)
        count = _check_count(len(bits), MAX_WRITE_BITS, "线圈")
        payload = _bits_to_bytes(bits)
        pdu = (
            bytes((FUNC_WRITE_MULTIPLE_COILS,))
            + struct.pack(">HHB", address, count, len(payload))
            + payload
        )
        self._transact(pdu)
        return count

    def write_registers(self, address: int, values: Iterable[int]) -> int:
        """用 10H 写连续保持寄存器，发送前校验整组值，返回寄存器个数。"""
        address = _check_address(address)
        registers = [_check_word(value) for value in values]
        count = _check_count(len(registers), MAX_WRITE_REGISTERS, "寄存器")
        payload = b"".join(struct.pack(">H", value) for value in registers)
        pdu = (
            bytes((FUNC_WRITE_MULTIPLE_REGISTERS,))
            + struct.pack(">HHB", address, count, len(payload))
            + payload
        )
        self._transact(pdu)
        return count


# =====================================================================
#  C 风格 API
# =====================================================================
# 这些函数复用 ModbusRtu 的校验和异常处理。注意此入口默认 115200，类构造器默认 9600，设备接入时请明确传入波特率。
def modbus_new_rtu(
    device: str,
    baud: int = 115200,
    parity: str = "N",
    data_bit: int = 8,
    stop_bit: int = 1,
) -> ModbusRtu:
    """创建尚未连接的主站上下文，实际打开设备需调用 modbus_connect。"""
    return ModbusRtu(device, baud, parity, data_bit, stop_bit)


def modbus_free(ctx: ModbusRtu) -> None:
    """关闭底层串口，Python 对象本身由解释器回收。"""
    ctx.close()


def modbus_set_slave(ctx: ModbusRtu, slave: int) -> None:
    """设置后续事务使用的站号。广播地址 0 不能用于读取。"""
    ctx.set_slave(slave)


def modbus_get_slave(ctx: ModbusRtu) -> int:
    """查询本地配置的站号，不产生串口通信。"""
    return ctx.get_slave()


def modbus_set_response_timeout(ctx: ModbusRtu, seconds: float) -> None:
    """设置响应超时，单位与设置页的 timeout_s 一致，均为秒。轮询间隔 interval_ms 另计。"""
    ctx.set_response_timeout(seconds)


def modbus_get_response_timeout(ctx: ModbusRtu) -> float:
    """读取以秒计的响应超时，保留小数部分。"""
    return ctx.get_response_timeout()


def modbus_set_debug(ctx: ModbusRtu, enabled: bool) -> None:
    """控制是否将原始收发帧打印到标准输出。"""
    ctx.set_debug(enabled)


def modbus_set_echo(ctx: ModbusRtu, enabled: bool) -> None:
    """仅当转换器会回送本机请求帧时才启用回显处理。"""
    ctx.set_echo(enabled)


def modbus_connect(ctx: ModbusRtu) -> None:
    """打开预先配置的串口，连接失败时抛出 ModbusError。"""
    ctx.connect()


def modbus_close(ctx: ModbusRtu) -> None:
    """关闭当前串口，保留上下文中的串口格式和站号。"""
    ctx.close()


def modbus_flush(ctx: ModbusRtu) -> None:
    """丢弃接收缓冲区中的旧字节，勿在等待本次响应时调用。"""
    ctx.flush()


def modbus_read_bits(ctx: ModbusRtu, address: int, count: int) -> list[int]:
    """按线圈地址顺序返回 count 个 0 或 1。"""
    return ctx.read_bits(address, count)


def modbus_read_input_bits(
    ctx: ModbusRtu, address: int, count: int
) -> list[int]:
    """通过 02H 读取离散输入，count 表示位数。"""
    return ctx.read_input_bits(address, count)


def modbus_read_registers(
    ctx: ModbusRtu, address: int, count: int
) -> list[int]:
    """通过 03H 读取保持寄存器，count 表示 16 位寄存器个数。"""
    return ctx.read_registers(address, count)


def modbus_read_input_registers(
    ctx: ModbusRtu, address: int, count: int
) -> list[int]:
    """通过 04H 读取输入寄存器，返回未经倍率换算的无符号整数。"""
    return ctx.read_input_registers(address, count)


def modbus_write_bit(ctx: ModbusRtu, address: int, value: int | bool) -> int:
    """使用 05H 写单个线圈，逻辑值由底层转换成协议规定的字。"""
    return ctx.write_bit(address, value)


def modbus_write_register(ctx: ModbusRtu, address: int, value: int) -> int:
    """使用 06H 写一个 16 位原始值，调用方负责工程量反向换算。"""
    return ctx.write_register(address, value)


def modbus_write_bits(
    ctx: ModbusRtu, address: int, values: Iterable[int | bool]
) -> int:
    """从起始地址连续写入线圈，返回本次请求的位数。"""
    return ctx.write_bits(address, values)


def modbus_write_registers(
    ctx: ModbusRtu, address: int, values: Iterable[int]
) -> int:
    """从起始地址连续写入保持寄存器，返回本次请求的寄存器数量。"""
    return ctx.write_registers(address, values)


__all__ = [
    "ModbusError",
    "ModbusRtu",
    "MODBUS_ENOBASE",
    "EMBXILFUN",
    "EMBXILADD",
    "EMBXILVAL",
    "EMBXSFAIL",
    "EMBXACK",
    "EMBXSBUSY",
    "EMBXNEGP",
    "EMBXGATEWAYPATH",
    "EMBXGATEWAYTARGET",
    "EMBBADCRC",
    "EMBBADDATA",
    "EMBBADEXC",
    "EMBUNKEXC",
    "EMBMDATA",
    "EMBBADSLAVE",
    "EMBTIMEOUT",
    "EMBUNKNOWN",
    "FUNC_READ_COILS",
    "FUNC_READ_DISCRETE_INPUTS",
    "FUNC_READ_HOLDING_REGISTERS",
    "FUNC_READ_INPUT_REGISTERS",
    "FUNC_WRITE_SINGLE_COIL",
    "FUNC_WRITE_SINGLE_REGISTER",
    "FUNC_WRITE_MULTIPLE_COILS",
    "FUNC_WRITE_MULTIPLE_REGISTERS",
    "crc16_modbus",
    "append_crc",
    "verify_crc",
    "u16",
    "s16",
    "registers_to_bytes",
    "bytes_to_registers",
    "u32_to_registers",
    "registers_to_u32",
    "i32_to_registers",
    "registers_to_i32",
    "f32_to_registers",
    "registers_to_f32",
    "modbus_strerror",
    "modbus_new_rtu",
    "modbus_free",
    "modbus_set_slave",
    "modbus_get_slave",
    "modbus_set_response_timeout",
    "modbus_get_response_timeout",
    "modbus_set_debug",
    "modbus_set_echo",
    "modbus_connect",
    "modbus_close",
    "modbus_flush",
    "modbus_read_bits",
    "modbus_read_input_bits",
    "modbus_read_registers",
    "modbus_read_input_registers",
    "modbus_write_bit",
    "modbus_write_register",
    "modbus_write_bits",
    "modbus_write_registers",
]
