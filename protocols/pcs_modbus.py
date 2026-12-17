"""PCS Modbus RTU 输入寄存器点表与只读采集。

默认从站地址 1，串口 9600 / 8N1，功能码 04H，表地址 1–66。
状态位和故障位见 docs/PCS通信协议.xlsx 的 M–P 列与 S–V 列。
两组 IO 位定义都标为 ACDC1，在归属明确前只展示原始值和位号。
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional

from protocols.libmodbus import ModbusError, ModbusRtu


SLAVE_ID = 1
FUNCTION_READ_INPUT = 0x04
REG_START = 0  # 表地址 1 对应请求报文中的偏移量 0。
REG_COUNT = 66
ADDRESS_BASE = 1
BAUDRATE = 9600
BYTESIZE = 8
PARITY = "N"
STOPBITS = 1

# 表地址按协议从 1 开始。主控与各单元具有相同的 4 个状态字和 2 个故障字。
# 单元 1 比其余单元多一个 IO 状态字。故障字 L/H 按表中顺序对应字 1/2。
MODULE_STARTS = (22, 34, 45, 56)
STATUS_STARTS = (16, 28, 39, 50, 61)
FAULT_ADDRESSES = tuple(start + offset for start in STATUS_STARTS for offset in (4, 5))
# 每组字典的键都是从 0 开始的位号。状态字可以包含故障反馈，但只有末两个故障字参与告警跟踪。
_WORD_BITS: tuple[dict[int, str], ...] = (
    {2: "禁止输出", 6: "硬件过流", 7: "硬件过压"},
    {0: "驱动过流1", 1: "驱动过流2", 2: "驱动过流3", 3: "驱动过流4"},
    {0: "IGBT过热", 7: "光纤RX错误", 8: "光纤RX超时", 9: "校验错误"},
    {
        0: "清WDT反馈", 1: "清故障反馈", 2: "脉冲封锁反馈", 3: "工作反馈",
        4: "投预充电", 5: "投主开关", 7: "从模式", 8: "WDT超时",
        10: "DC工作", 11: "低压制动", 15: "FPGA重故障",
    },
    {
        0: "FPGA故障标志", 1: "FPGA通信超时", 2: "FPGA通信错误", 3: "数据错误",
        4: "系统电压过压", 5: "系统电压欠压", 6: "三相电压不平衡", 7: "输出速断",
        8: "输出过流", 9: "直流过压", 10: "温度过高", 11: "系统掉电",
        12: "合预充电电阻故障", 13: "合主接触器故障", 14: "分预充电电阻故障",
        15: "分主接触器故障",
    },
    {
        0: "瞬时过流保护", 1: "光纤通信超时判断", 2: "频率错误报警",
        3: "单元间光纤通信错误报警", 4: "直压不均衡保护",
        # 原表 BIT5、BIT6 同名，仍是两个独立位，不能按中文描述去重。
        5: "输入直压欠压", 6: "输入直压欠压", 7: "输出直流电流过流",
        8: "交流瞬时过压", 9: "硬件保护", 10: "输出直压保护", 15: "调试超时错误",
    },
)
BIT_NAMES = {
    start + offset: bits
    for start in STATUS_STARTS
    for offset, bits in enumerate(_WORD_BITS)
}


@dataclass(frozen=True)
class PCSRegister:
    """单个寄存器的地址、设备、单位及换算信息。地址是唯一标识，名称可以重复。"""

    address: int
    name: str
    device: str
    data_type: str = "int16"
    unit: str = ""
    scale: float = 1.0
    bitfield: bool = False
    access: str = "只读"
    hmi: str = "3x"


def _register(
    address: int,
    name: str,
    device: str,
    unit: str = "",
    scale: float = 1.0,
    bitfield: bool = False,
) -> PCSRegister:
    """构造一个点表项。测量值按 scale 换算，位域需保留完整的无符号寄存器值。"""
    return PCSRegister(address, name, device, unit=unit, scale=scale, bitfield=bitfield)


PCS_REGISTERS: tuple[PCSRegister, ...] = (
    _register(1, "A相交流输入电压", "主控", "V", 0.1),
    _register(2, "B相交流输入电压", "主控", "V", 0.1),
    _register(3, "C相交流输入电压", "主控", "V", 0.1),
    _register(4, "A相交流输入电流", "主控", "A", 0.1),
    _register(5, "B相交流输入电流", "主控", "A", 0.1),
    # 注意：按现有协议表，主控 C 相电流倍率为 0.001，不能套用 A、B 两相的 0.1。
    _register(6, "C相交流输入电流", "主控", "A", 0.001),
    _register(7, "输入总有功率", "主控", "kW", 0.1),
    _register(8, "输入总无功功率", "主控", "kVar", 0.1),
    _register(9, "功率因数", "主控", scale=0.1),
    _register(10, "输入频率", "主控", "Hz", 0.1),
    _register(11, "单元1直压", "主控", "V", 0.1),
    _register(12, "单元2直压", "主控", "V", 0.1),
    _register(13, "单元3直压", "主控", "V", 0.1),
    _register(14, "单元4直压", "主控", "V", 0.1),
    _register(15, "主控IO状态1", "主控", bitfield=True),
    _register(16, "状态字1", "主控", bitfield=True),
    _register(17, "状态字2", "主控", bitfield=True),
    _register(18, "状态字3", "主控", bitfield=True),
    _register(19, "状态字4", "主控", bitfield=True),
    _register(20, "系统故障字L", "主控", bitfield=True),
    _register(21, "系统故障字H", "主控", bitfield=True),
)


def _build_module_registers() -> tuple[PCSRegister, ...]:
    """在主控的 21 个寄存器后追加四个单元，覆盖地址 22–66。"""
    regs = list(PCS_REGISTERS)
    for module, start in enumerate(MODULE_STARTS, 1):
        # 第一单元占 12 个字，其余三个单元各占 11 个字。
        device = f"ACDC{module}"
        regs.extend(
            (
                _register(start, f"单元{module}输入电流A", device, "A", 0.1),
                _register(start + 1, f"单元{module}输入电流B", device, "A", 0.1),
                _register(start + 2, f"单元{module}输入电流C", device, "A", 0.1),
                _register(start + 3, f"单元{module}散热器温度", device, "℃"),
                _register(start + 4, f"单元{module}直流输出电流", device, "A", 0.1),
            )
        )
        # 地址 27 仅出现在第一单元。其余单元的状态字紧接直流输出电流。
        if module == 1:
            regs.append(_register(start + 5, "单元1 IO状态", device, bitfield=True))
            status_start = start + 6
        else:
            status_start = start + 5
        regs.extend(
            _register(status_start + offset, f"单元{module}FPGA状态字{offset + 1}", device, bitfield=True)
            for offset in range(4)
        )
        regs.extend(
            (
                _register(status_start + 4, f"单元{module}故障字1", device, bitfield=True),
                _register(status_start + 5, f"单元{module}故障字2", device, bitfield=True),
            )
        )
    return tuple(regs)


PCS_REGISTERS = _build_module_registers()
REGISTERS_BY_ADDRESS = {register.address: register for register in PCS_REGISTERS}


@dataclass
class PcsData:
    """一帧 PCS 输入数据。raw 按表地址升序保存 66 个原始字。"""

    timestamp: float = 0.0
    raw: list[int] = field(default_factory=list)
    source: str = "real"
    comm_ok: bool = True

    def raw_value(self, address: int) -> int:
        """按表地址读取 16 位无符号值，包括最高位为 1 的状态字。"""
        # 对外传表地址 1–66。仅在取出数组元素时减去地址基准，不能重复减一。
        index = address - ADDRESS_BASE
        if index < 0 or index >= len(self.raw):
            raise IndexError(f"PCS寄存器地址无效或数据未读取: {address}")
        return self.raw[index] & 0xFFFF

    def value(self, address: int) -> int:
        """按补码解释有符号测量值，返回尚未乘倍率的整数。"""
        raw = self.raw_value(address)
        return raw - 0x10000 if raw & 0x8000 else raw

    def engineering_value(self, address: int) -> float:
        """将测量值换算到工程单位，状态字和故障字保留无符号值。"""
        register = REGISTERS_BY_ADDRESS[address]
        value = self.raw_value(address) if register.bitfield else self.value(address)
        return value * register.scale

    def bit_is_set(self, address: int, bit: int) -> bool:
        """按 0–15 的位号读取状态，BIT0 为最低有效位。"""
        if not 0 <= bit <= 15:
            raise ValueError("bit 必须在 0 到 15 之间")
        return bool(self.raw_value(address) & (1 << bit))

    def active_bits(self, address: int) -> dict[int, str]:
        """保留所有置位的位号，未给出含义的位仅用于显示。"""
        if not REGISTERS_BY_ADDRESS[address].bitfield:
            raise ValueError(f"寄存器 {address} 不是状态字")
        value = self.raw_value(address)
        # IO 两组定义的归属待确认。保留置位编号，避免为地址 15 和 27 猜测位含义。
        names = BIT_NAMES.get(address, {})
        return {
            bit: names.get(bit, "预留" if names else "未定义")
            for bit in range(16) if value & (1 << bit)
        }

    def active_faults(self) -> dict[tuple[int, int], str]:
        """按寄存器地址和位号区分各单元同名故障；不把预留位当作故障。"""
        return {
            (address, bit): name
            for address in FAULT_ADDRESSES
            for bit, name in self.active_bits(address).items()
            if bit in BIT_NAMES[address]
        }

    def as_dict(self, *, engineering: bool = True) -> dict[str, int | float]:
        """导出以表地址和名称为键的字典，关闭 engineering 可获取无符号原始值。"""
        result: dict[str, int | float] = {}
        for register in PCS_REGISTERS:
            key = f"{register.address}:{register.name}"
            result[key] = (
                self.engineering_value(register.address)
                if engineering
                else self.raw_value(register.address)
            )
        return result


class PcsModbusClient:
    """PCS 专用只读客户端，仅使用 04H 读取输入寄存器。"""

    def __init__(self, port: str = "COM3", timeout: float = 0.5, baudrate: int = BAUDRATE, slave_id: int = SLAVE_ID):
        """保存串口参数，直至第一次 read_all 才连接。timeout 的单位为秒。"""
        self.port = port
        self.timeout = timeout
        if type(slave_id) is not int or not 1 <= slave_id <= 247:
            raise ValueError("从站地址必须为 1–247 的整数")
        self.slave_id = slave_id
        self.baudrate = baudrate
        self.last_error = ""
        self._ctx: Optional[ModbusRtu] = None
        self._ok_count = 0
        self._fail_count = 0

    def _open(self) -> bool:
        """复用已打开的 RTU 上下文，记录打开失败原因，后续采集仍可重试。"""
        if self._ctx is not None and self._ctx.connected:
            return True
        try:
            ctx = ModbusRtu(self.port, self.baudrate, PARITY, BYTESIZE, STOPBITS)
            ctx.set_slave(self.slave_id)
            ctx.set_response_timeout(self.timeout)
            ctx.connect()
        except (ModbusError, ValueError) as exc:
            self.last_error = str(exc)
            return False
        self._ctx = ctx
        return True

    def read_all(self) -> Optional[PcsData]:
        """从偏移量 0 连读 66 个输入寄存器，失败返回 None 并保留错误信息。"""
        if not self._open():
            self._fail_count += 1
            return None
        assert self._ctx is not None
        try:
            self._ctx.flush()
            # 一次 04H 请求读完主控和四个单元，整帧通过校验后再交给界面。
            registers = self._ctx.read_input_registers(REG_START, REG_COUNT)
        except ModbusError as exc:
            self.last_error = str(exc)
            self._fail_count += 1
            if not self._ctx.connected:
                self.close()
            return None
        self.last_error = ""
        self._ok_count += 1
        return PcsData(timestamp=time.time(), raw=registers, source="real", comm_ok=True)

    def cancel_read(self) -> None:
        """请求打断当前读取。实际关闭和重连由轮询线程处理。"""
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
            return ctx.read_input_registers(REG_START, REG_COUNT)
        except ModbusError:
            return None
        finally:
            ctx.set_slave(self.slave_id)

    def close(self) -> None:
        """释放端口和上下文，不清除当前客户端的统计数据。"""
        if self._ctx is not None:
            self._ctx.close()
            self._ctx = None

    @property
    def stats(self) -> str:
        """提供当前客户端累计成功和失败次数的中文摘要。"""
        return f"成功 {self._ok_count} / 失败 {self._fail_count}"

    @property
    def ok_count(self) -> int:
        """成功读取完整 66 个寄存器的次数。"""
        return self._ok_count

    @property
    def fail_count(self) -> int:
        """累计打开串口或读取寄存器失败的次数。"""
        return self._fail_count


__all__ = [
    "ADDRESS_BASE",
    "BAUDRATE",
    "BIT_NAMES",
    "FAULT_ADDRESSES",
    "FUNCTION_READ_INPUT",
    "MODULE_STARTS",
    "PARITY",
    "PCS_REGISTERS",
    "PCSRegister",
    "PcsData",
    "PcsModbusClient",
    "REG_COUNT",
    "REG_START",
    "REGISTERS_BY_ADDRESS",
    "SLAVE_ID",
    "STATUS_STARTS",
    "STOPBITS",
]
