"""CMS、PCS 报文解析与虚拟串口集成测试。运行时无需连接现场设备。"""
from __future__ import annotations

import importlib.util
import os
import queue
import select
import struct
import time
import unittest

from PySide6.QtCore import Qt

from app.communications.cms_config import CmsConfig
from app.communications.cms_worker import CmsPollingThread
from app.communications.pcs_config import PcsConfig
from app.communications.pcs_worker import PcsPollingThread
from protocols.cms_modbus import CmsModbusClient, REQUEST_FRAME
from protocols.libmodbus import append_crc
from protocols.pcs_modbus import PCS_REGISTERS, PcsData


# 组装站号 1 的标准应答，寄存器按高字节在前排列，CRC 由协议层追加。
def response(function: int, words: list[int], slave=1) -> bytes:
    payload = struct.pack(f">{len(words)}H", *words)
    return append_crc(bytes([slave, function, len(payload)]) + payload)


# 固定报文覆盖寄存器次序、数值符号和每一位故障的含义。
class DeviceTests(unittest.TestCase):
    def test_cms_smoke_sensor_warning(self):
        from app.core.point_table import defaults
        from protocols.cms_modbus import CmsData

        data = CmsData(raw=[0] * 17 + [0x1000, 0, 0])
        self.assertEqual(data.active_warnings(), ["烟雾传感器故障"])
        self.assertEqual(data.active_alarms(), [])
        points = {p.address: p for p in defaults("CMS")}
        self.assertEqual(points[42618].bit_rows("CMS")[12][1], "烟雾传感器故障")
        self.assertEqual(points[42619].bit_rows("CMS")[12][1], "预留")

    # 直接使用协议文档里的完整报文，避免组帧和解析共用一处错误仍能通过。
    def test_cms_example_from_protocol_document(self):
        frame = bytes.fromhex(
            "01 03 28 00 05 00 00 00 50 02 BC 00 7D 00 23 00 1C "
            "00 07 0B B8 0B 86 00 32 02 EE 02 8A 01 2C 01 2C "
            "00 64 00 64 00 00 00 00 03 E8 DD BA"
        )
        data = CmsModbusClient.parse_frame(frame)
        self.assertTrue(data.normal)
        self.assertEqual(data.raw, [5, 0, 80, 700, 125, 35, 28, 7, 3000, 2950,
                                    50, 750, 650, 300, 300, 100, 100, 0, 0, 1000])

    # 点表地址从 1 开始。有符号量需正确换算负数，状态字的最高位仍需保留。
    def test_pcs_addresses_signed_measurements_and_unsigned_words(self):
        self.assertEqual([r.address for r in PCS_REGISTERS], list(range(1, 68)))
        data = PcsData(raw=[0] * 67)
        data.raw[23] = 0xFFFF
        self.assertEqual(data.engineering_value(24), 6553.5)
        data.raw[5] = 0xFFFF
        data.raw[6] = 0xFF85
        data.raw[20] = 0x8008
        self.assertAlmostEqual(data.engineering_value(6), -0.001)
        self.assertAlmostEqual(data.engineering_value(7), -12.3)
        self.assertEqual(data.engineering_value(21), 0x8008)
        self.assertEqual(data.active_bits(21), {3: "工作反馈", 15: "FPGA重故障"})
        self.assertEqual(len(data.as_dict()), 67)

    # 同名故障必须按地址和位号分别记录，预留位只显示、不会进入告警集合。
    def test_faults_are_identified_by_address_and_bit(self):
        data = PcsData(raw=[0] * 67)
        data.raw[21] = 1
        data.raw[22] = 0x0860
        data.raw[32] = 1
        data.raw[66] = 0x8004
        self.assertEqual(data.active_bits(23)[11], "预留")
        self.assertEqual(data.active_faults(), {
            (22, 0): "FPGA故障",
            (23, 5): "输入直压欠压",
            (23, 6): "输出直压欠压",
            (33, 0): "FPGA故障",
            (67, 2): "频率错误",
        })

    # 确认负电流的补码解析，并逐项拒绝截断、多余字节、坏 CRC 和错误帧头。
    def test_cms_frame_validation_and_signed_current(self):
        frame = response(3, [5, 0, 50, 700, 0xFFFE] + [0] * 15)
        self.assertEqual(CmsModbusClient.parse_frame(frame).value(4), -2)
        for bad in (
            frame[:-1], frame + b'0', frame[:-1] + bytes([frame[-1] ^ 1]),
            append_crc(bytes([2]) + frame[1:-2]), response(4, [0] * 20),
            append_crc(frame[:2] + bytes([39]) + frame[3:-2]),
        ):
            with self.assertRaises(ValueError):
                CmsModbusClient.parse_frame(bad)


