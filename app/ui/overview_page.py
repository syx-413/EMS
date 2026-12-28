"""汇总状态栏与总览页。告警、通信和数据库错误只用于显示。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QGroupBox, QLabel, QVBoxLayout, QWidget

from ..alarms.device_alarms import DeviceAlarms
from ..communications.device_state import endpoint
from ..storage.db import LEVEL_ALARM
from .theme import current_theme


def refresh_status(status, write_error, channels, alarms: DeviceAlarms) -> bool:
    issues = []
    has_alarm = False
    # 持久化失败时直接在状态栏提示，避免将同一错误不断写回故障队列。
    if write_error:
        issues.insert(0, "部分日志写入失败，请查看日志管理")
        has_alarm = True
    for source, config, error in channels:
        if not config.collecting:
            continue
        # 同一端口换了默认站，状态栏只统计当前站的故障。键的拼法与收帧时共用 endpoint。
        active = alarms.active.get((source, endpoint(config)), {})
        if error:
            issues.append(f"{source} 通信中断")
            has_alarm = True
        elif active:
            issues.append(f"{source} 告警 {len(active)} 条")
            has_alarm |= LEVEL_ALARM in active.values()
    text = "只读监测  ·  " + ("  ".join(issues) or "暂无活动告警")
    status.setToolTip(text)
    status.setText(status.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, status.width()))
    color = current_theme().red if has_alarm else (current_theme().yellow if issues else current_theme().green)
    style = f"color:{color};font-size:12px"
    if status.styleSheet() != style:
        status.setStyleSheet(style)
    return has_alarm

class AcquisitionOverview(QWidget):
    """只显示默认站的有效采集帧。"""

    def __init__(self, diagram, chart):
        super().__init__()
        self.diagram = diagram
        self.chart = chart
        self.setFixedWidth(250)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.rows = {}
        for device, fields in (
            ("PCS", ("采集状态", "输入频率", "总有功功率", "采集统计")),
            ("CMS", ("采集状态", "系统运行状态", "系统电量", "系统电压", "系统电流")),
        ):
            box = QGroupBox(device)
            form = QFormLayout(box)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapAllRows)
            form.setVerticalSpacing(6)
            self.rows[device] = []
            for field in fields:
                label = QLabel("—")
                label.setTextFormat(Qt.TextFormat.PlainText)
                label.setWordWrap(True)
                if field in ("总有功功率", "系统电量"):
                    font = label.font()
                    font.setPixelSize(22)
                    font.setBold(True)
                    label.setFont(font)
                form.addRow(field, label)
                self.rows[device].append(label)
            layout.addWidget(box, 1)

    def display(self, device, config, state):
        data = state.data if config.collecting and not state.error else None
        if data and (not data.comm_ok or len(data.raw) < (67 if device == "PCS" else 20)):
            data = None
        status = "已停采" if not config.collecting else state.error or ("在线" if data else "等待数据")
        labels = self.rows[device]
        labels[0].setText(f"{config.port}  ·  站 {config.slave_id}  ·  {status}")
        if device == "PCS":
            self.diagram.set_measurements(data)
            if not data and self.chart.data:
                self.chart.clear_samples()
        if not data:
            values = ("—", "—", state.stats) if device == "PCS" else ("—",) * 4
        elif device == "PCS":
            values = (f"{data.engineering_value(10):.1f} Hz", f"{data.engineering_value(7):.1f} kW", state.stats)
        else:
            values = (data.run_state, f"{data.value(2)} %", f"{data.value(3)} V", f"{data.value(4)} A")
        for label, value in zip(labels[1:], values):
            label.setText(value)
