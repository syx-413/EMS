# -*- coding: utf-8 -*-
"""CMS 与 PCS 的串口设置面板。试连、保存配置和启停采集分别处理。"""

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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..communications.cms_config import CmsConfig, available_serial_ports
from ..communications.pcs_config import PcsConfig
from .theme import current_theme, install_glass_backdrop


def _t():
    """状态提示随全局主题刷新，不在打开设置窗口时固定颜色。"""
    return current_theme()


class SettingsPage(QWidget):
    """可重复打开的通信配置页。CMS 与 PCS 拥有独立的参数和保存操作。"""

    # 各标签页独立提交。保存与单次测试分别发信号，避免测试成功后意外开启采集。
    apply_requested = Signal(object)
    test_requested = Signal(object)
    pcs_apply_requested = Signal(object)
    pcs_test_requested = Signal(object)
    pcs_disconnect_requested = Signal()

    def __init__(
        self,
        get_config: Callable[[], CmsConfig],
        get_pcs_config: Callable[[], PcsConfig],
        parent=None,
    ):
        """分别构建 CMS 和 PCS 表单。通过回调读取当前生效的配置，编辑过程仅修改控件。"""
        super().__init__(parent)
        self._get_config = get_config
        self._get_pcs_config = get_pcs_config
        self._status_level = "info"
        self._testing = False
        self._can_control = True

        self.setObjectName("pageSettings")
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self.lbl_title = QLabel("设备串口配置", self)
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

        self.pcs_box = QGroupBox("PCS 通信参数", self)
        pcs_form = QFormLayout(self.pcs_box)
        pcs_form.setContentsMargins(14, 18, 14, 14)
        pcs_form.setHorizontalSpacing(12)
        pcs_form.setVerticalSpacing(10)

        pcs_port_row = QWidget(self.pcs_box)
        pcs_port_layout = QHBoxLayout(pcs_port_row)
        pcs_port_layout.setContentsMargins(0, 0, 0, 0)
        pcs_port_layout.setSpacing(6)
        self.pcs_port_combo = QComboBox(pcs_port_row)
        self.pcs_port_combo.setEditable(True)
        self.pcs_port_combo.setMinimumWidth(220)
        self.pcs_port_combo.setToolTip("选择 PCS 所连接的串口，也可手动输入端口名")
        self.pcs_refresh_ports_btn = QPushButton("刷新串口", pcs_port_row)
        self.pcs_refresh_ports_btn.clicked.connect(self._refresh_pcs_ports)
        pcs_port_layout.addWidget(self.pcs_port_combo, 1)
        pcs_port_layout.addWidget(self.pcs_refresh_ports_btn)
        pcs_form.addRow("PCS 串口:", pcs_port_row)

        self.pcs_protocol_label = QLabel(
            "Modbus RTU / 9600 bps / 8N1 / Slave ID 1 / 功能码 04H",
            self.pcs_box,
        )
        self.pcs_protocol_label.setWordWrap(True)
        pcs_form.addRow("协议参数:", self.pcs_protocol_label)

        self.pcs_timeout_spin = QDoubleSpinBox(self.pcs_box)
        self.pcs_timeout_spin.setRange(0.1, 10.0)
        self.pcs_timeout_spin.setDecimals(1)
        self.pcs_timeout_spin.setSingleStep(0.1)
        self.pcs_timeout_spin.setSuffix(" s")
        pcs_form.addRow("响应超时:", self.pcs_timeout_spin)

        self.pcs_interval_spin = QSpinBox(self.pcs_box)
        self.pcs_interval_spin.setRange(100, 60000)
        self.pcs_interval_spin.setSingleStep(100)
        self.pcs_interval_spin.setSuffix(" ms")
        pcs_form.addRow("轮询周期:", self.pcs_interval_spin)

        self.pcs_collecting_check = QCheckBox("启用 PCS 通信采集", self.pcs_box)
        pcs_form.addRow("采集状态:", self.pcs_collecting_check)

        pcs_actions = QHBoxLayout()
        self.pcs_defaults_btn = QPushButton("恢复默认", self.pcs_box)
        self.pcs_test_btn = QPushButton("测试连接", self.pcs_box)
        self.pcs_test_btn.setToolTip("只读测试 66 个 PCS 输入寄存器，不保存配置")
        self.pcs_disconnect_btn = QPushButton("断开连接", self.pcs_box)
        self.pcs_save_btn = QPushButton("保存 PCS 配置", self.pcs_box)
        self.pcs_save_btn.setObjectName("pcsSettingsSaveBtn")
        self.pcs_defaults_btn.clicked.connect(self._on_pcs_defaults)
        self.pcs_test_btn.clicked.connect(self._on_pcs_test)
        self.pcs_disconnect_btn.clicked.connect(self.pcs_disconnect_requested.emit)
        self.pcs_save_btn.clicked.connect(self._on_pcs_save)
        pcs_actions.addStretch(1)
        pcs_actions.addWidget(self.pcs_defaults_btn)
        pcs_actions.addWidget(self.pcs_test_btn)
        pcs_actions.addWidget(self.pcs_disconnect_btn)
        pcs_actions.addWidget(self.pcs_save_btn)
        pcs_form.addRow("", pcs_actions)

        self.config_tabs = QTabWidget(self)
        self.config_tabs.addTab(self.cms_box, "CMS")
        self.config_tabs.addTab(self.pcs_box, "PCS")
        root.addWidget(self.config_tabs, 1)

        self.status_label = QLabel("", self)
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        root.addWidget(self.status_label)

        self.apply_theme()
        self.refresh()
        self.show_status("CMS 和 PCS 配置保存在本地 SQLite。")

    def _pin_config(self, config: CmsConfig) -> None:
        """把 CMS 配置填入表单，并按模拟源和当前权限同步串口可编辑状态。"""
        self.port_combo.setCurrentText(config.port)
        self.baud_combo.setCurrentText(str(config.baudrate))
        self.timeout_spin.setValue(config.timeout_s)
        self.interval_spin.setValue(config.interval_ms)
        self.simulate_check.setChecked(config.simulate)
        self.collecting_check.setChecked(config.collecting)
        self._update_port_state(config.simulate)

    def _pin_pcs_config(self, config: PcsConfig) -> None:
        """回填 PCS 的可调参数，端口选择和刷新按钮沿用管理员编辑权限。"""
        self.pcs_port_combo.setCurrentText(config.port)
        self.pcs_timeout_spin.setValue(config.timeout_s)
        self.pcs_interval_spin.setValue(config.interval_ms)
        self.pcs_collecting_check.setChecked(config.collecting)
        self.pcs_refresh_ports_btn.setEnabled(self.save_btn.isEnabled())
        self.pcs_port_combo.setEnabled(self.save_btn.isEnabled())

    def _update_port_state(self, simulate: bool) -> None:
        """只有管理员选择真实 CMS 数据源时，端口输入和行选择才可用。"""
        editable = self.save_btn.isEnabled() and not simulate
        self.port_combo.setEnabled(editable)
        self.ports_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
            if editable else QAbstractItemView.SelectionMode.NoSelection
        )
        self._sync_port_selection(self.port_combo.currentText())

    def _on_port_selected(self, row: int, _column: int, _previous_row: int, _previous_column: int) -> None:
        """使用设备名列更新输入框，避免把右侧描述文字当成串口路径。"""
        if not self.port_combo.isEnabled():
            return
        item = self.ports_table.item(row, 0)
        if item is not None:
            self.port_combo.setCurrentText(item.text())

    def _sync_port_selection(self, port: str) -> None:
        """按端口名更新列表选区，手动输入的端口不在列表中时取消高亮。"""
        # 表格和输入框相互监听。程序同步选中行时阻断反向信号，防止递归改写输入。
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
        """从表单生成 CMS 配置快照，超时以秒计，轮询间隔以毫秒计。"""
        try:
            baudrate = int(self.baud_combo.currentText().strip())
        except ValueError:
            # 不把非法输入静默替换为默认波特率，交给 validation_error 给出明确的范围提示。
            baudrate = 0
        return CmsConfig(
            port=self.port_combo.currentText().strip(),
            baudrate=baudrate,
            timeout_s=float(self.timeout_spin.value()),
            interval_ms=int(self.interval_spin.value()),
            simulate=self.simulate_check.isChecked(),
            collecting=self.collecting_check.isChecked(),
        )

    def _build_pcs_config(self) -> PcsConfig:
        """只读取 PCS 的可编辑参数，固定站号和波特率使用协议定义的默认值。"""
        return PcsConfig(
            port=self.pcs_port_combo.currentText().strip(),
            timeout_s=float(self.pcs_timeout_spin.value()),
            interval_ms=int(self.pcs_interval_spin.value()),
            collecting=self.pcs_collecting_check.isChecked(),
        )

    def _on_pcs_save(self) -> None:
        """参数格式通过检查后，交给主窗口核对权限、端口冲突和持久化结果。"""
        config = self._build_pcs_config()
        error = config.validation_error()
        if error:
            self.show_status(error, "error")
            return
        self.pcs_apply_requested.emit(config)

    def _on_pcs_test(self) -> None:
        """测试当前表单值，不要求预先保存配置或开启持续采集。"""
        config = self._build_pcs_config()
        error = config.validation_error()
        if error:
            self.show_status(error, "error")
            return
        self.pcs_test_requested.emit(config)

    def _on_pcs_defaults(self) -> None:
        """只恢复 PCS 表单中的默认值，保存前不改变正在使用的配置。"""
        self._pin_pcs_config(PcsConfig())
        self.show_status("已恢复 PCS 默认配置；点击“保存 PCS 配置”后生效。", "warn")

    def _refresh_pcs_ports(self, _checked: bool = False) -> None:
        """重新枚举设备，同时保留手动输入或暂时离线的 PCS 端口名。"""
        current = self.pcs_port_combo.currentText().strip() or self._get_pcs_config().port
        ports = available_serial_ports()
        devices = [device for device, _description in ports]
        if current and current not in devices:
            devices.insert(0, current)
        self.pcs_port_combo.blockSignals(True)
        self.pcs_port_combo.clear()
        self.pcs_port_combo.addItems(devices)
        self.pcs_port_combo.setCurrentText(current)
        self.pcs_port_combo.blockSignals(False)

    def _on_save(self) -> None:
        """校验 CMS 表单后发出配置请求，是否应用由主窗口决定。"""
        config = self._build_config()
        error = config.validation_error()
        if error:
            self.show_status(error, "error")
            return
        self.apply_requested.emit(config)

    def _on_test(self) -> None:
        """提交 CMS 单次测试请求，保留表单中的模拟源选择。"""
        config = self._build_config()
        error = config.validation_error()
        if error:
            self.show_status(error, "error")
            return
        self.test_requested.emit(config)

    def _on_defaults(self) -> None:
        """把默认值填入 CMS 表单，不立即写回数据库。"""
        self._pin_config(CmsConfig())
        self.show_status("已恢复默认值；点击「保存并应用」后生效。", "warn")

    def _refresh_ports(self, _checked: bool = False) -> None:
        """同步刷新 CMS 下拉框和设备说明表，保留手动输入的端口路径。"""
        current = self.port_combo.currentText().strip() or self._get_config().port
        ports = available_serial_ports()
        self.port_combo.blockSignals(True)
        self.port_combo.clear()
        # 枚举结果中可能没有 /dev/pts/N。保留输入值仅供重新选择，不能表示该端口已在线。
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
        """从当前生效的配置重建两个表单。重新打开窗口时放弃未保存的编辑。"""
        self._pin_config(self._get_config())
        self._pin_pcs_config(self._get_pcs_config())
        self._refresh_ports()
        self._refresh_pcs_ports()

    def set_can_control(self, enabled: bool) -> None:
        """账号切换时重新检查两个标签页的编辑、测试和断开按钮权限。"""
        self._can_control = enabled
        for widget in (
            self.port_combo,
            self.refresh_ports_btn,
            self.baud_combo,
            self.timeout_spin,
            self.interval_spin,
            self.simulate_check,
            self.collecting_check,
            self.save_btn,
            self.defaults_btn,
            self.pcs_port_combo,
            self.pcs_refresh_ports_btn,
            self.pcs_timeout_spin,
            self.pcs_interval_spin,
            self.pcs_collecting_check,
            self.pcs_save_btn,
            self.pcs_defaults_btn,
            self.pcs_disconnect_btn,
        ):
            widget.setEnabled(enabled)
        self._pin_config(self._get_config())
        self._pin_pcs_config(self._get_pcs_config())
        self.set_testing(self._testing)

    def set_testing(self, testing: bool) -> None:
        """连接测试共享结果区，测试完成前两个测试按钮均不可重复点击。"""
        self._testing = testing
        for button in (self.test_btn, self.pcs_test_btn):
            button.setEnabled(self._can_control and not testing)

    def show_status(self, text: str, level: str = "info") -> None:
        """按结果级别展示纯文本提示，保留级别供切换主题后重新着色。"""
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
        """刷新标题和状态栏颜色，不重置表单中尚未保存的输入。"""
        self.lbl_title.setStyleSheet(
            f"color:{_t().accent};font-size:16px;font-weight:bold;"
        )
        self.show_status(self.status_label.text(), self._status_level)


