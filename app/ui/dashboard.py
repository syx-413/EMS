"""设备组态画面。以 1000 × 600 为布局坐标，按可用空间缩放。"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QRegion
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QDialogButtonBox,
    QVBoxLayout, QWidget,
)

from .theme import current_theme

WIDTH, HEIGHT = 1000, 600
MAX_ITEMS = 100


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

    @property
    def key(self):
        return self.area, self.address

    def valid(self):
        return (self.area in ("3x", "4x") and isinstance(self.title, str) and len(self.title) <= 64
                and isinstance(self.static, bool) and isinstance(self.unit, str) and len(self.unit) <= 32
                and (self.scale is None or (type(self.scale) in (int, float) and self.scale != 0
                                            and abs(self.scale) <= 1e100))
                and all(type(v) is int for v in (self.address, self.bit, self.x, self.y, self.width, self.height))
                and 0 <= self.address <= 65535 and -1 <= self.bit < 16 and isinstance(self.alarm, bool)
                and 100 <= self.width <= WIDTH and 60 <= self.height <= HEIGHT
                and 0 <= self.x <= WIDTH - self.width and 0 <= self.y <= HEIGHT - self.height)

    def reading(self, sources, registers):
        if self.static:
            return "", self.title, None
        source = sources.get(self.key)
        if not source or (self.bit >= 0 and not source[1]):
            return self.title or f"{self.area} / {self.address}", "绑定失效", None
        point, rows = source
        raw = point.raw_word(registers)
        if self.bit < 0:
            if self.scale is not None:
                point = replace(point, scale=self.scale)
            text = point.read(registers)
            if rows and raw is not None:
                text = f"0x{raw:04X}"
            elif text != "—" and not rows and (self.unit or point.unit) and point.unit != "按位解析":
                text += f" {self.unit or point.unit}"
            return self.title or point.name, text, None
        _, name, low, high, _ = rows[self.bit]
        active = None if raw is None else bool(raw & (1 << self.bit))
        title = self.title or f"{point.name} · BIT{self.bit} {name}"
        return title, "—" if active is None else high if active else low, active


class Canvas(QWidget):

    def __init__(self, device, points):
        super().__init__()
        self.editing = False
        self.current = -1
        self.drag = None
        self.registers = {}
        self.device = device
        self.set_points(points)
        self.tiles: list[Tile] = []

    def serialize(self):
        return json.dumps([asdict(t) for t in self.tiles], ensure_ascii=False)

    def set_points(self, points):
        self.sources = {p.key: (p, p.bit_rows(self.device)) for p in points}
        self.registers = {}
        self.update()

    def bounds(self, tile):
        sx, sy = self.width() / WIDTH, self.height() / HEIGHT
        return QRectF(tile.x * sx, tile.y * sy, tile.width * sx, tile.height * sy)

    def sync_mask(self):
        region = QRegion()
        for tile in self.tiles:
            region |= QRegion(self.bounds(tile).toAlignedRect())
        self.setMask(region)
        self.setVisible(bool(self.tiles))
        self.raise_()
        self.update()

    def paintEvent(self, event):
        theme = current_theme()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(theme.bg))
        center = Qt.AlignmentFlag.AlignCenter
        for i, tile in enumerate(self.tiles):
            rect = self.bounds(tile)
            selected = self.editing and i == self.current
            painter.setPen(QPen(QColor(theme.accent if selected else theme.border), 2 if selected else 1))
            painter.setBrush(QColor(theme.panel))
            painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 5, 5)
            name, value, active = tile.reading(self.sources, self.registers)
            font = self.font()
            font.setPixelSize(max(10, min(18, int(rect.height() * .21))))
            painter.setFont(font)
            painter.setPen(QColor(theme.text))
            title = painter.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(rect.width()) - 10)
            painter.drawText(QRectF(rect.x(), rect.y(), rect.width(), rect.height() * .44), center, title)
            font.setBold(True)
            font.setPixelSize(max(11, min(34, int(rect.height() * .31))))
            painter.setFont(font)
            area = rect.adjusted(5, rect.height() * .4, -5, -3)
            if tile.static:
                area = rect.adjusted(5, 2, -5, -2)
            color = theme.accent
            if tile.bit >= 0:
                color = (theme.red if tile.alarm else theme.green) if active else theme.muted
                value = ("● " if active else "○ ") + value
            painter.setPen(QColor(color))
            while font.pixelSize() > 11 and painter.fontMetrics().horizontalAdvance(value) > area.width():
                font.setPixelSize(font.pixelSize() - 1)
                painter.setFont(font)
            painter.drawText(area, center, painter.fontMetrics().elidedText(
                value, Qt.TextElideMode.ElideRight, int(area.width())))
            if selected:
                painter.fillRect(QRectF(rect.right() - 11, rect.bottom() - 11, 11, 11), QColor(theme.accent))
        painter.end()

    def mousePressEvent(self, event):
        if not self.editing or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        for i in reversed(range(len(self.tiles))):
            tile = self.tiles[i]
            rect = self.bounds(tile)
            if rect.contains(pos):
                resize = (rect.right() - pos.x() < 15 and rect.bottom() - pos.y() < 15)
                self.drag = (pos, QPointF(tile.x, tile.y), tile.width, tile.height, resize)
                self.current = i
                self.update()
                return

    def mouseMoveEvent(self, event):
        if not self.drag or self.current < 0:
            return
        pos, origin, width, height, resize = self.drag
        delta = event.position() - pos
        dx = round(delta.x() * WIDTH / self.width())
        dy = round(delta.y() * HEIGHT / self.height())
        tile = self.tiles[self.current]
        if resize:
            tile.width = min(WIDTH - tile.x, max(100, width + dx))
            tile.height = min(HEIGHT - tile.y, max(60, height + dy))
        else:
            tile.x = max(0, min(WIDTH - width, int(origin.x()) + dx))
            tile.y = max(0, min(HEIGHT - height, int(origin.y()) + dy))
        self.sync_mask()

    def mouseReleaseEvent(self, event):
        self.drag = None


class BindingDialog(QDialog):
    """只修改当前显示项，不回写数据源和采集参数。"""

    def __init__(self, canvas, tile, row=False):
        super().__init__(canvas.parentWidget())
        self.setWindowTitle("测量行属性" if row else "控件属性")
        self.setMinimumWidth(440)
        self.tile = tile
        self.sources = canvas.sources
        self.row = row
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.point = QComboBox()
        self.point.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.point.setMinimumContentsLength(20)
        for p, _ in self.sources.values():
            self.point.addItem(f"{p.area} / {p.address}   {p.name}", p.key)
        if not row:
            self.point.addItem("固定文本")
        self.mode = QComboBox()
        self.title = QLineEdit(tile.title)
        self.title.setMaxLength(64)
        self.title.setPlaceholderText("留空跟随点位名称")
        self.unit = QLineEdit(tile.unit)
        self.unit.setMaxLength(32)
        self.scale = QLineEdit("" if tile.scale is None else str(tile.scale))
        self.color = QComboBox()
        self.color.addItems(["绿色", "红色"])
        self.color.setCurrentIndex(int(tile.alarm))
        for label, field in (("绑定点位", self.point), ("显示方式", self.mode), ("名称或文本", self.title),
                             ("单位", self.unit), ("倍率", self.scale), ("亮灯颜色", self.color)):
            form.addRow(label, field)
        self.note = QLabel("单位、倍率留空时跟随点表。位名称和状态文字在编辑点表中配置。")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        bar = QDialogButtonBox()
        bar.addButton("应用", QDialogButtonBox.ButtonRole.AcceptRole)
        bar.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        bar.accepted.connect(self.apply)
        bar.rejected.connect(self.reject)
        layout.addWidget(bar)
        keys = list(self.sources)
        self.point.setCurrentIndex(len(keys) if tile.static else keys.index(tile.key) if tile.key in keys else -1)
        self.point.currentIndexChanged.connect(self.fill)
        self.mode.currentIndexChanged.connect(self.sync)
        self.fill()
        self.mode.setCurrentIndex(tile.bit + 1)

    def fill(self):
        self.mode.clear()
        if self.point.currentData():
            p, rows = self.sources[tuple(self.point.currentData())]
            self.unit.setPlaceholderText(p.unit)
            self.scale.setPlaceholderText(str(p.scale))
            self.mode.addItem("十六进制" if rows else "数值")
            for i, name, *_ in rows:
                self.mode.addItem(f"状态灯 · BIT{i} {name}")
        else:
            self.mode.addItem("文本")
        self.sync()

    def sync(self):
        numeric = self.mode.currentIndex() == 0 and self.mode.currentText() == "数值"
        self.unit.setEnabled(numeric)
        self.scale.setEnabled(numeric)
        self.color.setEnabled(self.mode.currentIndex() > 0)

    def apply(self):
        if self.point.currentIndex() < 0 or self.mode.currentIndex() < 0:
            self.note.setText("请选择有效点位和显示方式。")
            return
        static = not self.point.currentData()
        title = self.title.text().strip()
        if static and not title:
            self.note.setText("请填写文本。")
            return
        scale = None
        if self.scale.isEnabled() and self.scale.text().strip():
            try:
                scale = float(self.scale.text())
                if not math.isfinite(scale) or scale == 0 or abs(scale) > 1e100:
                    raise ValueError
            except ValueError:
                self.note.setText("请填写有效的非零倍率。")
                return
        area, address = self.point.currentData() or ("3x", 0)
        self.tile = replace(self.tile, area=area, address=address, bit=self.mode.currentIndex() - 1,
                            static=static, title=title, unit=self.unit.text().strip() if self.unit.isEnabled() else "",
                            scale=scale, alarm=bool(self.color.currentIndex()))
        self.accept()
