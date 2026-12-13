# -*- coding: utf-8 -*-
"""自定义 Qt 控件，供主窗口与 Qt Designer 布局使用。

Led             圆形状态指示灯 + 文字标签（属性 ledText / ledColor 可在 .ui 中设置）
DualTrendChart  合并趋势图：上段频率、下段功率，共享底部真实时间轴
WiringDiagram   系统主接线图：两路锂电池簇 + 一路超容汇入 0.4kV/600kW 母线

本模块不依赖 hmi.py。接线图只用于展示，支路示意数据不参与 EMS 控制。
"""
from __future__ import annotations

from collections import deque

from PySide6.QtCore import Qt, Property, QSize
from PySide6.QtGui import QColor, QPainter, QPen, QFont
from PySide6.QtWidgets import QWidget

# 单独预览控件时可能没有应用包上下文，主题加载失败时仍可用本地配色绘制。
try:
    from .theme import current_theme as _get_theme, parse_qcolor as _qcolor
except Exception:
    _get_theme = None
    _qcolor = QColor

# ------------------------------- 配色 -------------------------------
C_BG = "#071a40"
C_PANEL = "#0a2a5e"
C_PANEL2 = "#0e316e"
C_BLUE = "#16488f"
C_GRID = "#497dbd"
C_LINE = "#2d6bb0"
C_CYAN = "#78dcff"
C_TEXT = "#d7ebff"
C_MUTED = "#9ab8d8"
C_GREEN = "#46eb82"
C_RED = "#ff5f5f"
C_YELLOW = "#ffe65a"
C_WHITE = "#f5faff"


