# -*- coding: utf-8 -*-
"""CMS 串口配置面板。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .cms_config import CmsConfig, available_serial_ports
from .theme import current_theme, install_glass_backdrop


def _t():
    return current_theme()


class SettingsPage(QWidget):
    """CMS 通信与运行参数配置面板，嵌入串口配置弹窗。"""

    apply_requested = Signal(object)
    test_requested = Signal(object)

    def __init__(
        self,
        get_config: Callable[[], CmsConfig],
        parent=None,
    ):
        super().__init__(parent)
        self._get_config = get_config
        self._status_level = "info"

        self.setObjectName("pageSettings")
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self.lbl_title = QLabel("CMS 串口配置", self)
        self.lbl_title.setAlignment(
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        )
        root.addWidget(self.lbl_title)

        self.cms_box = QGroupBox("通信参数", self)
        cms_form = QFormLayout(self.cms_box)
        cms_form.setContentsMargins(14, 18, 14, 14)
        cms_form.setHorizontalSpacing(12)
        cms_form.setVerticalSpacing(10)

        port_row = QWidget(self.cms_box)
        port_layout = QHBoxLayout(port_row)
        port_layout.setContentsMargins(0, 0, 0, 0)
        port_layout.setSpacing(6)
        self.port_combo = QComboBox(port_row)
        self.port_combo.setEditable(True)
        self.port_combo.setMinimumWidth(220)
        self.port_combo.setToolTip("选择检测到的串口，或直接输入 COM3 / /dev/ttyUSB0")
        self.refresh_ports_btn = QPushButton("刷新串口", port_row)
        self.refresh_ports_btn.clicked.connect(self._refresh_ports)
        port_layout.addWidget(self.port_combo, 1)
        port_layout.addWidget(self.refresh_ports_btn)
        cms_form.addRow("串口:", port_row)

        self.baud_combo = QComboBox(self.cms_box)
        self.baud_combo.setEditable(True)
        self.baud_combo.addItems(["9600", "19200", "38400", "57600", "115200", "230400"])
        baud_edit = self.baud_combo.lineEdit()
        if baud_edit is not None:
            baud_edit.setValidator(QIntValidator(300, 4_000_000, self.baud_combo))
        cms_form.addRow("波特率:", self.baud_combo)

        self.timeout_spin = QDoubleSpinBox(self.cms_box)
        self.timeout_spin.setRange(0.1, 10.0)
        self.timeout_spin.setDecimals(1)
        self.timeout_spin.setSingleStep(0.1)
        self.timeout_spin.setSuffix(" s")
        cms_form.addRow("串口超时:", self.timeout_spin)

        self.interval_spin = QSpinBox(self.cms_box)
        self.interval_spin.setRange(100, 60000)
        self.interval_spin.setSingleStep(100)
        self.interval_spin.setSuffix(" ms")
        cms_form.addRow("轮询周期:", self.interval_spin)

        self.simulate_check = QCheckBox("使用模拟数据源（无需真实 CMS）", self.cms_box)
        self.simulate_check.toggled.connect(self._update_port_state)
        cms_form.addRow("数据源:", self.simulate_check)

        self.collecting_check = QCheckBox("保存配置后立即启动 CMS 采集", self.cms_box)
        cms_form.addRow("采集状态:", self.collecting_check)

        ports_panel = QWidget(self.cms_box)
        ports_layout = QVBoxLayout(ports_panel)
        ports_layout.setContentsMargins(0, 0, 0, 0)
        ports_layout.setSpacing(6)
        self.port_hint = QLabel("", ports_panel)
        self.port_hint.setWordWrap(True)
        ports_layout.addWidget(self.port_hint)
        self.ports_table = QTableWidget(0, 2, ports_panel)
        self.ports_table.setHorizontalHeaderLabels(["串口", "设备说明"])
        self.ports_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ports_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.ports_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.ports_table.setAlternatingRowColors(True)
        self.ports_table.setWordWrap(False)
        self.ports_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.ports_table.setMinimumHeight(140)
        self.ports_table.setMaximumHeight(190)
        self.ports_table.verticalHeader().setVisible(False)
        self.ports_table.verticalHeader().setDefaultSectionSize(28)
        self.ports_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.ports_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.ports_table.setToolTip("取消模拟数据源后，点击串口行选择设备；悬停可查看完整设备说明。")
        self.ports_table.currentCellChanged.connect(self._on_port_selected)
        self.port_combo.currentTextChanged.connect(self._sync_port_selection)
        ports_layout.addWidget(self.ports_table)
        cms_form.addRow("可用串口:", ports_panel)

        actions = QHBoxLayout()
        self.test_btn = QPushButton("测试连接", self.cms_box)
        self.test_btn.clicked.connect(self._on_test)
        self.save_btn = QPushButton("保存并应用", self.cms_box)
        self.save_btn.setObjectName("settingsSaveBtn")
        self.defaults_btn = QPushButton("恢复默认", self.cms_box)
        self.save_btn.clicked.connect(self._on_save)
        self.defaults_btn.clicked.connect(self._on_defaults)
        actions.addStretch(1)
        actions.addWidget(self.defaults_btn)
        actions.addWidget(self.test_btn)
        actions.addWidget(self.save_btn)
        cms_form.addRow("", actions)

        root.addWidget(self.cms_box, 1)

        self.status_label = QLabel("", self)
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.apply_theme()
        self.refresh()
        self.show_status("配置保存在 SQLite，保存后立即应用到后台采集线程。")

    def _pin_config(self, config: CmsConfig) -> None:
        self.port_combo.setCurrentText(config.port)
        self.baud_combo.setCurrentText(str(config.baudrate))
        self.timeout_spin.setValue(config.timeout_s)
        self.interval_spin.setValue(config.interval_ms)
        self.simulate_check.setChecked(config.simulate)
        self.collecting_check.setChecked(config.collecting)
        self._update_port_state(config.simulate)

    def _update_port_state(self, simulate: bool) -> None:
        editable = self.save_btn.isEnabled() and not simulate
        self.port_combo.setEnabled(editable)
        self.ports_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
            if editable else QAbstractItemView.SelectionMode.NoSelection
        )
        self._sync_port_selection(self.port_combo.currentText())

    def _on_port_selected(self, row: int, _column: int, _previous_row: int, _previous_column: int) -> None:
        if not self.port_combo.isEnabled():
            return
        item = self.ports_table.item(row, 0)
        if item is not None:
            self.port_combo.setCurrentText(item.text())

    def _sync_port_selection(self, port: str) -> None:
        self.ports_table.blockSignals(True)
        self.ports_table.clearSelection()
        self.ports_table.setCurrentCell(-1, -1)
        for row in range(self.ports_table.rowCount()):
            item = self.ports_table.item(row, 0)
            if item is not None and item.text() == port:
                self.ports_table.setCurrentCell(row, 0)
                break
        self.ports_table.blockSignals(False)

    def _build_config(self) -> CmsConfig:
        try:
            baudrate = int(self.baud_combo.currentText().strip())
        except ValueError:
            baudrate = 0
        return CmsConfig(
            port=self.port_combo.currentText().strip(),
            baudrate=baudrate,
            timeout_s=float(self.timeout_spin.value()),
            interval_ms=int(self.interval_spin.value()),
            simulate=self.simulate_check.isChecked(),
            collecting=self.collecting_check.isChecked(),
        )

    def _on_save(self) -> None:
        config = self._build_config()
        error = config.validation_error()
        if error:
            self.show_status(error, "error")
            return
        self.apply_requested.emit(config)

    def _on_test(self) -> None:
        config = self._build_config()
        error = config.validation_error()
        if error:
            self.show_status(error, "error")
            return
        self.show_status(
            f"正在测试 {config.port} / {config.baudrate} bps ...",
            "warn",
        )
        self.test_requested.emit(config)

    def _on_defaults(self) -> None:
        self._pin_config(CmsConfig())
        self.show_status("已恢复默认值；点击「保存并应用」后生效。", "warn")

    def _refresh_ports(self, _checked: bool = False) -> None:
        current = self.port_combo.currentText().strip() or self._get_config().port
        ports = available_serial_ports()
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        devices = [device for device, _ in ports]
        if current and current not in devices:
            devices.insert(0, current)
        for device in devices:
            description = next((desc for name, desc in ports if name == device), "")
            self.port_combo.addItem(device)
            index = self.port_combo.count() - 1
            self.port_combo.setItemData(
                index,
                description or "未检测到设备描述",
                Qt.ItemDataRole.ToolTipRole,
            )
        self.port_combo.setCurrentText(current)
        self.port_combo.blockSignals(False)
        self.ports_table.blockSignals(True)
        self.ports_table.setRowCount(len(ports))
        for row, (device, description) in enumerate(ports):
            for column, text in enumerate((device, description or "设备说明不可用")):
                item = QTableWidgetItem(text)
                item.setToolTip(text)
                self.ports_table.setItem(row, column, item)
        self.ports_table.blockSignals(False)
        self._sync_port_selection(current)
        if ports:
            self.port_hint.setText(f"检测到 {len(ports)} 个串口")
        else:
            self.port_hint.setText("未检测到串口设备；仍可手动输入 COM3 或 /dev/ttyUSB0。")

    def refresh(self) -> None:
        self._pin_config(self._get_config())
        self._refresh_ports()

    def set_can_control(self, enabled: bool) -> None:
        for widget in (
            self.port_combo,
            self.refresh_ports_btn,
            self.baud_combo,
            self.timeout_spin,
            self.interval_spin,
            self.simulate_check,
            self.collecting_check,
            self.save_btn,
            self.test_btn,
            self.defaults_btn,
        ):
            widget.setEnabled(enabled)
        if enabled:
            self._pin_config(self._get_config())
        else:
            self._update_port_state(self.simulate_check.isChecked())

    def show_status(self, text: str, level: str = "info") -> None:
        self._status_level = level
        th = _t()
        color = {
            "ok": th.green,
            "warn": th.yellow,
            "error": th.red,
        }.get(level, th.muted)
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color:{color};font-size:12px;")

    def apply_theme(self) -> None:
        self.lbl_title.setStyleSheet(
            f"color:{_t().accent};font-size:16px;font-weight:bold;"
        )
        self.show_status(self.status_label.text(), self._status_level)


class CmsSettingsDialog(QDialog):
    """复用同一配置窗口；关闭隐藏，重新打开时加载已保存配置。"""

    def __init__(
        self,
        get_config: Callable[[], CmsConfig],
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("cmsSettingsDialog")
        self.setWindowTitle("CMS 串口配置")
        self.setModal(False)
        self.resize(720, 620)
        self._glass_backdrop = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        self.page = SettingsPage(get_config, parent=self)
        root.addWidget(self.page)

        self.close_buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Close, parent=self
        )
        close_button = self.close_buttons.button(QDialogButtonBox.StandardButton.Close)
        if close_button is not None:
            close_button.setText("关闭")
            close_button.setAutoDefault(False)
        self.close_buttons.rejected.connect(self.reject)
        root.addWidget(self.close_buttons)
        # 输入参数时回车不隐式触发保存、测试或恢复默认。
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)

    def open_dialog(self) -> None:
        if not self.isVisible():
            self.page.refresh()
            self.page.show_status("修改配置后点击「保存并应用」；关闭窗口不会保存修改。")
            parent = self.parentWidget()
            if parent is not None:
                self.move(parent.frameGeometry().center() - self.rect().center())
            self.show()
        self.raise_()
        self.activateWindow()

    def apply_theme(self) -> None:
        self.page.apply_theme()
        self.update()
