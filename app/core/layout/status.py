"""原设备页的状态显示定义，不参与告警判断。"""
from dataclasses import dataclass

from ..station import point_key, point_label, valid_station
from .binding import BindingSpec

PCS_FAULTS = (
    "EPO故障", "IGBT OCP故障", "母线硬件过压故障",
    "功率模块逐波限流故障", "平衡模块逐波限流故障", "24V电源故障",
    "风扇故障", "外部输入干接点3故障", "电感过温故障标志",
    "功率模块过温故障", "平衡模块过温故障", "15V电源故障",
    "系统火警故障", "外部输入干接点1故障", "外部输入干接点2故障",
    "环境温度过高故障", "干接点过温故障", "STS通信故障",
    "BMS通信故障", "从机CAN通信故障", "EMS通信故障",
    "预留", "电网频率异常", "直流母线欠压",
)
BMS_STATES = (
    "初始状态", "充电", "放电",
    "放完", "维护", "禁充",
    "禁放", "充放禁止", "故障",
)
BMS_FAULTS = (
    "电压欠压", "电压过压", "充电电流",
    "放电电流", "单体欠压", "单体过压",
    "单体欠温", "单体过温", "SOC低",
    "SOH低", "单体压差", "单体温差",
)

TABLES = {"pcs_fault": PCS_FAULTS, "bms_state": BMS_STATES, "bms_fault": BMS_FAULTS}
SIGNALS = {
    "comm": "EMS 通信故障", "freq": "电网频率异常", "charge": "充电", "discharge": "放电",
    "high": "SOC 达上限", "low": "SOC 达下限", "fault": "系统故障",
}
# 仅下列模拟项有动态来源，其他未配置项沿用内置的静态显示。
DEFAULT_SIGNALS = {
    "pcs_fault/20": "comm", "pcs_fault/22": "freq",
    "bms_state/1": "charge", "bms_state/2": "discharge", "bms_state/5": "high",
    "bms_state/6": "low", "bms_state/8": "fault",
}


def status_key(name, row, col):
    # PCS 左右各 12 项，同一对名称与状态共用一个键。
    return f"{name}/{row + (12 if name == 'pcs_fault' and col >= 2 else 0)}"


@dataclass
class StatusChannel:
    source: str = "default"
    address: int = 0
    bit: int = 0
    low: str = "正常"
    high: str = "故障"
    low_color: str = "green"
    high_color: str = "red"
    slave_id: int | None = None

    def binding_error(self, sources):
        if self.source in ("3x", "4x"):
            return BindingSpec(self.source, self.address, self.bit, self.slave_id).error(sources)
        return ""

    def read(self, key, sources, registers, signals):
        if self.source in ("3x", "4x"):
            station_key = point_key(self.source, self.address, self.slave_id)
            origin = f"{point_label(station_key)} · BIT{self.bit}"
            error = self.binding_error(sources)
            if error:
                return "绑定失效", "red", f"{origin} · {error}"
            word = registers.get(station_key)
            if word is None:
                return "—", "muted", f"{origin} · 无数据"
            active = bool(word & (1 << self.bit))
        else:
            signal = DEFAULT_SIGNALS.get(key) if self.source == "default" else self.source
            origin = f"本地仿真 · {SIGNALS[signal]}" if signal else "内置模拟占位"
            active = signals[signal] if signal else False
        text = self.high if active else self.low
        return text, self.high_color if active else self.low_color, f"{origin} · {text}"


@dataclass
class StatusRow:
    title: str
    channels: list[StatusChannel]

    @classmethod
    def default(cls, key):
        name, _, index = key.partition("/")
        if name not in TABLES or not index.isdecimal() or int(index) >= len(TABLES[name]):
            raise ValueError("状态项无效")
        title = TABLES[name][int(index)]
        if name == "bms_fault":
            return cls(title, [StatusChannel(low="●", high="●") for _ in range(3)])
        if name == "bms_state" and index != "8":
            color = {"1": "accent", "2": "yellow"}.get(index, "red")
            return cls(title, [StatusChannel(high="动作", high_color=color)])
        return cls(title, [StatusChannel()])

    def validate(self, key, colors):
        if len(self.channels) != len(self.default(key).channels):
            raise ValueError("状态列数量不匹配")
        for ch in self.channels:
            if (ch.source not in ("3x", "4x", "default", *SIGNALS)
                    or (ch.slave_id is not None and not valid_station(ch.slave_id))
                    or type(ch.address) is not int or not 0 <= ch.address <= 65535
                    or type(ch.bit) is not int or not 0 <= ch.bit <= 15
                    or ch.low_color not in colors or ch.high_color not in colors
                    or not all(isinstance(v, str) and 0 < len(v.strip()) <= 64
                               for v in (self.title, ch.low, ch.high))):
                raise ValueError("状态绑定参数无效")