class Led(QWidget):
    """圆形状态指示灯 + 文字标签。

    .ui 中可通过动态属性 ledText / ledColor 设置文字与点亮颜色：
        <property name="ledText"><string>运行</string></property>
        <property name="ledColor"><string>#46eb82</string></property>
    """

    def __init__(self, parent=None):
        """指示灯默认熄灭，标签和点亮颜色可由生成的界面代码设置。"""
        super().__init__(parent)
        self._text = ""
        self._color = QColor(C_GREEN)
        self.on = False
        self.setMinimumSize(22, 22) # 最小尺寸，避免 Designer 中被压扁

    # ---- Designer 可编辑属性 ----
    def getLedText(self):
        """读取 Qt 属性 ledText 对应的显示文字。"""
        return self._text

    def setLedText(self, value):
        """将属性值转成字符串，安排下一次重绘。"""
        self._text = str(value)
        self.update()

    def getLedColor(self):
        """以十六进制字符串返回点亮颜色，供 Qt 属性系统读取。"""
        return self._color.name()

    def setLedColor(self, value):
        """仅应用 QColor 可以解析的颜色，输入无效时沿用旧值。"""
        c = QColor(value)
        if c.isValid():
            self._color = c
            self.update()

    ledText = Property(str, getLedText, setLedText)
    ledColor = Property(str, getLedColor, setLedColor)

    def set_on(self, value: bool) -> None:
        """只在明暗状态变化时请求刷新，避免采样周期内的重复重绘。"""
        value = bool(value)
        if value != self.on:
            self.on = value
            self.update()

    def sizeHint(self):
        """有文字时为标签预留宽度，无文字时只占用灯的位置。"""
        return QSize(70 if self._text else 22, 22)

    def paintEvent(self, event):
        """按状态选择灯色，边框、熄灭色和文字沿用当前主题。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t = _get_theme() if _get_theme else None
        off_col = QColor(t.led_off) if t else QColor("#243a5c")
        border_col = QColor(t.led_border) if t else QColor("#8fb4d8")
        text_col = QColor(t.text) if t else QColor(C_TEXT)
        color = self._color if self.on else off_col
        p.setBrush(color)
        p.setPen(QPen(border_col, 1))
        d = min(14, self.height() - 2)
        p.drawEllipse(2, int((self.height() - d) / 2), d, d)
        if self._text:
            p.setPen(text_col)
            p.drawText(d + 6, 0, self.width() - d - 6, self.height(),
                       Qt.AlignmentFlag.AlignVCenter, self._text)


class DualTrendChart(QWidget):
    """合并趋势图：上段频率曲线、下段功率曲线，共用底部真实时间轴。

    纯 QPainter 绘制，不依赖 QtCharts；每项数据记录 (时间戳, 频率, 功率)。
    """

    def __init__(self, parent=None):
        """设置频率与功率各自的纵轴范围，最多缓存最近 240 个采样点。"""
        super().__init__(parent)
        self.freq_range = (49.4, 50.6)
        self.power_range = (-100.0, 100.0)
        # 这里限制的是点数。采样间隔改变时，横轴覆盖的实际时长也会改变。
        self.data = deque(maxlen=240)
        self.setMinimumHeight(180)

    def push(self, freq: float, power: float) -> None:
        """为同一次采集的频率（Hz）和有功功率（kW）记录一个本地时间戳。"""
        import time as _time
        self.data.append((_time.time(), float(freq), float(power)))
        self.update()

    def _draw_segment(self, p, top, bottom, left, right, idx, lo, hi, color, name, unit):
        """按时间戳绘制一段曲线，索引 1 取频率，索引 2 取功率。"""
        import time as _time
        t = _get_theme() if _get_theme else None
        grid_c = t.grid if t else C_GRID
        line_c = t.border if t else C_LINE
        muted_c = t.muted if t else C_MUTED
        # 纵轴范围需满足 hi > lo，后面以此跨度把采样值映射到像素。
        span = hi - lo
        p.setPen(QPen(_qcolor(grid_c), 1, Qt.PenStyle.DotLine))
        for i in range(5):
            y = top + (bottom - top) * i / 4.0
            p.drawLine(left, int(y), right, int(y))
        p.setPen(QPen(_qcolor(line_c), 1))
        p.drawRect(left, top, right - left, bottom - top)

        f = QFont("Microsoft YaHei", 8)
        p.setFont(f)
        p.setPen(_qcolor(muted_c))
        for val, yoff in ((hi, 0), ((hi + lo) / 2.0, (bottom - top) / 2.0), (lo, bottom - top)):
            p.drawText(1, int(top + yoff - 7), left - 5, 14, Qt.AlignmentFlag.AlignRight, f"{val:g}")

        p.setPen(QColor(color))
        p.drawText(left + 5, top + 2, 200, 15, Qt.AlignmentFlag.AlignLeft,
                   f"● {name}  {lo:g}~{hi:g} {unit}")
        if not self.data:
            return

        t0, t1 = self.data[0][0], self.data[-1][0]
        # 只有一个点或系统时钟回拨时，给横轴一个非零跨度，避免除以零。
        if t1 <= t0:
            t1 = t0 + 1.0
        pts = []
        for t, a, b in self.data:
            v = a if idx == 1 else b
            x = left + (right - left) * (t - t0) / (t1 - t0)
            y = bottom - (v - lo) / span * (bottom - top)
            # 越界时仅将绘图位置限制在边框内，右上方读数仍显示原始采样值。
            y = max(top, min(bottom, y))
            pts.append((int(x), int(y)))
        p.setPen(QPen(QColor(color), 2))
        for a, b in zip(pts, pts[1:]):
            p.drawLine(a[0], a[1], b[0], b[1])
        if pts:
            last_v = self.data[-1][1] if idx == 1 else self.data[-1][2]
            p.setPen(QColor(color))
            p.drawText(right - 78, top + 2, 76, 14, Qt.AlignmentFlag.AlignRight,
                       f"{last_v:.2f} {unit}")

    def paintEvent(self, event):
        """上下两段共用水平范围和时刻刻度，分别显示各自的量程和单位。"""
        import time as _time
        th = _get_theme() if _get_theme else None
        chart_bg = th.chart_bg if th else "#061a44"
        line_c = th.border if th else C_LINE
        accent_c = th.accent if th else C_CYAN
        green_c = th.green if th else C_GREEN
        muted_c = th.muted if th else C_MUTED

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()
        p.fillRect(r, _qcolor(chart_bg))
        p.setPen(QPen(_qcolor(line_c), 1))
        p.drawRect(r.adjusted(0, 0, -1, -1))

        f = QFont("Microsoft YaHei", 9)
        p.setFont(f)
        p.setPen(_qcolor(accent_c))
        p.drawText(4, 3, r.width() - 8, 17, Qt.AlignmentFlag.AlignLeft, "运行趋势  /  频率 · 功率（双段）")

        left, right = 46, r.width() - 10
        top, axis_h, gap = 24, 22, 12
        bottom = r.height() - axis_h
        seg_h = (bottom - top - gap) / 2.0
        f_top, f_bot = top, top + seg_h
        p_top, p_bot = f_bot + gap, f_bot + gap + seg_h

        flo, fhi = self.freq_range
        plo, phi = self.power_range
        self._draw_segment(p, f_top, f_bot, left, right, 1, flo, fhi, accent_c, "频率", "Hz")
        self._draw_segment(p, p_top, p_bot, left, right, 2, plo, phi, green_c, "功率", "kW")

        t_now = _time.time()
        if self.data:
            t1, t0 = self.data[-1][0], self.data[0][0]
            if t1 <= t0:
                t1 = t0 + 1.0
        else:
            t1, t0 = t_now, t_now - 24.0
        p.setPen(QPen(_qcolor(line_c), 1))
        p.drawLine(left, bottom, right, bottom)
        p.setFont(QFont("Microsoft YaHei", 8))
        p.setPen(_qcolor(muted_c))
        for i in range(5):
            x = left + (right - left) * i / 4.0
            t = t0 + (t1 - t0) * i / 4.0
            p.drawLine(int(x), bottom, int(x), bottom + 4)
            label = _time.strftime("%H:%M:%S", _time.localtime(t))
            if i == 0:
                p.drawText(left - 6, bottom + 4, 68, 15, Qt.AlignmentFlag.AlignLeft, label)
            elif i == 4:
                p.drawText(right - 62, bottom + 4, 62, 15, Qt.AlignmentFlag.AlignRight, label)
            else:
                p.drawText(int(x) - 34, bottom + 4, 68, 15, Qt.AlignmentFlag.AlignHCenter, label)
class WiringDiagram(QWidget):
    """系统主接线图（参考图配色：纯深蓝底无网格、红色线路、青蓝设备框、状态灯）。

    拓扑（储能框用标准电气图标表示：锂电=长短极板交替的电池组符号、超容=超级电容符号）：
      支路1/2：250kW/269.5kWh锂电池簇 → 隔离开关QS → DC/DC → 双PCS并联 → 接触器KM → 断路器QF → 母线
      支路3  ：100kW超容              → 隔离开关QS → 单PCS  → 接触器KM → 断路器QF → 母线
    每个储能框内显示本单元 SOC 及直流电压 Udc、直流电流 Idc、温度 T（三组各自独立）；
    每个开关符号正下方带独立位号铭牌（1QS/1QF/1KM ...），显示分/合闸状态与状态灯；
    DC/DC 框不显示运行状态灯，PCS 方块带运行/故障指示；1QF/2QF/3QF 右侧各带一块变流器数据小框，
    分别显示锂电1 / 锂电2 / 超容 AC/DC 模块的三相电流、直流电压（1 位小数）与温度，
    三组数据相互独立。右侧仅保留数据框 A：三相电压/电流、电网频率、
    有功与无功功率、运行状态（原「电池/变流器」数据框已删除）。
    三相不平衡量、支路分担值与超容 SOC 为无独立采集时的模拟值。
    """

    # 逻辑画布宽度贴合内容范围（储能框 x=8 → 电网框 x=1040），左右各留 8px 边距，
    # 由 paintEvent 居中平移后整体左右对称，避免右侧大片空白。
    LOGW, LOGH = 1048.0, 300.0
    ST_STOP, ST_STANDBY, ST_CHARGE, ST_DISCHARGE, ST_FAULT = 0, 1, 2, 3, 4

    # ---- 配色 ----
    BG = "#071a40"          # 背景：与总览页面相同深蓝（无网格）
    WIRE = "#ff4040"        # 亮红线路/母线
    DEV_BORDER = "#2ba8e0"  # 设备框青蓝边框
    DEV_ACTIVE = "#4fc3f7"  # 运行态设备框亮青
    DEV_FILL = "#11395c"    # 设备框深蓝填充
    TEXT = "#a9dcf5"        # 浅蓝文字
    LED_ON = "#21e06a"      # 合闸/运行绿灯
    LED_OFF = "#3c5668"     # 分闸灰灯

    SW_KINDS = ("qs", "km", "qf")   # 图中从左到右：隔离开关 / 接触器 / 断路器

    def __init__(self, parent=None):
        """初始化接线图的显示值，待主窗口推送状态后更新。"""
        super().__init__(parent)
        self.run = True
        self.state = self.ST_STANDBY
        self.power_kw = 0.0
        self.soc_pct = 50.0
        self.grid_v = 230.0
        self.freq_hz = 50.0
        self.sw_states = {}          # (row, kind) -> bool；缺省时跟随 self.run
        self.setMinimumHeight(260)
    # ---- 外部接口 ----
    def set_status(self, run, state, power_kw, soc_pct, grid_v=None, freq_hz=None, 
                   sw_states=None):
        """更新运行状态和量测值，未传入的可选参数沿用上次显示值。"""
        self.run = bool(run)
        self.state = int(state)
        self.power_kw = float(power_kw)
        self.soc_pct = float(soc_pct)
        if grid_v is not None:
            self.grid_v = float(grid_v)
        if freq_hz is not None:
            self.freq_hz = float(freq_hz)
        # 复制开关映射，避免调用方后续就地修改影响正在显示的这一帧。
        if sw_states is not None:
            self.sw_states = dict(sw_states)
        self.update()

    def set_switch_states(self, states):
        """设置各开关独立分/合闸状态。states: dict[(row, kind)] -> bool，
        row=0/1/2，kind='qs'|'qf'|'km'。未指定的开关跟随系统运行位 self.run。
        """
        self.sw_states = dict(states or {})
        self.update()

    def sw(self, row, kind):
        """读取第 row 条支路、kind 类开关的合闸状态。"""
        return bool(self.sw_states.get((row, kind), self.run))

    # ---- 绘制基元 ----
    @staticmethod
    def _line(p, x1, y1, x2, y2, color, w=2):
        """将逻辑坐标取整后按指定颜色和线宽连接两点。"""
        p.setPen(QPen(_qcolor(color), w))
        p.drawLine(int(x1), int(y1), int(x2), int(y2))

    @staticmethod
    def _box(p, x, y, w, h, border, fill="#11395c", bw=2):
        """分别设置画刷与画笔，在指定区域内绘制设备框。"""
        p.setBrush(_qcolor(fill))
        p.setPen(QPen(_qcolor(border), bw))
        p.drawRect(int(x), int(y), int(w), int(h))

    @staticmethod
    def _text(p, x, y, w, h, s, color, size: float = 10, bold=False, align=Qt.AlignmentFlag.AlignCenter):
        """在逻辑坐标指定的矩形内排版文字，默认水平、垂直居中。"""
        f = QFont("Microsoft YaHei")
        f.setPointSizeF(float(size))  # 支持小数字号，便于精细控制框内文字密度
        f.setBold(bold)
        p.setFont(f)
        p.setPen(_qcolor(color))
        p.drawText(int(x), int(y), int(w), int(h), align, s)

    @staticmethod
    def _dot(p, x, y, r, color):
        """以逻辑坐标为圆心绘制半径为 r 的实心连接点。"""
        p.setBrush(_qcolor(color))
        p.setPen(QPen(_qcolor(color), 1))
        p.drawEllipse(int(x - r), int(y - r), int(2 * r), int(2 * r))

    def _battery_icon(self, p, cx, cy, color):
        """锂电池簇图标：标准电池组符号，长极板(正)/短极板(负)交替排列。"""
        # 三节电池串联：6 根平行极板，长短交替，板间不画横向连线，避免呈"H"形
        plates = [(cx - 18, 12, "+"), (cx - 11, 7, ""),
                  (cx - 4, 12, ""), (cx + 3, 7, ""),
                  (cx + 10, 12, ""), (cx + 17, 7, "−")]
        for x, half, _ in plates:
            self._line(p, x, cy - half, x, cy + half, color, 2)
        # 两端引线
        self._line(p, cx - 27, cy, cx - 18, cy, color, 2)
        self._line(p, cx + 17, cy, cx + 27, cy, color, 2)
        # 极性标注放在极板顶端上方，留出空隙不压框边
        self._text(p, cx - 27, cy - 24, 12, 12, "+", color, 9, True)
        self._text(p, cx + 17, cy - 24, 12, 12, "−", color, 9, True)

    def _capacitor_icon(self, p, cx, cy, color):
        """超级电容图标：两极板（右极板弧形表示极化）+ 电解液虚线 + 正负极性。"""
        left, right = cx - 26, cx + 26
        px1, px2 = cx - 10, cx + 5
        self._line(p, left, cy, px1, cy, color, 2)
        self._line(p, px2 + 5, cy, right, cy, color, 2)
        self._line(p, px1, cy - 12, px1, cy + 12, color, 2)            # 正极板（直）
        self._line(p, px2, cy - 12, px2 + 5, cy, color, 2)             # 负极板（弧）
        self._line(p, px2 + 5, cy, px2, cy + 12, color, 2)
        p.setPen(QPen(QColor(color), 1, Qt.PenStyle.DashLine))         # 电解液
        p.drawLine(int(cx - 3), int(cy - 8), int(cx - 3), int(cy + 8))
        self._text(p, left - 2, cy - 22, 14, 11, "+", color, 9, True)
        self._text(p, right - 12, cy - 22, 14, 11, "−", color, 9, True)

    def _led(self, p, x, y, on, r=3, fault=False):
        """状态指示灯：故障红、合闸/运行绿、分闸灰。"""
        color = self.WIRE if fault else (self.LED_ON if on else self.LED_OFF)
        p.setPen(QPen(_qcolor(self.BG), 1))
        p.setBrush(_qcolor(color))
        p.drawEllipse(int(x - r), int(y - r), int(2 * r), int(2 * r))

    def _sw_plate(self, p, x, y, tag, closed, fault=False, width=70):
        """开关位状态铭牌：位号 + 合/分 + 状态灯，紧贴对应开关符号下方。
        width 可调，QS 铭牌需避开左侧电池簇方框与右侧 DC/DC 方块。"""
        w, h = width, 18
        color = self.WIRE if (not closed or fault) else self.LED_ON
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(self.DEV_BORDER), 1))
        p.drawRect(int(x), int(y), w, h)
        self._led(p, x + 10, y + 9, closed and not fault, 3, fault)
        self._text(p, x + 17, y, w - 19, h,
                   tag + (" 合" if closed else " 分"),
                   color, 9, True, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    def _item(self, p, x, y, w, label, value, color,
              h=20, label_size=9, value_size=10, label_w=62):
        """数据框中一项：左标签、右数值同排显示。尺寸/字号可调以避免密集项重叠。"""
        self._text(p, x, y, label_w, h, label, self.TEXT, label_size, False,
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self._text(p, x + label_w, y, w - label_w, h, value, color, value_size, True,
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def _switch(self, p, x, y, closed, color):
        """隔离开关 / 接触器：两个端点 + 刀闸斜线（闭合时水平）。占宽约 40。"""
        r = 3
        self._line(p, x, y, x + 8, y, color)
        self._dot(p, x + 8, y, r, color)
        self._dot(p, x + 30, y, r, color)
        if closed:
            self._line(p, x + 8, y, x + 30, y, color, 2)
        else:
            self._line(p, x + 8, y, x + 28, y - 11, color, 2)
        self._line(p, x + 30, y, x + 40, y, color)

    def _breaker(self, p, x, y, closed, color):
        """断路器：刀闸 + 熔断器小矩形，外框虚线（占宽约 88）。"""
        p.setBrush(Qt.BrushStyle.NoBrush)  # 清除遗留画刷，避免虚线框被填黑
        p.setPen(QPen(QColor(color), 1, Qt.PenStyle.DashLine))
        p.drawRect(int(x), int(y - 20), 88, 40)
        self._line(p, x, y, x + 10, y, color)
        self._dot(p, x + 10, y, 3, color)
        self._dot(p, x + 30, y, 3, color)
        if closed:
            self._line(p, x + 10, y, x + 30, y, color, 2)
        else:
            self._line(p, x + 10, y, x + 28, y - 11, color, 2)
        self._line(p, x + 10, y, x + 42, y, color)
        self._box(p, x + 42, y - 6, 18, 12, color, self.DEV_FILL, 1)  # 熔断器 FU
        self._dot(p, x + 74, y, 3, color)
        self._line(p, x + 60, y, x + 74, y, color)
        self._line(p, x + 74, y, x + 88, y, color)

    def _converter(self, p, x, y, w, h, left_dc, right_ac, color, active, fault=False,
                   show_led=True):
        """变换器方块：青蓝边框 + 对角线 + 交直流符号；show_led=False 时不画运行/故障灯。"""
        border = self.WIRE if fault else (self.DEV_ACTIVE if active else self.DEV_BORDER)
        self._box(p, x, y, w, h, border, self.DEV_FILL, 2)
        self._line(p, x, y + h, x + w, y, border, 2)
        self._text(p, x + 2, y + 1, 18, 15, "=" if left_dc else "~", self.TEXT, 9, True)
        self._text(p, x + w - 20, y + h - 16, 18, 15, "~" if right_ac else "=", self.TEXT, 10, True)
        if show_led:
            self._led(p, x + w + 7, y + 6, active, 3, fault)

    def paintEvent(self, event):
        """按当前主题和显示状态绘制三条支路、公共母线与示意数据。"""
        if _get_theme is not None:
            th = _get_theme()
            self.BG = th.wiring_bg
            self.WIRE = th.wiring_wire
            self.DEV_BORDER = th.wiring_dev_border
            self.DEV_ACTIVE = th.wiring_dev_active
            self.DEV_FILL = th.wiring_dev_fill
            self.TEXT = th.wiring_text
            self.LED_ON = th.wiring_led_on
            self.LED_OFF = th.wiring_led_off
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self.rect()
        p.fillRect(r, _qcolor(self.BG))

        # 取宽高缩放比中的较小值并居中，所有支路和文字共用同一套逻辑坐标。
        s = min(r.width() / self.LOGW, r.height() / self.LOGH)
        p.translate((r.width() - self.LOGW * s) / 2, (r.height() - self.LOGH * s) / 2)
        p.scale(s, s)

        wire = self.WIRE
        faulted = self.state == self.ST_FAULT
        bus_x = 880
        # 三行下移并压缩框高，使顶部留出独立标题带，避免标题压住第一行设备
        rows = [64.0, 152.0, 240.0]
        act = self.run and self.state in (self.ST_CHARGE, self.ST_DISCHARGE)
        conv_col = wire if faulted else (self.LED_ON if act else self.TEXT)

        # 接线图根据系统总量推算示意数据，不可用作各支路的现场测量值。
        # 三相电压/电流按小幅不平衡模拟；无功功率当前按 0 kVar 显示。
        volt_a = self.grid_v
        volt_b = self.grid_v * 0.997
        volt_c = self.grid_v * 1.003
        # 以相电压估算电流幅值，kW 先换成 W。电压无效时按 0 显示。
        ac_cur = abs(self.power_kw) * 1000.0 / (3.0 * self.grid_v) if self.grid_v > 0 else 0.0
        ac_a, ac_b, ac_c = ac_cur, ac_cur * 0.985, ac_cur * 1.015
        q_kvar = 0.0
        dc_v = 650.0 + 1.2 * self.soc_pct
        temp_c = 24.0 + 0.05 * abs(self.power_kw)
        # 超容 SOC 由当前功率线性估算并限制在 0～100%，此处没有接入 CMS 实测 SOC。
        sc_soc = max(0.0, min(100.0, 70.0 + 0.4 * self.power_kw))
        # 三组数据分别对应锂电1 / 锂电2 / 超容 AC/DC 模块，彼此独立不共用。
        # 锂电两组按轻微不均分担，超容单独按 20% 分担；直压与温度也各自独立。
        branch_share = (0.42, 0.38, 0.20)
        branch_dc = (dc_v + 2.5, dc_v - 2.5, 700.0 + sc_soc)
        branch_temp = (temp_c + 1.2, temp_c + 0.4, max(20.0, temp_c - 1.5))
        # 各支路直流电流 = 支路功率 / 支路直流电压（带充放电符号）
        branch_dc_cur = tuple(
            (self.power_kw * 1000.0 * branch_share[i]) / branch_dc[i]
            if branch_dc[i] > 0 else 0.0 for i in range(3)
        )
        # 各储能单元 SOC：锂电两组以系统 SOC 为基准轻微错位，超容单独模拟值
        branch_soc = (max(0.0, min(100.0, self.soc_pct + 0.2)),
                      max(0.0, min(100.0, self.soc_pct - 0.2)),
                      sc_soc)

        # ---- 三条支路 ----
        for row, y in enumerate(rows):
            tag = str(row + 1)
            qs = self.sw(row, "qs")
            qf = self.sw(row, "qf")
            km = self.sw(row, "km")

            # 电池簇 / 超容框：电气图标 + SOC + 本支路直流电压/电流/温度（框高 76）
            self._box(p, 8, y - 38, 190, 76, self.DEV_BORDER, self.DEV_FILL, 2)
            if row == 2:
                self._capacitor_icon(p, 38, y, self.DEV_ACTIVE)
            else:
                self._battery_icon(p, 38, y, self.DEV_ACTIVE)
            self._text(p, 74, y - 35, 120, 14, "SOC", self.TEXT, 9, False,
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            self._text(p, 74, y - 24, 120, 19, f"{branch_soc[row]:.2f} %",
                       self.LED_ON, 13, True, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            for i, (k, v) in enumerate([
                ("Udc", f"{branch_dc[row]:.1f} V"),
                ("Idc", f"{branch_dc_cur[row]:+.1f} A"),
                ("T", f"{branch_temp[row]:.1f} ℃"),
            ]):
                ty = y - 6 + i * 14
                self._text(p, 74, ty, 26, 14, k, self.TEXT, 8.5, False,
                           Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self._text(p, 100, ty, 94, 14, v, self.LED_ON, 8.5, True,
                           Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

            # 直流侧隔离开关 QS（与储能框、DC/DC 之间留出完整铭牌空间）
            self._line(p, 198, y, 205, y, wire)
            self._switch(p, 205, y, qs, wire)
            self._sw_plate(p, 210, y + 22, tag + "QS", qs, faulted)

            if row < 2:
                # DC/DC（不显示运行/故障状态灯）
                self._line(p, 245, y, 300, y, wire)
                self._converter(p, 300, y - 30, 70, 60, True, False, wire, act, faulted,
                                show_led=False)
                self._line(p, 370, y, 385, y, wire)
                # 双 PCS 并联
                self._dot(p, 385, y, 3, wire)
                self._line(p, 385, y - 22, 385, y + 22, wire)
                self._line(p, 385, y - 22, 400, y - 22, wire)
                self._line(p, 385, y + 22, 400, y + 22, wire)
                self._converter(p, 400, y - 36, 90, 28, True, True, wire, act, faulted)
                self._converter(p, 400, y + 8, 90, 28, True, True, wire, act, faulted)
                self._line(p, 490, y - 22, 510, y - 22, wire)
                self._line(p, 490, y + 22, 510, y + 22, wire)
                self._dot(p, 510, y, 3, wire)
                self._line(p, 510, y - 22, 510, y + 22, wire)
            else:
                # 单 PCS（与锂电池支路 PCS 左边缘对齐于 x=400）
                self._line(p, 245, y, 400, y, wire)
                self._converter(p, 400, y - 30, 90, 60, True, True, wire, act, faulted)
                self._line(p, 490, y, 510, y, wire)

            # 交流接触器 KM（左侧，对应位置铭牌）
            self._line(p, 510, y, 549, y, wire)
            self._switch(p, 549, y, km, wire)
            self._sw_plate(p, 534, y + 22, tag + "KM", km, faulted)
            # 交流断路器 QF（右侧，对应位置铭牌）
            self._line(p, 589, y, 625, y, wire)
            self._breaker(p, 625, y, qf, wire)
            self._sw_plate(p, 634, y + 22, tag + "QF", qf, faulted)
            self._line(p, 713, y, bus_x, y, wire)

            # QF 右侧变流器数据小框：各支路三相电流 / 直流电压 / 温度
            share = branch_share[row]
            b_ia, b_ib, b_ic = ac_a * share, ac_b * share, ac_c * share
            b_dc, b_t = branch_dc[row], branch_temp[row]
            self._box(p, 718, y + 1, 150, 54, self.DEV_BORDER, self.DEV_FILL, 1)
            data_col = self.LED_ON if act and not faulted else self.TEXT
            # IA/IB/IC 分三行，标签与数值各占固定列，保证三相电流纵向对齐
            for i, (lab, val) in enumerate([("IA", b_ia), ("IB", b_ib), ("IC", b_ic)]):
                ty = y + 3 + i * 12
                self._text(p, 722, ty, 28, 12, lab, self.TEXT, 8.5, False, Qt.AlignmentFlag.AlignLeft)
                self._text(p, 750, ty, 44, 12, f"{val:.1f} A", data_col, 8.5, True, Qt.AlignmentFlag.AlignRight)
            ty = y + 39
            self._text(p, 722, ty, 28, 12, "Udc", self.TEXT, 8.5, False, Qt.AlignmentFlag.AlignLeft)
            self._text(p, 750, ty, 44, 12, f"{b_dc:.1f} V", data_col, 8.5, True, Qt.AlignmentFlag.AlignRight)
            self._text(p, 800, ty, 13, 12, "T", self.TEXT, 8.5, False, Qt.AlignmentFlag.AlignLeft)
            self._text(p, 813, ty, 53, 12, f"{b_t:.1f} ℃", data_col, 8.5, True, Qt.AlignmentFlag.AlignRight)

        # ---- 右侧母线 ----
        self._line(p, bus_x, 12, bus_x, 292, wire, 3)
        for y in rows:
            self._dot(p, bus_x, y, 4, wire)
        # 母线引出到监测框的横线与中间支路对齐（rows[1]=148），避免汇合点处错位台阶
        self._line(p, bus_x, rows[1], 892, rows[1], wire)

        # ---- 数据框 A：电网侧（三相电压/电流 + 无功功率，紧凑排版避免重叠）----
        self._box(p, 895, 16, 145, 268, self.DEV_BORDER, self.DEV_FILL, 1)
        self._text(p, 899, 18, 137, 16, "电网侧", self.TEXT, 9, True, Qt.AlignmentFlag.AlignLeft)
        self._line(p, 899, 36, 1036, 36, self.DEV_BORDER, 1)
        state_txt = {self.ST_STOP: "停机", self.ST_STANDBY: "待机",
                     self.ST_CHARGE: "充电", self.ST_DISCHARGE: "放电",
                     self.ST_FAULT: "故障"}.get(self.state, "待机")
        for i, (k, v, col) in enumerate([
            ("A相电压", f"{volt_a:.2f} V", self.DEV_ACTIVE),
            ("B相电压", f"{volt_b:.2f} V", self.DEV_ACTIVE),
            ("C相电压", f"{volt_c:.2f} V", self.DEV_ACTIVE),
            ("电网频率", f"{self.freq_hz:.3f} Hz", self.DEV_ACTIVE),
            ("A相电流", f"{ac_a:.1f} A", self.DEV_ACTIVE),
            ("B相电流", f"{ac_b:.1f} A", self.DEV_ACTIVE),
            ("C相电流", f"{ac_c:.1f} A", self.DEV_ACTIVE),
            ("有功功率", f"{self.power_kw:+.2f} kW", self.DEV_ACTIVE),
            ("无功功率", f"{q_kvar:.2f} kVar", self.DEV_ACTIVE),
            ("运行状态", state_txt, conv_col),
        ]):
            self._item(p, 899, 38 + i * 21, 137, k, v, col,
                       h=20, label_size=8, value_size=9, label_w=58)
        self._line(p, 899, 250, 1036, 250, self.DEV_BORDER, 1)
        self._text(p, 899, 252, 137, 16, "0.4kV/600kW", self.LED_ON, 9, True, Qt.AlignmentFlag.AlignLeft)

        # ---- 标题（顶部居中，独立标题带，不与下方设备重叠）----
        self._text(p, 374, 2, 300, 20, "储能系统电气接线原理图", self.TEXT, 12, True, Qt.AlignmentFlag.AlignCenter)
