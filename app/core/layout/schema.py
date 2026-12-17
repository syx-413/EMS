"""布局格式。保留旧版扁平字段以兼容已安装的设备。"""
from dataclasses import asdict, dataclass, field
from uuid import uuid4
import json

from ..station import point_key, point_label, valid_station
from .binding import BindingSpec, PresentationSpec
from .status import StatusChannel, StatusRow

WIDTH, HEIGHT = 1000, 600
MAX_ITEMS = 100
GRID = 10
LAMP_COLORS = (
    ("绿色", "green"),
    ("红色", "red"),
    ("黄色", "yellow"),
    ("蓝色", "accent"),
    ("灰色", "muted"),
)
LAMP_COLOR_KEYS = {key for _, key in LAMP_COLORS}


@dataclass
class TableCell:
    text: str = ""
    area: str = "3x"
    address: int = 1
    bit: int = -1
    unit: str = ""
    scale: float | None = None
    static: bool = True
    color: str = ""
    slave_id: int | None = None

    def binding_error(self, sources):
        return "" if self.static else BindingSpec(self.area, self.address, self.bit, self.slave_id).error(sources)

    def valid(self):
        if self.slave_id is not None and not valid_station(self.slave_id):
            return False
        return (self.area in ("3x", "4x") and isinstance(self.text, str) and len(self.text) <= 64
                and isinstance(self.unit, str) and len(self.unit) <= 32
                and isinstance(self.static, bool)
                and isinstance(self.color, str) and (not self.color or self.color in LAMP_COLOR_KEYS)
                and (self.scale is None or (type(self.scale) in (int, float) and self.scale != 0
                                            and abs(self.scale) <= 1e100))
                and all(type(v) is int for v in (self.address, self.bit))
                and 0 <= self.address <= 65535 and -1 <= self.bit < 16)

    def reading(self, sources, registers):
        if self.static:
            return self.text, None, self.color
        value = BindingSpec(self.area, self.address, self.bit, self.slave_id).evaluate(
            sources, registers, PresentationSpec("", self.unit, self.scale, self.color))
        return value.text, value.active, self.color


@dataclass
class Tile:
    area: str
    address: int
    bit: int = -1
    title: str = ""
    x: int = 10
    y: int = 10
    width: int = 220
    height: int = 90
    alarm: bool = False
    unit: str = ""
    scale: float | None = None
    static: bool = False
    color: str = ""
    kind: str = "value"
    columns: list[str] = field(default_factory=list)
    rows: list[list[TableCell]] = field(default_factory=list)
    widget_id: str = field(default_factory=lambda: uuid4().hex)
    locked: bool = False
    slave_id: int | None = None

    def __post_init__(self):
        if self.kind == "table" and isinstance(self.rows, list):
            self.rows = [[cell if isinstance(cell, TableCell) else TableCell(**cell) for cell in row]
                         for row in self.rows]

    @property
    def key(self):
        return point_key(self.area, self.address, self.slave_id)

    def binding_error(self, sources):
        return "" if self.static else BindingSpec(self.area, self.address, self.bit, self.slave_id).error(sources)

    def valid(self):
        if self.slave_id is not None and not valid_station(self.slave_id):
            return False
        common = (isinstance(self.locked, bool) and self.kind in ("value", "table") and self.area in ("3x", "4x")
                and isinstance(self.title, str) and len(self.title) <= 64
                and isinstance(self.static, bool) and isinstance(self.unit, str) and len(self.unit) <= 32
                and isinstance(self.color, str) and (not self.color or self.color in LAMP_COLOR_KEYS)
                and (self.scale is None or (type(self.scale) in (int, float) and self.scale != 0
                                            and abs(self.scale) <= 1e100))
                and all(type(v) is int for v in (self.address, self.bit, self.x, self.y, self.width, self.height))
                and 0 <= self.address <= 65535 and -1 <= self.bit < 16 and isinstance(self.alarm, bool)
                and 100 <= self.width <= WIDTH and 60 <= self.height <= HEIGHT
                and 0 <= self.x <= WIDTH - self.width and 0 <= self.y <= HEIGHT - self.height)
        if not common:
            return False
        if self.kind != "table":
            return self.rows == [] and self.columns == []
        return (isinstance(self.columns, list) and 1 <= len(self.columns) <= 8
                and all(isinstance(name, str) and 1 <= len(name) <= 32 for name in self.columns)
                and isinstance(self.rows, list) and 1 <= len(self.rows) <= 30
                and all(isinstance(row, list) and len(row) == len(self.columns)
                        and all(isinstance(cell, TableCell) and cell.valid() for cell in row)
                        for row in self.rows))

    def lamp_color(self, theme):
        key = self.color if self.color in LAMP_COLOR_KEYS else ("red" if self.alarm else "green")
        return getattr(theme, key)

    def reading(self, sources, registers):
        if self.kind == "table":
            return self.title or "自定义表格", "表格", None
        if self.static:
            return "", self.title, None
        value = BindingSpec(self.area, self.address, self.bit, self.slave_id).evaluate(
            sources, registers, PresentationSpec(self.title, self.unit, self.scale, self.color, self.alarm))
        return value.title, value.text, value.active


