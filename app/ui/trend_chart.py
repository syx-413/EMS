"""总览页的频率、功率实时趋势。"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import deque
import math
import time

from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
import pyqtgraph as pg

from .theme import current_theme, parse_qcolor


DEFAULT_SECONDS = 24
MIN_SECONDS = 5
MAX_SECONDS = 600
HISTORY_SECONDS = MAX_SECONDS * 2
POWER_STEP_KW = 10


class TimeAxis(pg.AxisItem):
    """实时模式以最新样本为零点，暂停时沿用暂停瞬间的零点。"""

    def __init__(self):
        self.anchor = time.time()
        super().__init__("bottom")

    def set_anchor(self, timestamp: float):
        previous = self.anchor
        self.anchor = timestamp
        if int(previous) != int(timestamp):
            # 刻度位置保持不变，跨秒时刷新 PyQtGraph 缓存的标签。
            self.picture = None
            self.update()

    def tickStrings(self, values, scale, spacing):
        labels = []
        for offset in values:
            stamp = self.anchor + offset
            label = time.strftime("%H:%M:%S", time.localtime(stamp))
            if spacing < 1:
                label += f".{int(stamp * 1000) % 1000:03d}"
            labels.append(label)
        return labels

    def tickValues(self, minVal, maxVal, size):
        if maxVal == 0 and minVal <= -MIN_SECONDS:
            step = max(1, round(-minVal / 6))
            ticks = [float(i) for i in range(0, int(minVal), -step) if i - minVal > step * .55]
            return [(step, [minVal, *reversed(ticks)])]
        return super().tickValues(minVal, maxVal, size)


class DualTrendChart(QWidget):
    """两个图共用时间轴。平移时保留画面，采样仍写入滚动缓存。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.window_seconds = DEFAULT_SECONDS
        self.data: deque[tuple[float, float, float]] = deque(maxlen=HISTORY_SECONDS * 11)
        self.setMinimumHeight(180)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QHBoxLayout()
        header.setContentsMargins(6, 0, 4, 2)
        layout.addLayout(header)
        self.title = QLabel("运行趋势")
        header.addWidget(self.title)
        self.frequency = QLabel("频率  — Hz")
        self.power = QLabel("功率  — kW")
        header.addSpacing(12)
        header.addWidget(self.frequency)
        header.addSpacing(12)
        header.addWidget(self.power)
        header.addStretch()
        self.live = QPushButton("暂停跟随")
        self.live.setCheckable(True)
        self.locked = False
        self.live.toggled.connect(self._toggle_hold)
        header.addWidget(self.live)

        self.canvas = pg.GraphicsLayoutWidget()
        self.canvas.viewport().installEventFilter(self)
        self.canvas.ci.setContentsMargins(0, 2, 42, 0)
        self.canvas.ci.setSpacing(6)
        layout.addWidget(self.canvas, 1)
        self.top = self.canvas.ci.addPlot(row=0, col=0)
        self.time_axis = TimeAxis()
        self.latest_time = self.time_axis.anchor
        self.bottom = self.canvas.ci.addPlot(row=1, col=0, axisItems={"bottom": self.time_axis})
        self.top.hideAxis("bottom")
        self.bottom.getAxis("bottom").enableAutoSIPrefix(False)
        self.bottom.getAxis("bottom").setStyle(hideOverlappingLabels=42)
        for plot, low, high in ((self.top, 49.4, 50.6), (self.bottom, -POWER_STEP_KW, POWER_STEP_KW)):
            plot.setMenuEnabled(False)
            plot.hideButtons()
            view = plot.getViewBox()
            view.setMouseEnabled(x=True, y=False)
            view.setYRange(low, high, padding=0.11)
            plot.getAxis("left").setWidth(46)
            plot.getAxis("left").setTicks([[(v, f"{v:g}") for v in (low, (low + high) / 2, high)]])
            plot.showGrid(y=True, alpha=0.4)
            view.sigRangeChangedManually.connect(self._hold)
        self.top.getViewBox().setXLink(self.bottom.getViewBox())
        self.freq_curve = self.top.plot(antialias=True)
        self.power_curve = self.bottom.plot(antialias=True)
        self._freq_bounds = (49.4, 50.6)
        self._power_limit = POWER_STEP_KW
        self.top.getViewBox().sigXRangeChanged.connect(self._fit_frequency)
        self.bottom.getViewBox().sigXRangeChanged.connect(self._fit_power)
        self.apply_theme()
        self.set_window(DEFAULT_SECONDS)

    def apply_theme(self):
        theme = current_theme()
        self.canvas.setBackground(parse_qcolor(theme.chart_bg))
        for plot in (self.top, self.bottom):
            plot.getViewBox().setBorder(pg.mkPen(parse_qcolor(theme.border)))
            for side in ("bottom", "left"):
                axis = plot.getAxis(side)
                axis.setPen(pg.mkPen(parse_qcolor(theme.border)))
                axis.setTextPen(pg.mkPen(parse_qcolor(theme.muted)))
        for label, curve, color in ((self.frequency, self.freq_curve, theme.accent),
                                    (self.power, self.power_curve, theme.green)):
            label.setStyleSheet(f"color: {color}; font-weight: bold;")
            curve.setPen(pg.mkPen(parse_qcolor(color), width=2))

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and watched is self.canvas.viewport():
            event.accept()
            if self.locked:
                return True
            delta = event.angleDelta()
            steps = (delta.y() or delta.x()) / 120
            if steps:
                self.live.setChecked(True)
                view = self.bottom.getViewBox()
                end = view.viewRange()[0][1] - steps * self.window_seconds / 10
                end = min(0, max(self.window_seconds - self.history_span, end))
                view.setXRange(end - self.window_seconds, end, padding=0)
            return True
        return super().eventFilter(watched, event)

    def set_window(self, seconds: int, locked: bool = False):
        self.window_seconds = seconds if MIN_SECONDS <= seconds <= MAX_SECONDS else DEFAULT_SECONDS
        self.locked = locked
        self.live.setEnabled(not locked)
        self.canvas.setInteractive(not locked)
        self.live.setToolTip("图表操作已锁定" if locked else "滚轮或拖动平移时间轴。暂停跟随时仍会采样。")
        for plot in (self.top, self.bottom):
            view = plot.getViewBox()
            view.setMouseEnabled(x=not locked, y=False)
            view.setLimits(minXRange=self.window_seconds, maxXRange=self.window_seconds,
                           xMin=-HISTORY_SECONDS, xMax=0)
        if self.live.isChecked():
            self.live.setChecked(False)
        else:
            self._toggle_hold(False)

    def _hold(self, _axes):
        if not self.locked:
            self.live.setChecked(True)

    def _toggle_hold(self, held: bool):
        self.live.setText("恢复实时" if held else "暂停跟随")
        if self.locked:
            self.live.setText("操作已锁定")
        mode = "回看" if held else "最近"
        self.title.setText(f"运行趋势 · {mode} {self.window_seconds} 秒")
        age = self.data[-1][0] - self.data[0][0] if self.data else 0
        self.history_span = max(self.window_seconds, age) if held else HISTORY_SECONDS
        for plot in (self.top, self.bottom):
            plot.getViewBox().setLimits(xMin=-self.history_span)
        self._render(held)

    def clear_samples(self):
        """停采或断线时保留坐标系，清除上次采集的曲线和读数。"""
        self.data.clear()
        self.freq_curve.clear()
        self.power_curve.clear()
        self.frequency.setText("频率  — Hz")
        self.power.setText("功率  — kW")
        self.latest_time = time.time()
        self.live.setChecked(False)
        self._render()
        self._fit_frequency()
        self._fit_power()

    def push(self, freq: float, power: float):
        now = time.monotonic()
        self.latest_time = time.time()
        # 按下“暂停跟随”后，画面停在历史位置，采样仍继续。
        # 所以先把新点放进历史队列，再判断这一帧是否需要重画。
        self.data.append((now, float(freq), float(power)))
        while self.data[0][0] < now - HISTORY_SECONDS:
            self.data.popleft()
        if not self.live.isChecked():
            self._render()

    @staticmethod
    def _visible_values(plot, curve):
        """回看时只使用冻结曲线在当前时间窗口内的值。"""
        x, y = curve.getData()
        if x is None or not len(x):
            return []
        left, right = plot.getViewBox().viewRange()[0]
        start, stop = bisect_left(x, left), bisect_right(x, right)
        values = [v for v in y[start:stop] if math.isfinite(v)]
        # 两端可能落在相邻采样点之间，保留边界处的线段，不引入窗口外的峰值。
        for edge, i in ((left, start), (right, stop)):
            if 0 < i < len(x) and x[i - 1] < edge < x[i]:
                ratio = (edge - x[i - 1]) / (x[i] - x[i - 1])
                value = y[i - 1] + ratio * (y[i] - y[i - 1])
                if math.isfinite(value):
                    values.append(value)

        return values

    def _fit_power(self):
        # 充放电共用对称量程，零线位置保持不变。
        values = self._visible_values(self.bottom, self.power_curve)
        peak = max(map(abs, values), default=0)
        limit = max(1, math.ceil(peak / POWER_STEP_KW)) * POWER_STEP_KW
        if limit == self._power_limit:
            return
        self._power_limit = limit
        self.bottom.getViewBox().setYRange(-limit, limit, padding=0.11)
        self.bottom.getAxis("left").setTicks([[(v, str(v)) for v in (-limit, 0, limit)]])

    def _fit_frequency(self):
        values = self._visible_values(self.top, self.freq_curve)
        # 保留正常扫频的刻度，越界时按半赫兹扩展，避免随每个采样点抖动。
        low, high = min(values, default=50), max(values, default=50)
        low = math.floor(low * 2) / 2 if low < 49.4 else 49.4
        high = math.ceil(high * 2) / 2 if high > 50.6 else 50.6
        if (low, high) == self._freq_bounds:
            return
        self._freq_bounds = (low, high)
        self.top.getViewBox().setYRange(low, high, padding=0.11)
        self.top.getAxis("left").setTicks([[(v, f"{v:g}") for v in (low, 50, high)]])

    def _render(self, held=False):
        if not held:
            self.time_axis.set_anchor(self.latest_time)
            self.bottom.getViewBox().setXRange(-self.window_seconds, 0, padding=0)
        if not self.data:
            return
        end = self.data[-1][0]
        samples = []
        for timestamp, freq, power in reversed(self.data):
            samples.append((timestamp - end, freq, power))
            if not held and timestamp <= end - self.window_seconds:
                break
        offsets, frequencies, powers = zip(*reversed(samples))
        self.freq_curve.setData(offsets, frequencies)
        self._fit_frequency()
        self.power_curve.setData(offsets, powers)
        self._fit_power()
        self.frequency.setText(f"频率  {frequencies[-1]:.2f} Hz")
        self.power.setText(f"功率  {powers[-1]:.2f} kW")
