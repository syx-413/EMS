# -*- coding: utf-8 -*-
"""CMS（电容管理系统）Modbus RTU 数据采集

点表及报文定义见 docs/点表/485通信版本(1).xlsx。
- 总线：Modbus RTU / RS485，EMS 为主站，CMS 为从站
- 默认从站号 1，功能码 03H（读保持寄存器），起始地址 0xA669，数量 0x0014（20 个寄存器）
- 默认波特率 115200，可在设置页调整。数据位 8，无校验，停止位 1。
- 字节序：寄存器高字节在前；CRC16 低字节在前
- 默认从站的读请求为 01 03 A6 69 00 14 B7 51。
- 本客户端仅读取上述 20 个保持寄存器，不下发写指令。

首次读取时由 ModbusRtu 建立串口连接，连续轮询可复用连接。
下面使用本地模拟数据。连接串口时请指定实际端口并将 simulate 设为 False。

    from protocols.cms_modbus import CmsModbusClient
    client = CmsModbusClient(simulate=True)
    try:
        data = client.read_all()
        if data is None:
            print(client.last_error)
    finally:
        client.close()
"""

from __future__ import annotations  # 延迟解析类型标注，支持类内前向引用。

import math
import time
from dataclasses import dataclass, field
from typing import Optional

from protocols.libmodbus import ModbusError, ModbusRtu, append_crc, bytes_to_registers, crc16_modbus, verify_crc

# ---------------- 协议常量 ----------------
SLAVE_ID = 1
FUNCTION_READ = 0x03
REG_START = 0xA669  # 十进制 42601
REG_COUNT = 0x14  # 20 个寄存器
BAUDRATE = 115200
BYTESIZE = 8
PARITY = "N"
STOPBITS = 1
# 文档给出的请求帧用作离线对照。在线请求由 ModbusRtu 根据起始地址和数量组装。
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
    "烟雾传感器故障",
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
# 列表下标 0 对应 REG_START，后续每个寄存器占一行。调整次序会同时影响符号转换和界面。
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


def _s16(v: int) -> int:
    """16 位有符号转换。"""
    return v - 0x10000 if v >= 0x8000 else v


# =====================================================================
#  数据结构
# =====================================================================
@dataclass
class CmsData:
    """一帧 CMS 数据的解析结果。"""

    timestamp: float = 0.0
    raw: list[int] = field(default_factory=list)  # 20 个原始寄存器值
    source: str = "real"  # real / simulate
    comm_ok: bool = True

    def value(self, index: int) -> int:
        """按从 0 开始的点表下标取值，仅对有符号量做补码转换。"""
        # 越界沿用返回 0 的约定。判定故障是否恢复前必须先检查整帧长度和 comm_ok。
        if index < 0 or index >= len(self.raw):
            return 0
        # 查 CMS 点表用下标，查 PCS 用表地址。比如 CMS 的第一个点是 value(0)，PCS 的是 value(1)。
        v = self.raw[index]
        return _s16(v) if POINTS[index][2] else v

    @property
    def run_state(self) -> str:
        """解码 0xA669 的状态枚举，未知状态保留原始十六进制值。"""
        return RUN_STATE.get(self.value(0), f"未知(0x{self.value(0):04X})")

    @property
    def fault_code(self) -> int:
        """读取 0xA66A 的单个故障编号。该编号与两个状态位掩码独立。"""
        return self.value(1)

    @property
    def fault_text(self) -> str:
        """将故障编号转换为说明，未收录的编号按原值显示，便于核对协议。"""
        if self.fault_code == 0:
            return "无故障"
        return FAULT_CODES.get(self.fault_code, f"未定义故障码({self.fault_code})")

    @property
    def warn_bits(self) -> int:
        """返回 0xA67A 的预警掩码，最低位对应 WARN_BITS[0]。"""
        return self.value(17)

    @property
    def alarm_bits(self) -> int:
        """返回 0xA67B 的报警掩码，最低位对应 ALARM_BITS[0]。"""
        return self.value(18)

    def active_warnings(self):
        """按位号从低到高列出预警名称，保留多位同时触发的情况。"""
        return [WARN_BITS[i] for i in range(16) if self.warn_bits & (1 << i)]

    def active_alarms(self):
        """列出置位的报警名称。需要逐位跟踪恢复时请同时使用原始位号。"""
        return [ALARM_BITS[i] for i in range(16) if self.alarm_bits & (1 << i)]

    @property
    def normal(self) -> bool:
        """只有正常或就绪且无故障、预警和报警时为真，通信状态单独判断。"""
        return (
            self.run_state in ("正常", "就绪")
            and self.fault_code == 0
            and self.warn_bits == 0
            and self.alarm_bits == 0
        )