# 利用 POSIX 伪终端模拟串口设备，缺少 openpty 或 pyserial 时仅跳过本组测试。
@unittest.skipUnless(hasattr(os, "openpty") and importlib.util.find_spec("serial"),
                     "requires POSIX pseudo terminals and pyserial")
class SerialIntegrationTests(unittest.TestCase):
    # 每个用例使用独立的一对伪终端。主端扮演设备，从端交给采集线程。
    def setUp(self):
        self.master, slave = os.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, slave)
        self.port = os.ttyname(slave)
        self.samples = queue.Queue()
        self.probes = queue.Queue()

    # 先连接结果队列再启动线程，清理时先停止轮询再释放伪终端。
    def start(self, worker):
        self.addCleanup(worker.stop_polling)
        # 直接连接会在工作线程内调用接收函数，这里只写线程安全队列，不能操作界面。
        worker.polled.connect(self.samples.put, Qt.ConnectionType.DirectConnection)
        worker.probe_result.connect(self.probes.put, Qt.ConnectionType.DirectConnection)
        worker.start()

    # 分段收齐 8 字节读请求，等待超时则明确报告采集线程未发出报文。
    def request(self) -> bytes:
        frame = b""
        while len(frame) < 8:
            readable, _, _ = select.select([self.master], [], [], 2)
            self.assertTrue(readable, "worker did not send an RTU request")
            frame += os.read(self.master, 8 - len(frame))
        return frame

    # 暂停期间也能立即试连，恢复模拟采集后应使用最近一次提供的提示值。
    def test_pcs_stations_share_port_without_mixing_frames(self):
        worker = PcsPollingThread(PcsConfig(port=self.port, collecting=True, slave_id=7,
                                           timeout_s=0.2, interval_ms=100), stations=(7, 9, 11))
        extra = queue.Queue()
        worker.station_polled.connect(lambda *args: extra.put(args), Qt.ConnectionType.DirectConnection)
        self.start(worker)
        for station in (9, 11):
            self.assertEqual(self.request(), append_crc(bytes.fromhex("07 04 00 00 00 43")))
            os.write(self.master, response(4, [2300] * 67, 7))
            self.assertEqual(self.samples.get(timeout=2).data.raw[0], 2300)
            self.assertEqual(self.request(), append_crc(bytes([station, 4, 0, 0, 0, 67])))
            if station == 9:
                os.write(self.master, response(4, [1100] * 67, 9))
                self.assertEqual(extra.get(timeout=2), (0, 9, [1100] * 67))
            else:
                self.assertEqual(extra.get(timeout=2), (0, 11, None))

    def test_cms_nondefault_probe_and_poll(self):
        config = CmsConfig(port=self.port, simulate=False, slave_id=247, interval_ms=60000)
        worker = CmsPollingThread(CmsConfig(collecting=False))
        self.start(worker)
        worker.probe(config)
        expected = append_crc(bytes.fromhex("F7 03 A6 69 00 14"))
        self.assertEqual(self.request(), expected)
        os.write(self.master, response(3, [0] * 20))
        self.assertFalse(self.probes.get(timeout=2).ok)
        worker.configure(config)
        self.assertEqual(self.request(), expected)
        os.write(self.master, response(3, [5] * 20, 247))
        self.assertEqual(self.samples.get(timeout=2).data.raw, [5] * 20)

    def test_cms_commands_wake_stopped_worker_and_keep_latest_hints(self):
        worker = CmsPollingThread(CmsConfig(collecting=False, interval_ms=60000))
        self.start(worker)
        worker.set_hints(25, 0)
        worker.set_hints(79, 30)
        worker.probe(CmsConfig(port=self.port, simulate=False))
        self.assertEqual(self.request(), REQUEST_FRAME)
        os.write(self.master, response(3, [5] + [0] * 19))
        self.assertTrue(self.probes.get(timeout=2).ok)
        self.assertTrue(self.samples.empty())
        worker.configure(CmsConfig(interval_ms=60000))
        sample = self.samples.get(timeout=2)
        self.assertEqual(sample.revision, 1)
        self.assertEqual(sample.data.value(2), 79)
        self.assertTrue(sample.simulate)

    # 首帧故意不回复，第二帧验证恢复和计数，第三帧阻塞时要求关停能打断读取。
    def test_pcs_04h_timeout_then_recovery_and_close_while_reading(self):
        # 请求从线地址 0 连读 0x43（67）个输入寄存器，对应点表 1～67。
        expected = append_crc(bytes.fromhex("01 04 00 00 00 43"))
        worker = PcsPollingThread(PcsConfig(port=self.port, collecting=True,
                                            interval_ms=100, timeout_s=0.2))
        self.start(worker)
        self.assertEqual(self.request(), expected)
        failed = self.samples.get(timeout=2)
        self.assertIsNone(failed.data)
        self.assertIn("超时", failed.error)
        self.assertEqual(self.request(), expected)
        os.write(self.master, response(4, [2300] * 67))
        success = self.samples.get(timeout=2)
        self.assertEqual(success.data.engineering_value(1), 230.0)
        self.assertEqual((success.ok_count, success.fail_count), (1, 1))
        worker.configure(PcsConfig(port=self.port, collecting=True, timeout_s=10.0))
        self.assertEqual(self.request(), expected)
        time.sleep(0.02)
        self.assertTrue(worker.stop_polling(timeout_ms=1500))
        self.assertFalse(worker.isRunning())
        self.assertTrue(self.samples.empty())

    # 发出串口请求后立即切回模拟采集，迟到的旧响应不能覆盖新版本结果。
    def test_previous_poll_cannot_overwrite_new_source(self):
        worker = CmsPollingThread(CmsConfig(port=self.port, simulate=False, timeout_s=0.5))
        self.start(worker)
        self.assertEqual(self.request(), REQUEST_FRAME)
        worker.configure(CmsConfig(simulate=True, interval_ms=60000))
        os.write(self.master, response(3, [5] + [0] * 19))
        sample = self.samples.get(timeout=2)
        self.assertEqual(sample.revision, worker.revision)
        self.assertTrue(sample.simulate)

    # 仅回复站号让读取卡在半帧，切换配置应早于 10 秒串口超时生效。
    def test_config_change_interrupts_partial_reply_before_long_timeout(self):
        worker = CmsPollingThread(CmsConfig(port=self.port, simulate=False, timeout_s=10))
        self.start(worker)
        self.assertEqual(self.request(), REQUEST_FRAME)
        os.write(self.master, b"\x01")
        time.sleep(0.02)
        worker.configure(CmsConfig(simulate=True, interval_ms=60000))
        sample = self.samples.get(timeout=1.5)
        self.assertEqual(sample.revision, worker.revision)
        self.assertTrue(sample.simulate)

    # 试连等待响应时也要能退出，取消后不应上报一次虚假的试连结果。
    def test_stop_interrupts_active_probe(self):
        worker = PcsPollingThread(PcsConfig(collecting=False))
        self.start(worker)
        worker.probe(PcsConfig(port=self.port, timeout_s=10))
        self.assertEqual(self.request(), append_crc(bytes.fromhex("01 04 00 00 00 43")))
        self.assertTrue(worker.stop_polling(timeout_ms=1500))
        self.assertTrue(self.probes.empty())

    # 单次试连与连续采集相互独立，试连成功不改变配置版本或发布采样。
    def test_pcs_connection_test_does_not_start_polling(self):
        worker = PcsPollingThread(PcsConfig(collecting=False))
        self.start(worker)
        worker.probe(PcsConfig(port=self.port))
        self.assertEqual(self.request(), append_crc(bytes.fromhex("01 04 00 00 00 43")))
        os.write(self.master, response(4, [0] * 67))
        self.assertTrue(self.probes.get(timeout=2).ok)
        self.assertTrue(self.samples.empty())
        self.assertEqual(worker.revision, 0)
