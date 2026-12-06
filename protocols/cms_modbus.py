# -*- coding: utf-8 -*-
"""CMS（电容管理系统）Modbus RTU 数据采集程序

依据 485通信版本_CMS.xlsx：
- 总线：Modbus RTU / RS485，EMS 为主站，CMS 为从站
- 从站号 1，功能码 03H（只读），起始地址 0xA669，数量 0x0014（20 个寄存器）
- 串口：115200, 8 数据位, N 无校验, 1 停止位
- 字节序：寄存器高字节在前；CRC16 低字节在前
- 唯一有效请求帧：01 03 A6 69 00 14 B7 51
- 全部寄存器只读，无 10H 写功能

用法：
    from protocols.cms_modbus import CmsModbusClient, REQUEST_FRAME
    client = CmsModbusClient(port="COM3", simulate=False)
    data = client.read_all()       # -> CmsData
    if data is None: 通信失败
"""

from __future__ import annotations

import math
import struct
import time
from dataclasses import dataclass, field
from typing import Optional

# ---------------- 协议常量 ----------------
SLAVE_ID = 1
FUNCTION_READ = 0x03
REG_START = 0xA669
REG_COUNT = 0x14  # 20 个寄存器
BAUDRATE = 115200
BYTESIZE = 8
PARITY = "N"
STOPBITS = 1
REQUEST_FRAME = bytes((0x01, 0x03, 0xA6, 0x69, 0x00, 0x14, 0xB7, 0x51))
EXPECTED_BYTES = 3 + REG_COUNT * 2 + 2  # 地址 + 功能码 + 字节数 + 40 数据 + 2 CRC = 45

# 运行状态枚举（0xA669）
RUN_STATE = {
    0x0001: "初始化",
    0x0002: "就绪",
    0x0003: "告警",
    0x0004: "故障",
    0x0005: "正常",
}

# 故障代码表（0xA66A，值查表，非位域）
FAULT_CODES = {
    52: "放电接触器异常",
    53: "充电接触器异常",
    54: "预充接触器异常",
    55: "单体压差预警",
    56: "充电器故障",
    57: "烟雾传感器故障",
    65: "电容系统过温预警",
    66: "电容单体欠压预警",
    67: "电容单体过压预警",
    68: "电容系统过流预警",
    69: "电容系统温度传感器故障",
    70: "电容系统绝缘低预警",
    71: "电容系统过压预警",
    72: "电容系统欠压预警",
    92: "电容单体欠压报警",
    93: "电容系统欠压报警",
    94: "烟雾报警",
    96: "电容系统绝缘故障",
    97: "电容系统过温报警",
    99: "电容单体过压报警",
    100: "电容系统过流报警",
    101: "熔断器异常",
    102: "隔离开关断开",
    103: "急停开关使能",
    105: "电容系统过压报警",
}

# 预警状态位定义（0xA67A，1=预警）
WARN_BITS = [
    "电容系统过压预警",
    "电容系统欠压预警",
    "电容系统过流预警",
    "电容单体过压预警",
    "电容单体欠压预警",
    "电容单体压差预警",
    "电容系统绝缘预警",
    "空调故障",
    "烟雾预警",
    "电容系统过温预警",
    "电容系统温度传感器故障",
    "放电接触器异常",
    "预留",
    "预留",
    "预留",
    "预留",
]

# 报警状态位定义（0xA67B，1=报警）
ALARM_BITS = [
    "电容系统过压报警",
    "电容系统欠压报警",
    "电容系统过流报警",
    "电容单体过压报警",
    "电容单体欠压报警",
    "电容单体压差报警",
    "电容系统绝缘报警",
    "电容系统过温报警",
    "烟雾报警",
    "隔离开关断开",
    "主熔断器断开",
    "急停开关使能",
    "预留",
    "预留",
    "预留",
    "预留",
]

# 数据点定义：(名称, 单位, 是否有符号, 小数位) —— 顺序与寄存器地址一致
POINTS = [
    ("系统运行状态", "", False, 0),
    ("系统故障代码", "", False, 0),
    ("系统电量", "%", False, 0),
    ("系统电压", "V", False, 0),
    ("系统电流", "A", True, 0),
    ("系统最高温度", "℃", True, 0),
    ("系统最低温度", "℃", True, 0),
    ("系统温差", "℃", True, 0),
    ("最高单体电压", "mV", False, 0),
    ("最低单体电压", "mV", False, 0),
    ("系统压差", "mV", False, 0),
    ("充电限制电压", "V", False, 0),
    ("放电限制电压", "V", False, 0),
    ("充电最大允许电流", "A", False, 0),
    ("放电最大允许电流", "A", False, 0),
    ("充电最大允许功率", "kW", False, 0),
    ("放电最大允许功率", "kW", False, 0),
    ("预警状态", "", False, 0),
    ("报警状态", "", False, 0),
    ("绝缘阻值", "kΩ", False, 0),
]


