"""策略草稿与离线功率预览。只在主窗口接受草稿后更新 EMS。"""
from __future__ import annotations

import math
import time
from copy import copy

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QGridLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QSpinBox, QTabWidget,
    QVBoxLayout, QWidget,
)

from ..core.ems_core import EmsCore, STRATEGY_FREQ, STRATEGY_PLAN, MODE_MANUAL
from .frequency_chart import MAX_HZ, MIN_HZ, FrequencyChart, steady_request
from .plan_chart import PlanChart

# 仅用于仿真参数编辑和持久化校验。
EXTRA_LIMITS = {"confirm_cycles": (1, 100), "ramp_kw_per_sec": (0.1, 1000.0)}


def _page():
    page = QWidget()
    layout = QVBoxLayout(page)
    layout.setContentsMargins(18, 18, 18, 18)
    layout.setSpacing(14)
    return page, layout


def _form(layout, title):
    box = QGroupBox(title)
    form = QFormLayout(box)
    form.setContentsMargins(18, 20, 18, 16)
    form.setSpacing(12)
    layout.addWidget(box)
    return form


def _hours(first=0):
    combo = QComboBox()
    for hour in range(first, first + 24):
        combo.addItem(f"{hour:02d}:00", hour)
    return combo


class StrategyDialog(QDialog):
    def __init__(self, parent, core: EmsCore, controls: dict, wheel_filter):
        super().__init__(parent)
        self.setWindowTitle("策略配置 · EMS 仿真")
        self.resize(920, 535)
        self.core = core
        self.plan = core.plan_kw.copy()
        self.fields = {}
        for key, source in controls.items():
            field = QDoubleSpinBox()
            field.setDecimals(source.decimals())
            field.setRange(source.minimum(), source.maximum())
            field.setSingleStep(source.singleStep())
            self.fields[key] = field
        for key, bounds in EXTRA_LIMITS.items():
            field = QSpinBox() if key == "confirm_cycles" else QDoubleSpinBox()
            field.setRange(*bounds)
            self.fields[key] = field
        for key, field in self.fields.items():
            field.setValue(getattr(core, key))
            field.installEventFilter(wheel_filter)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(14)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        self.tabs.addTab(self._plan_page(), "计划充放电")
        self.tabs.addTab(self._frequency_page(), "频率响应")
        self.tabs.addTab(self._limits_page(), "运行限制")
        self.tabs.addTab(self._preview_page(), "PCS 下发预览")
        self.tabs.setCurrentIndex(1 if core.strategy == STRATEGY_FREQ else 0)
        bar = QHBoxLayout()
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        bar.addWidget(self.notice, 1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        bar.addWidget(cancel)
        self.apply_button = QPushButton("应用到仿真")
        self.apply_button.setObjectName("btnPrimary")
        self.apply_button.clicked.connect(self.accept)
        bar.addWidget(self.apply_button)
        root.addLayout(bar)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.tabs.currentChanged.connect(self._refresh)
        self.power.textChanged.connect(self._refresh)
        self.end.currentIndexChanged.connect(self._refresh)
        for field in self.fields.values():
            field.valueChanged.connect(self._refresh)
        self._refresh()

    def _plan_page(self):
        page, layout = _page()
        layout.addWidget(QLabel("按本机时间执行。点击柱形选择小时，负值充电，正值放电，零为待机。"))
        self.chart = PlanChart()
        self.chart.setMinimumHeight(125)
        layout.addWidget(self.chart)
        grid = QGridLayout()
        self.start, self.end = _hours(), _hours(1)
        self.power = QLineEdit()
        self.power.setPlaceholderText("输入功率")
        for i, (label, field) in enumerate((("开始时间", self.start), ("结束时间（不含）", self.end),
                                            ("计划功率 (kW)", self.power))):
            grid.addWidget(QLabel(label), 0, i)
            grid.addWidget(field, 1, i)
        fill = QPushButton("填入计划草稿")
        grid.addWidget(fill, 1, 3)
        fill.clicked.connect(self._fill)
        self.power.returnPressed.connect(self._fill)
        self.start.currentIndexChanged.connect(self._select)
        self.chart.selected.connect(self._select)
        self.chart.edit_requested.connect(lambda h: self.power.setFocus())
        layout.addLayout(grid)
        self.plan_info = QLabel()
        layout.addWidget(self.plan_info)
        layout.addStretch()
        self._select(time.localtime().tm_hour)
        return page

    def _select(self, hour):
        if self.start.currentIndex() != hour:
            self.start.setCurrentIndex(hour)
            return
        self.end.setCurrentIndex(hour)
        self.power.setText(str(self.plan[hour]))
        self.chart.set_plan(self.plan, hour)
        self.plan_info.setText("可调整结束时间批量设置连续时段。跨午夜请分两次填写。")

    def _fill(self):
        start, end = self.start.currentData(), self.end.currentData()
        if end <= start:
            self.plan_info.setText("结束时间必须晚于开始时间。")
            return
        try:
            value = float(self.power.text())
            if not math.isfinite(value):
                raise ValueError
        except ValueError:
            self.plan_info.setText("请输入有效的功率数值。")
            return
        self.plan[start:end] = [value] * (end - start)
        self.chart.set_plan(self.plan, start)
        self.plan_info.setText(f"已填入草稿  {start:02d}:00 – {end:02d}:00    {value:g} kW")
        self.hour.setCurrentIndex(start)
        self.source.setCurrentIndex(0)
        self._refresh()

    def _frequency_page(self):
        page, layout = _page()
        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        settings = QVBoxLayout()
        columns.addLayout(settings)
        form = _form(settings, "频率响应参数")
        form.addRow("额定频率", QLabel(f"{self.core.nominal_hz:g} Hz"))
        form.addRow("死区 (±Hz)", self.fields["deadband_hz"])
        form.addRow("下垂 (kW/Hz)", self.fields["droop_k"])
        form.addRow("确认周期数", self.fields["confirm_cycles"])
        self.curve_info = QLabel()
        settings.addWidget(self.curve_info)
        settings.addStretch()
        plot = QVBoxLayout()
        columns.addLayout(plot, 1)
        self.curve = FrequencyChart(self.core.nominal_hz)
        plot.addWidget(self.curve, 1)
        row = QHBoxLayout()
        plot.addLayout(row)
        self.probe = QDoubleSpinBox()
        self.probe.setDecimals(3)
        self.probe.setRange(MIN_HZ, MAX_HZ)
        self.probe.setSuffix(" Hz")
        self.probe.setSingleStep(0.01)
        self.probe.setValue(self.core.freq_hz)
        self.curve.selected.connect(self.probe.setValue)
        self.probe.valueChanged.connect(self._update_curve)
        row.addWidget(self.probe)
        self.probe_result = QLabel()
        row.addWidget(self.probe_result, 1)
        preview = QPushButton("带入 PCS 预览")
        preview.clicked.connect(self._preview_frequency)
        row.addWidget(preview)
        layout.addWidget(QLabel("点击或拖动曲线试算。曲线表示连续确认后的稳态功率，已计入功率上限，未计入 SOC、启停和爬坡。"))
        return page

    def _update_curve(self):
        nominal = self.core.nominal_hz
        dead = self.fields["deadband_hz"].value()
        maximum = self.fields["p_max_kw"].value()
        droop = self.fields["droop_k"].value()
        self.curve.set_curve(dead, droop, maximum, self.probe.value())
        power = self.curve.power_at(self.probe.value())
        direction = "充电" if power < 0 else "放电" if power > 0 else "死区内"
        self.probe_result.setText(f"  {direction}   {power:+.2f} kW")
        cycles = self.fields["confirm_cycles"].value()
        self.curve_info.setText(
            f"死区范围    {nominal-dead:.3f} – {nominal+dead:.3f} Hz\n"
            f"功率上限    ±{maximum:g} kW\n"
            f"连续确认    {cycles} 周期（{cycles * 100} ms）"
        )

    def _preview_frequency(self):
        self.source.setCurrentIndex(self.source.findData("frequency"))
        self.hz.setValue(self.probe.value())
        self.tabs.setCurrentIndex(3)

    def _limits_page(self):
        page, layout = _page()
        form = _form(layout, "手动、计划和频率响应共用")
        for name, key in (("SOC 上限 (%)", "soc_max_pct"), ("SOC 下限 (%)", "soc_min_pct"),
                          ("最大充放电功率 (kW)", "p_max_kw"), ("功率爬坡率 (kW/s)", "ramp_kw_per_sec")):
            form.addRow(name, self.fields[key])
        layout.addWidget(QLabel("到达上限时禁止充电，到达下限时禁止放电。超出功率上限的计划保留原值，运行时限幅。"))
        layout.addStretch()
        return page

    def _preview_page(self):
        page, layout = _page()
        form = _form(layout, "离线试算 · 不改变当前控制模式")
        self.source = QComboBox()
        self.source.addItem("计划充放电", "plan")
        self.source.addItem("频率响应（已满足连续确认）", "frequency")
        self.source.addItem("当前手动设定", "manual")
        self.source.setCurrentIndex(2 if self.core.mode == MODE_MANUAL else
                                    0 if self.core.strategy == STRATEGY_PLAN else 1)
        self.hour = _hours()
        self.hour.setCurrentIndex(self.start.currentIndex())
        self.hz = QDoubleSpinBox()
        self.hz.setDecimals(3)
        self.hz.setRange(MIN_HZ, MAX_HZ)
        self.hz.setSingleStep(0.01)
        self.hz.setValue(self.core.freq_hz)
        form.addRow("试算来源", self.source)
        form.addRow("计划时段", self.hour)
        form.addRow("滤波频率 (Hz)", self.hz)
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.result)
        refresh = QPushButton("重新读取仿真状态")
        refresh.clicked.connect(self._refresh)
        layout.addWidget(refresh, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(QLabel("PCS 有功给定地址、倍率和符号待确认。仅按 EMS 功率约定试算，不发送报文。"))
        layout.addStretch()
        self.source.currentIndexChanged.connect(self._refresh)
        self.hour.currentIndexChanged.connect(self._refresh)
        self.hz.valueChanged.connect(self._refresh)
        return page

    def values(self):
        return {key: field.value() for key, field in self.fields.items()}

    def _refresh(self):
        self._update_curve()
        values = self.values()
        valid = values["soc_min_pct"] < values["soc_max_pct"]
        start, end = self.start.currentData(), self.end.currentData()
        try:
            value = float(self.power.text())
            pending = end <= start or any(x != value for x in self.plan[start:end])
        except ValueError:
            pending = True
        self.apply_button.setEnabled(valid and not pending)
        self.notice.setText("仅应用到本次仿真。重启沿用请在主页面保存参数与计划。" if valid
                            else "SOC 下限必须低于上限，请修改运行限制。")
        if pending:
            self.notice.setText("计划时段尚未填入，请在计划充放电页点击「填入计划草稿」。")
        if self.tabs.currentIndex() != 3:
            return
        source = self.source.currentData()
        self.hour.setEnabled(source == "plan")
        self.hz.setEnabled(source == "frequency")
        if not valid or pending:
            self.result.setText("请先完成计划草稿并检查运行限制。")
            return
        # _apply_power 只更新数值字段。试算不推进主循环，不写事件或设备。
        model = copy(self.core)
        for key, value in values.items():
            setattr(model, key, value)
        model.alarm = 0
        if source == "plan":
            request = self.plan[self.hour.currentData()]
        elif source == "manual":
            request = model.manual_set_kw
        else:
            request = steady_request(self.hz.value(), model.nominal_hz, model.deadband_hz, model.droop_k)
        if not model.run:
            reason = "仿真已停机"
        elif model.comm_fault:
            reason = "模拟通信故障"
        elif request < 0 and model.soc_pct >= model.soc_max_pct:
            reason = "SOC 达到上限，禁止充电"
        elif request > 0 and model.soc_pct <= model.soc_min_pct:
            reason = "SOC 达到下限，禁止放电"
        elif abs(request) > model.p_max_kw:
            reason = "已按最大功率限幅"
        elif source == "frequency" and not request:
            reason = "位于频率死区"
        else:
            reason = "未触发目标功率限制"
        model._apply_power(request, 0.1)
        self.result.setText(
            f"仿真快照    SOC {self.core.soc_pct:.2f}%    当前功率 {self.core.power_kw:+.2f} kW\n"
            f"请求 {request:+.2f} kW    →    PCS 目标 {model.target_kw:+.2f} kW    →    "
            f"下一周期仿真功率 {model.power_kw:+.2f} kW\n{reason}"
        )