class CmsSettingsDialog(QDialog):
    """复用同一配置窗口；关闭隐藏，重新打开时加载已保存配置。"""

    def __init__(
        self,
        get_config: Callable[[], CmsConfig],
        get_pcs_config: Callable[[], PcsConfig],
        parent=None,
    ):
        """创建非模态设备配置窗口，打开时主界面的仿真和采集保持运行。"""
        super().__init__(parent)
        self.setObjectName("cmsSettingsDialog")
        self.setWindowTitle("设备串口配置")
        self.setModal(False)
        self.resize(720, 700)
        self._glass_backdrop = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        self.page = SettingsPage(get_config, get_pcs_config, parent=self)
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
        """隐藏后打开时重新加载配置，已显示时只置前，避免覆盖正在编辑的内容。"""
        if not self.isVisible():
            self.page.refresh()
            self.page.show_status("各设备独立保存。测试连接只读取数据，关闭窗口会丢弃未保存的修改。")
            parent = self.parentWidget()
            if parent is not None:
                self.move(parent.frameGeometry().center() - self.rect().center())
            self.show()
        self.raise_()
        self.activateWindow()

    def apply_theme(self) -> None:
        """向复用的设置页面传递主题变化并重绘对话框。"""
        self.page.apply_theme()
        self.update()