def crc16_modbus(data: bytes) -> int:
    """Modbus CRC16，返回低字节在前的两字节序列所用的整数值。"""
    crc = 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ 0xA001
            else:
                crc >>= 1
    return crc & 0xFFFF


def _s16(v: int) -> int:
    """16 位有符号转换。"""
    return v - 0x10000 if v >= 0x8000 else v


@dataclass
class CmsData:
    """一帧 CMS 数据的解析结果。"""

    timestamp: float = 0.0
    raw: list = field(default_factory=list)  # 20 个原始寄存器值
    source: str = "real"  # real / simulate
    comm_ok: bool = True

    def value(self, index: int) -> int:
        """按点序号取工程值（含符号处理）。"""
        if index < 0 or index >= len(self.raw):
            return 0
        v = self.raw[index]
        return _s16(v) if POINTS[index][2] else v

    @property
    def run_state(self) -> str:
        return RUN_STATE.get(self.value(0), f"未知(0x{self.value(0):04X})")

    @property
    def fault_code(self) -> int:
        return self.value(1)

    @property
    def fault_text(self) -> str:
        if self.fault_code == 0:
            return "无故障"
        return FAULT_CODES.get(self.fault_code, f"未定义故障码({self.fault_code})")

    @property
    def warn_bits(self) -> int:
        return self.value(17)

    @property
    def alarm_bits(self) -> int:
        return self.value(18)

    def active_warnings(self):
        return [WARN_BITS[i] for i in range(16) if self.warn_bits & (1 << i)]

    def active_alarms(self):
        return [ALARM_BITS[i] for i in range(16) if self.alarm_bits & (1 << i)]

    @property
    def normal(self) -> bool:
        return (
            self.run_state in ("正常", "就绪")
            and self.fault_code == 0
            and self.warn_bits == 0
            and self.alarm_bits == 0
        )


