"""频率响应配置使用的稳态 P-f 曲线。"""

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from ..core.protection.power_limit import limit_power
from ..core.strategy.frequency import frequency_request
from .theme import current_theme, parse_qcolor


MIN_HZ, MAX_HZ = 45, 55         # 频率响应曲线的横轴范围。


def steady_request(hz: float, nominal: float, deadband: float, droop: float) -> float:
    """连续确认已满足时的请求值，沿用仿真核心的死区和符号约定。"""
    return frequency_request(hz - nominal, deadband, droop, 1, 0, 0)[0]


class FrequencyChart(QWidget):
    selected = Signal(float)

    def __init__(self, nominal: float, parent=None):
        super().__init__(parent)
        self.nominal = nominal
        self.setMinimumSize(440, 240)
        self.set_curve(0.05, 250, 100, nominal)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("稳态频率响应曲线，点击或拖动选择试算频率")

    def set_curve(self, deadband: float, droop: float, maximum: float, hz: float):
        self.deadband = deadband
        self.droop = droop
        self.maximum = maximum
        self.hz = hz
        self.knee = deadband + maximum / droop
        self.update()

    def power_at(self, hz: float) -> float:
        request = steady_request(hz, self.nominal, self.deadband, self.droop)
        return limit_power(request, self.maximum)[0]

    def plot_rect(self):
        return QRectF(62, 44, self.width() - 94, self.height() - 94)

    def _select(self, event):
        area = self.plot_rect()
        fraction = max(0.0, min(1.0, (event.position().x() - area.left()) / area.width()))
        self.selected.emit(MIN_HZ + (MAX_HZ - MIN_HZ) * fraction)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._select(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._select(event)

    def paintEvent(self, event):
        theme = current_theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), parse_qcolor(theme.chart_bg))
        area = self.plot_rect()
        cx, cy = area.center().x(), area.center().y()

        def point(offset, power):
            return QPointF(area.left() + area.width() * (self.nominal + offset - MIN_HZ) / (MAX_HZ - MIN_HZ),
                           cy - area.height() * power / (2 * self.maximum))

        def label(x, y, text, color):
            p.setPen(parse_qcolor(color))
            p.drawText(QRectF(x - 52, y - 11, 104, 22), Qt.AlignmentFlag.AlignCenter, text)

        for hz in range(MIN_HZ, MAX_HZ + 1):
            x = point(hz - self.nominal, 0).x()
            p.setPen(QPen(parse_qcolor(theme.muted if hz == self.nominal else theme.grid), 1))
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
            label(x, area.bottom() + 15, str(hz), theme.muted)
        for n in range(-2, 3):
            power = n * self.maximum / 2
            y = point(0, power).y()
            p.setPen(QPen(parse_qcolor(theme.muted if n == 0 else theme.grid), 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            label(30, y, f"{power:g}", theme.muted)
        label(30, 19, "kW", theme.text)
        label(cx, self.height() - 11, "频率 (Hz)", theme.text)
        label(cx, 19, "死区", theme.yellow)
        shade = parse_qcolor(theme.yellow)
        shade.setAlpha(30)
        p.fillRect(QRectF(point(-self.deadband, self.maximum), point(self.deadband, -self.maximum)), shade)
        for side, color, name in ((-1, theme.green, "放电 +"), (1, theme.accent, "充电 −")):
            label(cx + side * area.width() * .34, 19, name, color)
            end = (MIN_HZ if side < 0 else MAX_HZ) - self.nominal
            knee = side * min(self.knee, abs(end))
            line = [point(side * self.deadband, 0), point(knee, self.power_at(self.nominal + knee)),
                    point(end, self.power_at(self.nominal + end))]
            fill = parse_qcolor(color)
            fill.setAlpha(32)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(fill)
            p.drawPolygon(QPolygonF(line + [point(end, 0)]))
            p.setPen(QPen(parse_qcolor(color), 3))
            p.drawPolyline(QPolygonF(line))
        p.setPen(QPen(parse_qcolor(theme.yellow), 3))
        p.drawLine(point(-self.deadband, 0), point(self.deadband, 0))
        marker = point(self.hz - self.nominal, self.power_at(self.hz))
        p.setPen(QPen(parse_qcolor(theme.text), 1, Qt.PenStyle.DashLine))
        p.drawLine(QPointF(marker.x(), area.top()), QPointF(marker.x(), area.bottom()))
        p.setBrush(parse_qcolor(theme.yellow))
        p.setPen(QPen(parse_qcolor(theme.text), 2))
        p.drawEllipse(marker, 5, 5)
        p.end()
