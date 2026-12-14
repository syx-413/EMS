"""24 小时计划功率图，数据由策略页的计划表提供。"""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QLinearGradient, QPainter
from PySide6.QtWidgets import QToolTip, QWidget

from .theme import current_theme, parse_qcolor


class PlanChart(QWidget):
    selected = Signal(int)
    edit_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.values = (0.0,) * 24
        self.selection = None
        self.hover = None
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("24 小时计划功率，单击选择时段，双击编辑功率")
        self.setMinimumHeight(60)
        self.setMaximumHeight(144)

    def set_plan(self, values, selection):
        self.values = tuple(values)
        self.selection = selection
        self.update()

    def _hour(self, event):
        return min(23, max(0, int(event.position().x() * 24 / self.width())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.selected.emit(self._hour(event))

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.edit_requested.emit(self._hour(event))

    def mouseMoveEvent(self, event):
        hour = self._hour(event)
        if self.hover != hour:
            self.hover = hour
            self.update()
        value = self.values[hour]
        action = "充电" if value < 0 else "放电" if value > 0 else "待机"
        text = f"{hour:02d}:00 – {(hour + 1) % 24:02d}:00   {action}  {value:g} kW"
        QToolTip.showText(event.globalPosition().toPoint(), text, self)

    def leaveEvent(self, event):
        self.hover = None
        QToolTip.hideText()
        self.update()

    def paintEvent(self, event):
        theme = current_theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), parse_qcolor(theme.chart_bg))
        width = self.width() / 24
        label_height = p.fontMetrics().height() + 3
        zero = (self.height() - label_height) / 2
        peak = max(map(abs, self.values)) or 1
        p.setPen(parse_qcolor(theme.grid))
        p.drawLine(0, int(zero), self.width(), int(zero))
        for hour, value in enumerate(self.values):
            x = width * hour
            active = hour == self.selection
            if active or hour == self.hover:
                tint = parse_qcolor(theme.accent)
                tint.setAlpha(55 if active else 26)
                p.fillRect(QRectF(x + 1, 0, width - 2, self.height()), tint)
            if value:
                h = max(2.0, abs(value) / peak * (zero - 5))
                top = zero - h if value > 0 else zero
                color = parse_qcolor(theme.green if value > 0 else theme.accent)
                fill = QLinearGradient(0, zero, 0, zero - h if value > 0 else zero + h)
                fill.setColorAt(0, color.darker(140))
                fill.setColorAt(1, color)
                p.setBrush(fill)
                p.setPen(Qt.PenStyle.NoPen)
                p.drawRoundedRect(QRectF(x + width * .21, top, width * .58, h), 2, 2)
            p.setPen(parse_qcolor(theme.accent if active else theme.muted))
            p.drawText(QRectF(x, self.height() - label_height, width, label_height),
                       Qt.AlignmentFlag.AlignCenter, f"{hour:02d}")
        p.end()