VERSION = 1


@dataclass
class DeviceLayoutConfig:
    panels: dict[str, list[float]] = field(default_factory=dict)
    row_bindings: dict[str, Tile] = field(default_factory=dict)
    widgets: list[Tile] = field(default_factory=list)
    statuses: dict[str, StatusRow] = field(default_factory=dict)

    def validate(self):
        for rect in self.panels.values():
            if not (isinstance(rect, list) and len(rect) == 4
                    and all(type(v) in (float, int) and 0 <= v <= 1 for v in rect)):
                raise ValueError("面板坐标无效")
        for key, tile in self.row_bindings.items():
            name, _, index = key.partition("/")
            if not name or not index.isdecimal() or len(index) > 6 or tile.kind != "value" or not tile.valid():
                raise ValueError("测量行绑定无效")
        for key, status in self.statuses.items():
            status.validate(key, LAMP_COLOR_KEYS)
        ids = set()
        if len(self.widgets) > MAX_ITEMS:
            raise ValueError("控件过多")
        for widget in self.widgets:
            uid = widget.widget_id
            if not isinstance(uid, str) or not uid or uid in ids or not widget.valid():
                raise ValueError("控件无效或标识重复")
            ids.add(uid)

    @classmethod
    def decode(cls, layout, dashboard):
        data = json.loads(layout or "{}")
        items = json.loads(dashboard or "[]")
        if not isinstance(data, dict) or not isinstance(items, list):
            raise ValueError("布局格式无效")
        # 无版本的旧配置沿用原面板名和固定行键，首次保存时写入控件 ID。
        version = data.get("version", VERSION)
        if type(version) is not int or version != VERSION:
            raise ValueError("不支持的布局版本")
        config = cls(data.get("panels", {}),
                     {k: Tile(**v) for k, v in data.get("rows", {}).items()},
                     [Tile(**v) for v in items],
                     {k: StatusRow(v.get("title"), [StatusChannel(**c) for c in v.get("channels", [])])
                      for k, v in data.get("statuses", {}).items()})
        config.validate()
        return config

    def encode(self):
        self.validate()
        layout = {"version": VERSION, "panels": self.panels,
                  "statuses": {k: asdict(v) for k, v in self.statuses.items()},
                  "rows": {k: asdict(v) for k, v in self.row_bindings.items()}}
        return (json.dumps(layout, ensure_ascii=False),
                json.dumps([asdict(t) for t in self.widgets], ensure_ascii=False))

    def invalid_bindings(self, sources):
        def check(label, item):
            error = item.binding_error(sources)
            if error:
                yield f"{label} · {point_label(point_key(item.area, item.address, item.slave_id))} · {error}"

        for status in self.statuses.values():
            for ch in status.channels:
                error = ch.binding_error(sources)
                if error:
                    yield f"{status.title} · {point_label(point_key(ch.source, ch.address, ch.slave_id))} BIT{ch.bit} · {error}"
        for key, tile in self.row_bindings.items():
            yield from check(key, tile)
        for i, tile in enumerate(self.widgets, 1):
            label = tile.title or f"控件 {i}"
            if tile.kind == "table":
                for r, row in enumerate(tile.rows, 1):
                    for c, cell in enumerate(row, 1):
                        yield from check(f"{label} [{r},{c}]", cell)
            else:
                yield from check(label, tile)


@dataclass
class WorkspaceLayout:
    devices: dict[str, DeviceLayoutConfig]
    version: int = VERSION