class CmsModbusClient:
    """CMS Modbus RTU 主站采集器。

    port: 串口名，如 'COM3' / '/dev/ttyUSB0'；simulate=True 时使用本地模拟数据。
    timeout: 串口响应超时（秒）。
    """

    def __init__(
        self,
        port: str = "COM3",
        simulate: bool = True,
        timeout: float = 0.5,
        baudrate: int = BAUDRATE,
    ):
        self.port = port
        self.simulate = simulate
        self.timeout = timeout
        self.baudrate = baudrate
        self.last_error = ""
        self._ser = None
        self._sim_t0 = time.time()
        self._fail_count = 0
        self._ok_count = 0

    # ---------------- 串口 ----------------
    def _open_serial(self):
        if self._ser is not None and self._ser.is_open:
            return True
        try:
            import serial  # pyserial  # pyright: ignore[reportMissingModuleSource]

            self._ser = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=BYTESIZE,
                parity=PARITY,
                stopbits=STOPBITS,
                timeout=self.timeout,
            )
            return True
        except Exception as exc:
            self.last_error = f"串口打开失败 {self.port}: {exc}"
            return False

    def close(self):
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass
            self._ser = None

    def _read_frame(self) -> Optional[bytes]:
        """发送唯一有效请求帧，读取并校验响应。"""
        if not self._open_serial():
            return None
        assert self._ser is not None
        try:
            self._ser.reset_input_buffer()
            self._ser.write(REQUEST_FRAME)
            resp = self._ser.read(EXPECTED_BYTES)
            if len(resp) != EXPECTED_BYTES:
                self.last_error = f"响应长度不足: {len(resp)}/{EXPECTED_BYTES}"
                return None
            if resp[0] != SLAVE_ID or resp[1] != FUNCTION_READ:
                self.last_error = f"响应地址/功能码错误: {resp[:2].hex()}"
                return None
            if resp[2] != REG_COUNT * 2:
                self.last_error = f"响应字节数错误: {resp[2]}"
                return None
            recv_crc = (resp[-1] << 8) | resp[-2]  # 低字节在前
            calc_crc = crc16_modbus(resp[:-2])
            if recv_crc != calc_crc:
                self.last_error = f"CRC 校验失败: 收{recv_crc:04X} 算{calc_crc:04X}"
                return None
            return resp
        except Exception as exc:
            self.last_error = f"串口读取异常: {exc}"
            return None

    @staticmethod
    def parse_frame(resp: bytes) -> CmsData:
        """解析 03H 响应帧为 20 个寄存器值。"""
        raw = []
        for i in range(REG_COUNT):
            hi, lo = resp[3 + i * 2], resp[4 + i * 2]
            raw.append((hi << 8) | lo)
        return CmsData(timestamp=time.time(), raw=raw, source="real", comm_ok=True)

    # ---------------- 模拟数据 ----------------
    def _simulate(self, soc_hint=50.0, power_hint=0.0) -> CmsData:
        """无硬件时的模拟数据，跟随 EMS 的 SOC 与功率缓慢变化。"""
        t = time.time() - self._sim_t0
        soc = max(5.0, min(100.0, soc_hint))
        volt = 700.0 + 120.0 * soc / 100.0 + 3.0 * math.sin(t / 7.0)
        cur = power_hint * 1000.0 / max(volt, 1.0)  # 充电为负、放电为正
        tmax = 25.0 + abs(power_hint) * 0.03 + 1.5 * math.sin(t / 20.0)
        tmin = tmax - 2.5
        vmax = 2650.0 + 90.0 * soc / 100.0 + 8.0 * math.sin(t / 9.0)
        vmin = vmax - 18.0
        raw = [
            0x0005,  # 系统运行状态：正常
            0,  # 系统故障代码：无
            int(round(soc)),
            int(round(volt)),
            int(round(cur)) & 0xFFFF,
            int(round(tmax)),
            int(round(tmin)),
            int(round(tmax - tmin)),
            int(round(vmax)),
            int(round(vmin)),
            int(round(vmax - vmin)),
            850,
            600,
            200,
            250,
            100,
            120,
            0,
            0,  # 预警 / 报警：正常
            int(1500 + 80 * math.sin(t / 12.0)),  # 绝缘阻值 kΩ
        ]
        return CmsData(timestamp=time.time(), raw=raw, source="simulate", comm_ok=True)

    # ---------------- 对外接口 ----------------
    def read_all(self, soc_hint=50.0, power_hint=0.0) -> Optional[CmsData]:
        """读取全部 20 点；成功返回 CmsData，失败返回 None。"""
        if self.simulate:
            self._ok_count += 1
            self.last_error = ""
            return self._simulate(soc_hint, power_hint)
        resp = self._read_frame()
        if resp is None:
            self._fail_count += 1
            return None
        self._ok_count += 1
        self.last_error = ""
        return self.parse_frame(resp)

    @property
    def stats(self) -> str:
        return f"成功 {self._ok_count} / 失败 {self._fail_count}"

    @property
    def ok_count(self) -> int:
        return self._ok_count

    @property
    def fail_count(self) -> int:
        return self._fail_count


# ---------------- 命令行自测 ----------------
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="CMS Modbus RTU 数据采集")
    ap.add_argument("--port", default="COM3", help="串口名，如 COM3")
    ap.add_argument("--real", action="store_true", help="使用真实串口（默认模拟）")
    ap.add_argument("--once", action="store_true", help="只采集一次")
    ap.add_argument("--interval", type=float, default=1.0, help="采集间隔（秒）")
    args = ap.parse_args()

    print(f"请求帧(HEX): {REQUEST_FRAME.hex(' ').upper()}")
    print(f"请求帧 CRC16: {crc16_modbus(REQUEST_FRAME[:-2]):04X}（低字节在前）")
    client = CmsModbusClient(port=args.port, simulate=not args.real)
    try:
        while True:
            data = client.read_all()
            if data is None:
                print(f"[{time.strftime('%H:%M:%S')}] 采集失败: {client.last_error}")
            else:
                print(
                    f"[{time.strftime('%H:%M:%S')}] {data.source} "
                    f"状态={data.run_state} 故障={data.fault_text} "
                    f"SOC={data.value(2)}% U={data.value(3)}V I={data.value(4)}A "
                    f"Tmax={data.value(5)}℃ 绝缘={data.value(19)}kΩ"
                )
            if args.once:
                break
            time.sleep(args.interval)
    except KeyboardInterrupt:
        pass
    finally:
        client.close()