# =====================================================================
#  CMS 主站采集器
# =====================================================================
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
        slave_id: int = SLAVE_ID,
    ):
        """默认启用模拟数据。真实串口到首次读取时才打开，timeout 以秒计。"""
        self.port = port
        self.simulate = simulate
        self.timeout = timeout
        if type(slave_id) is not int or not 1 <= slave_id <= 247:
            raise ValueError("从站地址必须为 1–247 的整数")
        self.slave_id = slave_id
        self.baudrate = baudrate
        self.last_error = ""
        self._ctx: Optional[ModbusRtu] = None
        self._sim_t0 = time.time()
        self._fail_count = 0
        self._ok_count = 0

    # ---------------- 串口处理 ----------------
    def _open_serial(self) -> bool:
        """复用现有连接，打开失败时将原因写入 last_error 供下次轮询重试。"""
        if self._ctx is not None and self._ctx.connected:
            return True
        try:
            ctx = ModbusRtu(
                self.port, self.baudrate, PARITY, BYTESIZE, STOPBITS
            )  # modbus_new_rtu
            ctx.set_slave(self.slave_id)  # modbus_set_slave
            ctx.set_response_timeout(self.timeout)  # modbus_set_response_timeout
            ctx.connect()  # modbus_connect
        except (ModbusError, ValueError) as exc:
            self.last_error = str(exc)
            return False
        self._ctx = ctx
        return True

    def cancel_read(self) -> None:
        """允许界面线程中断阻塞读取，串口关闭操作留在采集线程。"""
        ctx = self._ctx
        if ctx is not None:
            ctx.cancel_read()

    def read_station(self, slave_id: int) -> list[int] | None:
        """借用已打开的通道只读附加站，主站点统计和错误信息保持独立。"""
        ctx = self._ctx
        if ctx is None or not ctx.connected:
            return None
        if type(slave_id) is not int or not 1 <= slave_id <= 247:
            raise ValueError("从站地址必须为 1–247 的整数")
        try:
            ctx.set_slave(slave_id)
            ctx.flush()
            return ctx.read_registers(REG_START, REG_COUNT)
        except ModbusError:
            return None
        finally:
            ctx.set_slave(self.slave_id)

    def close(self) -> None:
        """释放串口上下文，允许同一客户端在下次读取时重新连接。"""
        if self._ctx is not None:
            self._ctx.close()
            self._ctx = None

    def _read_registers(self) -> Optional[list]:
        """从 0xA669 连读 20 个保持寄存器，失败时记录原因并返回 None。"""
        if not self._open_serial():
            return None
        assert self._ctx is not None
        try:
            self._ctx.flush()
            regs = self._ctx.read_registers(REG_START, REG_COUNT)
        except ModbusError as exc:
            self.last_error = str(exc)
            if not self._ctx.connected:  # 串口已掉线，下次重新打开
                self.close()
            return None
        return regs

    @staticmethod
    def parse_frame(resp: bytes, slave_id: int = SLAVE_ID) -> CmsData:
        """解析完整 03H 响应帧（45 字节，调试/离线回放用）。"""
        if len(resp) != EXPECTED_BYTES:
            raise ValueError(f"CMS 响应长度错误：期望 {EXPECTED_BYTES} 字节，收到 {len(resp)}")
        # 先核对从站、功能码及字节数，防止将其他设备的合法 CRC 帧误认作本次响应。
        if resp[:3] != bytes((slave_id, FUNCTION_READ, 2 * REG_COUNT)):
            raise ValueError("CMS 响应从站号、功能码或数据长度错误")
        if not verify_crc(resp):
            raise ValueError("CMS 响应 CRC 校验失败")
        raw = bytes_to_registers(resp[3:-2])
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
            # 模拟负电流也用 16 位补码保存，与真实帧共用 value() 的符号转换。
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

    # ---------------- 读取 ----------------
    def read_all(self, soc_hint=50.0, power_hint=0.0) -> Optional[CmsData]:
        """读取全部 20 点，失败返回 None。SOC 和功率提示值只参与模拟采集。"""
        if self.simulate:
            self._ok_count += 1
            self.last_error = ""
            return self._simulate(soc_hint, power_hint)
        regs = self._read_registers()
        if regs is None:
            self._fail_count += 1
            return None
        self._ok_count += 1
        self.last_error = ""
        return CmsData(timestamp=time.time(), raw=regs, source="real", comm_ok=True)

    @property
    def stats(self) -> str:
        """格式化当前客户端的累计统计，用于命令行输出。"""
        return f"成功 {self._ok_count} / 失败 {self._fail_count}"

    @property
    def ok_count(self) -> int:
        """成功次数包含本客户端生成的模拟帧。"""
        return self._ok_count

    @property
    def fail_count(self) -> int:
        """统计连接或读帧失败的次数，成功后保留此前的失败计数。"""
        return self._fail_count


# ---------------- 命令行自测 ----------------
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="CMS Modbus RTU 数据采集")
    ap.add_argument("--port", default="COM3", help="串口名，如 COM3")
    ap.add_argument("--baud", type=int, default=BAUDRATE, help="波特率（默认 115200）")
    # 命令行默认不访问硬件。只有显式指定 --real 后才会尝试打开串口。
    ap.add_argument("--slave", type=int, default=SLAVE_ID, help="从站地址 1–247（默认 1）")
    ap.add_argument("--real", action="store_true", help="使用真实串口（默认模拟）")
    ap.add_argument("--once", action="store_true", help="只采集一次")
    ap.add_argument("--interval", type=float, default=1.0, help="采集间隔（秒）")
    args = ap.parse_args()

    if not 1 <= args.slave <= 247:
        ap.error("从站地址必须在 1–247 之间")
    request = append_crc(bytes([args.slave]) + REQUEST_FRAME[1:-2])
    print(f"请求帧(HEX): {request.hex(' ').upper()}")
    print(f"请求帧 CRC16: {crc16_modbus(request[:-2]):04X}（低字节在前）")
    client = CmsModbusClient(port=args.port, simulate=not args.real, baudrate=args.baud, slave_id=args.slave)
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
