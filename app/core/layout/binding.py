"""点位解析与显示规则。缺少实时采样和无效绑定是两种不同状态。"""
from dataclasses import dataclass, replace

from ..station import point_key

# 显示规范
@dataclass(frozen=True)
class PresentationSpec:
    title: str = ""
    unit: str = ""
    scale: float | None = None
    color: str = ""
    alarm: bool = False

# 绑定规范
@dataclass(frozen=True)
class BindingValue:
    title: str
    text: str
    active: bool | None = None
    error: str = ""

    @property
    def valid(self):
        return not self.error

# 绑定规范
@dataclass(frozen=True)
class BindingSpec:
    area: str
    address: int
    bit: int = -1
    slave_id: int | None = None

    @property
    def key(self):
        return point_key(self.area, self.address, self.slave_id)

    def error(self, sources):
        source = sources.get(self.key)
        if not source:
            return "点位不存在"
        if self.bit >= 0 and source[0].words != 1:
            return "位绑定需要单寄存器"
        return ""

    # “绑定失效”表示点表里找不到匹配项或位类型不合适。“—”表示绑定有效但暂时没读数。
    def evaluate(self, sources, registers, display: PresentationSpec):
        error = self.error(sources)
        if error:
            return BindingValue(display.title or f"{self.area} / {self.address}", "绑定失效", error=error)
        point, rows = sources[self.key]
        raw = point.raw_word(registers)
        if self.bit < 0:
            if display.scale is not None:
                # 同一电压点可以在两个控件里按不同倍率显示。只替换本次读数用的副本，
                # 否则改一个仪表的倍率，另一个仪表的读数也会跟着变。
                point = replace(point, scale=display.scale)
            text = point.read(registers)
            unit = display.unit or point.unit
            if rows and raw is not None:
                text = f"0x{raw:04X}"
            elif text != "—" and unit and point.unit != "按位解析":
                text += f" {unit}"
            return BindingValue(display.title or point.name, text)
        row = next((item for item in rows if item[0] == self.bit), None)
        name, low, high = row[1:4] if row else ("", "0", "1")
        active = None if raw is None else bool(raw & (1 << self.bit))
        suffix = f" {name}" if name and name != "未定义" else ""
        title = display.title or f"{point.name} · BIT{self.bit}{suffix}"
        return BindingValue(title, "—" if active is None else high if active else low, active)
