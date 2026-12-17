"""系统配置页。串口表单按设备独立保存，用户和主题操作复用主窗口入口。"""
from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDoubleSpinBox,
    QFormLayout, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QPushButton,
    QSpinBox, QStackedWidget, QTableWidget, QTableWidgetItem, QTabWidget,
    QVBoxLayout, QWidget,
)

from ..communications.bms_config import BmsConfig
from ..communications.cms_config import CmsConfig, available_serial_ports
from ..communications.pcs_config import PcsConfig
from ..storage.db import User
from .hmi_widgets import Led
from .point_view import PointSettings
from .trend_chart import DEFAULT_SECONDS, MAX_SECONDS, MIN_SECONDS
from .theme import current_theme, list_themes


def _form(box: QGroupBox) -> QFormLayout:
    layout = QFormLayout(box)
    layout.setContentsMargins(18, 22, 18, 18)
    layout.setHorizontalSpacing(16)
    layout.setVerticalSpacing(14)
    layout.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return layout


def _actions(*buttons: QPushButton) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(10)
    for button in buttons:
        row.addWidget(button)
    row.addStretch()
    return row


def _serial_form(box: QGroupBox) -> QVBoxLayout:
    layout = QVBoxLayout(box)
    layout.setContentsMargins(20, 22, 20, 20)
    layout.setSpacing(18)
    return layout


def _serial_actions(form: QVBoxLayout, device: str) -> tuple[QPushButton, QPushButton, QPushButton, QPushButton]:
    defaults = QPushButton("恢复默认")
    test = QPushButton("测试连接")
    disconnect = QPushButton("断开连接")
    save = QPushButton(f"保存 {device} 配置")
    save.setObjectName("btnPrimary")
    actions = QHBoxLayout()
    actions.setSpacing(10)
    actions.addWidget(defaults)
    actions.addStretch()
    for button in (test, disconnect, save):
        actions.addWidget(button)
    form.addStretch()
    form.addLayout(actions)
    return defaults, test, disconnect, save


def _hint(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _baud_combo() -> QComboBox:
    combo = QComboBox()
    combo.setEditable(True)
    combo.addItems(["9600", "19200", "38400", "57600", "115200", "230400"])
    edit = combo.lineEdit()
    if edit is not None:
        edit.setValidator(QIntValidator(300, 4_000_000, combo))
    return combo


def _baud_value(combo: QComboBox) -> int:
    try:
        return int(combo.currentText().strip())
    except ValueError:
        return 0


def _serial_fields(form: QVBoxLayout, port: QComboBox, function: str = "") -> tuple[QComboBox, QDialog, QDoubleSpinBox, QSpinBox, QSpinBox]:
    baud = _baud_combo()
    station = QSpinBox()
    station.setRange(1, 247)
    station.setToolTip("默认从站地址。点表中留空的从站列跟随此设置。")
    timeout = QDoubleSpinBox()
    timeout.setRange(0.1, 10.0)
    timeout.setDecimals(1)
    timeout.setSingleStep(0.1)
    timeout.setSuffix(" s")
    interval = QSpinBox()
    interval.setRange(100, 60000)
    interval.setSingleStep(100)
    interval.setSuffix(" ms")
    grid = QGridLayout()
    grid.setHorizontalSpacing(18)
    grid.setVerticalSpacing(8)
    fields = (
        ("串口", port), ("波特率", baud), ("从站地址", station),
        ("响应超时", timeout), ("轮询周期", interval),
        ("协议参数", _hint(f"RTU / 8N1 / {function}" if function else "尚未接入")),
    )
    for index, (title, widget) in enumerate(fields):
        row, col = divmod(index, 2)
        label = QLabel(title)
        label.setBuddy(widget)
        grid.addWidget(label, row * 2, col)
        grid.addWidget(widget, row * 2 + 1, col)
        grid.setColumnStretch(col, 1)
    form.addLayout(grid)
    return baud, timeout, interval, station


class SettingsPage(QWidget):
    """独立导航的第九页，表单通过信号提交给主窗口做权限、冲突和持久化检查。"""

    apply_requested = Signal(object)
    test_requested = Signal(object)
    pcs_apply_requested = Signal(object)
    pcs_test_requested = Signal(object)
    cms_disconnect_requested = Signal()
    pcs_disconnect_requested = Signal()
    bms_apply_requested = Signal(object)
    theme_requested = Signal(str)

    def __init__(
        self,
        point_views,
        get_users: Callable[[], list[User]],
        get_config: Callable[[], CmsConfig],
        get_pcs_config: Callable[[], PcsConfig],
        get_bms_config: Callable[[], BmsConfig],
        parent=None,
    ):
        super().__init__(parent)
        self._get_users = get_users
        self._username = ""
        self._get_config = get_config
        self._get_pcs_config = get_pcs_config
        self._get_bms_config = get_bms_config
        self._status_level = "info"
        self._testing = False
        self._can_control = False
        self.setObjectName("pageSettings")
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        body = QHBoxLayout()
        root.addLayout(body, 1)
        body.setSpacing(14)
        sidebar = QGroupBox("系统配置")
        sidebar.setFixedWidth(180)
        menu = QVBoxLayout(sidebar)
        menu.setContentsMargins(10, 20, 10, 14)
        menu.setSpacing(8)
        self.sections = QStackedWidget()
        self.section_buttons: list[QPushButton] = []
        self.serial_page = self._serial_page()
        self.account_dialog = self._account_dialog()
        self.source_page = self._source_page()
        self.preferences_page = self._preferences_page()
        self.point_page = PointSettings(point_views)
        for title, entries in (
            ("设备管理", (("串口配置", self.serial_page), ("点表配置", self.point_page),
                          ("模拟数据", self.source_page))),
            ("系统管理", (("系统偏好", self.preferences_page),)),
        ):
            heading = QLabel(title)
            heading.setObjectName("settingsHeading")
            menu.addWidget(heading)
            for name, page in entries:
                button = QPushButton(name)
                button.setCheckable(True)
                button.setMinimumHeight(42)
                button.setAutoExclusive(True)
                self.sections.addWidget(page)
                button.clicked.connect(lambda checked=False, target=page: self.sections.setCurrentWidget(target))
                self.section_buttons.append(button)
                menu.addWidget(button)
            if title == "设备管理":
                menu.addSpacing(10)
        self.account_btn = QPushButton("用户管理…")
        self.account_btn.setMinimumHeight(42)
        self.account_btn.clicked.connect(self._open_accounts)
        menu.addWidget(self.account_btn)
        self.sections.currentChanged.connect(
            lambda: self.status_label.setVisible(self.sections.currentWidget() is not self.point_page)
        )
        self.section_buttons[0].setChecked(True)
        menu.addStretch()
        self.role_label = _hint("")
        self.role_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        menu.addWidget(self.role_label)
        body.addWidget(sidebar)
        body.addWidget(self.sections, 1)
        self.status_label = _hint("")
        self.status_label.setMinimumHeight(26)
        root.addWidget(self.status_label)
        self.apply_theme()

    def _serial_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        overview = QHBoxLayout()
        overview.setSpacing(14)
        layout.addLayout(overview)
        row = QHBoxLayout()
        layout.addLayout(row, 1)
        row.setSpacing(14)
        self.config_tabs = QTabWidget()
        row.addWidget(self.config_tabs, 2)
        self.cms_box = QGroupBox("CMS 通信参数")
        self.bms_box = QGroupBox("BMS 串口预设")
        self.pcs_box = QGroupBox("PCS 通信参数")
        self.port_combo, self.bms_port_combo, self.pcs_port_combo = QComboBox(), QComboBox(), QComboBox()
        self._ports: dict[QWidget, QComboBox] = {}
        for box, combo in (
            (self.cms_box, self.port_combo),
            (self.bms_box, self.bms_port_combo),
            (self.pcs_box, self.pcs_port_combo),
        ):
            self._ports[box] = combo
            self.config_tabs.addTab(box, box.title())
            box.setTitle("")
            box.setObjectName("serialForm")
            combo.setEditable(True)
            combo.setToolTip("从右侧选择，或输入 COM3、/dev/ttyUSB0 等串口名")
            combo.currentTextChanged.connect(self._sync_port_selection)

        cms = _serial_form(self.cms_box)
        self.baud_combo, self.timeout_spin, self.interval_spin, self.slave_spin = _serial_fields(
            cms, self.port_combo, "03H",
        )
        self.simulate_check = QCheckBox("使用模拟数据源（无需真实 CMS）")
        self.collecting_check = QCheckBox("启用 CMS 通信采集")
        options = QHBoxLayout()
        options.addWidget(self.simulate_check)
        options.addWidget(self.collecting_check)
        cms.addLayout(options)
        self.defaults_btn, self.test_btn, self.disconnect_btn, self.save_btn = _serial_actions(cms, "CMS")
        self.disconnect_btn.clicked.connect(self.cms_disconnect_requested.emit)
        self.defaults_btn.clicked.connect(self._on_defaults)
        self.test_btn.clicked.connect(self._on_test)
        self.save_btn.clicked.connect(self._on_save)

        bms = _serial_form(self.bms_box)
        self.bms_baud_combo, self.bms_timeout_spin, self.bms_interval_spin, self.bms_slave_spin = _serial_fields(
            bms, self.bms_port_combo,
        )
        bms.addWidget(_hint("BMS 通信协议尚未接入。此处仅保存串口参数，不占用串口，也不会启动采集。"))
        (self.bms_defaults_btn, self.bms_test_btn, self.bms_disconnect_btn,
         self.bms_save_btn) = _serial_actions(bms, "BMS")
        for button in (self.bms_test_btn, self.bms_disconnect_btn):
            button.setEnabled(False)
            button.setToolTip("BMS 通信协议尚未接入")
        self.bms_defaults_btn.clicked.connect(self._on_bms_defaults)
        self.bms_save_btn.clicked.connect(self._on_bms_save)

        pcs = _serial_form(self.pcs_box)
        self.pcs_baud_combo, self.pcs_timeout_spin, self.pcs_interval_spin, self.pcs_slave_spin = _serial_fields(
            pcs, self.pcs_port_combo, "04H",
        )
        self.pcs_collecting_check = QCheckBox("启用 PCS 通信采集")
        pcs_options = QHBoxLayout()
        pcs_options.addWidget(self.pcs_collecting_check)
        pcs_options.addWidget(_hint("开启后仅显示串口读数，停采后切回本地仿真。"))
        pcs.addLayout(pcs_options)
        (self.pcs_defaults_btn, self.pcs_test_btn, self.pcs_disconnect_btn,
         self.pcs_save_btn) = _serial_actions(pcs, "PCS")
        self.pcs_defaults_btn.clicked.connect(self._on_pcs_defaults)
        self.pcs_test_btn.clicked.connect(self._on_pcs_test)
        self.pcs_disconnect_btn.clicked.connect(self.pcs_disconnect_requested.emit)
        self.pcs_save_btn.clicked.connect(self._on_pcs_save)

        ports = QGroupBox("可用串口")
        listing = QVBoxLayout(ports)
        listing.setContentsMargins(12, 20, 12, 12)
        self.port_hint = _hint("")
        listing.addWidget(self.port_hint)
        self.ports_table = QTableWidget(0, 2)
        self.ports_table.setHorizontalHeaderLabels(["串口", "设备说明"])
        self.ports_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ports_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.ports_table.setAlternatingRowColors(True)
        self.ports_table.setWordWrap(False)
        self.ports_table.verticalHeader().setVisible(False)
        self.ports_table.verticalHeader().setDefaultSectionSize(30)
        header = self.ports_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.ports_table.currentCellChanged.connect(self._on_port_selected)
        listing.addWidget(self.ports_table, 1)
        self.empty_ports = _hint("未检测到串口\n连接设备后，请刷新串口列表。")
        self.empty_ports.setAlignment(Qt.AlignmentFlag.AlignCenter)
        listing.addWidget(self.empty_ports, 1)
        self.refresh_ports_btn = QPushButton("刷新串口")
        self.refresh_ports_btn.clicked.connect(self._refresh_ports)
        listing.addWidget(self.refresh_ports_btn)

        self.cms_saved = _hint("")
        self.bms_saved = _hint("")
        self.pcs_saved = _hint("")
        self.comm_lights: dict[str, Led] = {}
        self.comm_labels: dict[str, QLabel] = {}
        for key, summary in (("cms", self.cms_saved), ("bms", self.bms_saved), ("pcs", self.pcs_saved)):
            light = Led()
            light.setFixedSize(22, 22)
            state = QLabel("等待")
            state.setMinimumWidth(60)
            card = QGroupBox(key.upper())
            content = QVBoxLayout(card)
            content.setContentsMargins(16, 14, 16, 12)
            line = QHBoxLayout()
            line.setSpacing(4)
            line.addWidget(light)
            line.addWidget(state)
            line.addStretch()
            content.addLayout(line)
            content.addWidget(summary)
            overview.addWidget(card, 1)
            self.comm_lights[key] = light
            self.comm_labels[key] = state
        row.addWidget(ports, 1)
        self.simulate_check.toggled.connect(self._update_port_state)
        self.config_tabs.currentChanged.connect(self._update_port_state)
        return page

    def _open_accounts(self) -> None:
        self._refresh_accounts()
        self.account_dialog.open()

    def _account_dialog(self) -> QDialog:
        page = QDialog(self)
        page.setWindowTitle("用户管理")
        page.resize(760, 480)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(18, 14, 18, 16)
        account = QGroupBox("当前用户")
        form = _form(account)
        self.account_name = _hint("")
        self.account_role = _hint("")
        form.addRow("登录账号", self.account_name)
        form.addRow("角色权限", self.account_role)
        self.password_btn = QPushButton("修改密码")
        self.switch_btn = QPushButton("切换用户")
        self.switch_btn.clicked.connect(page.accept)
        form.addRow("", _actions(self.password_btn, self.switch_btn))
        layout.addWidget(account)
        management = QGroupBox("系统账号")
        accounts = QVBoxLayout(management)
        accounts.setContentsMargins(18, 16, 18, 12)
        toolbar = QHBoxLayout()
        self.user_count = _hint("")
        toolbar.addWidget(self.user_count, 1)
        self.manage_btn = QPushButton("用户管理")
        self.manage_btn.setObjectName("btnPrimary")
        self.manage_btn.setToolTip("新增、编辑或删除账号，修改权限和重置密码")
        toolbar.addWidget(self.manage_btn)
        accounts.addLayout(toolbar)
        self.users_table = QTableWidget(0, 4)
        self.users_table.setHorizontalHeaderLabels(["用户名", "显示名称", "角色", "状态"])
        self.users_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.users_table.verticalHeader().hide()
        self.users_table.setAlternatingRowColors(True)
        self.users_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.users_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        accounts.addWidget(self.users_table)
        layout.addWidget(management, 1)
        close = QPushButton("关闭")
        close.setDefault(True)
        close.clicked.connect(page.reject)
        layout.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        return page

    def _refresh_accounts(self):
        users = self._get_users() if self._can_control else []
        self.users_table.setRowCount(len(users))
        self.users_table.setVisible(self._can_control)
        if not self._can_control:
            self.user_count.setText("仅管理员可查看和管理全部账号。")
            return
        enabled = sum(user.enabled for user in users)
        self.user_count.setText(f"共 {len(users)} 个账号，已启用 {enabled} 个，已禁用 {len(users) - enabled} 个")
        for row, user in enumerate(users):
            name = user.username + ("（当前登录）" if user.username == self._username else "")
            status = "已启用" if user.enabled else "已禁用"
            for col, value in enumerate((name, user.display_name, user.role_label, status)):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.users_table.setItem(row, col, item)

    def _source_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        box = QGroupBox("模拟数据")
        form = _form(box)
        form.addRow(_hint("CMS 和 PCS 与串口配置共用表单。点击对应保存按钮时，同时应用该设备的端口和采集参数。"))
        self.cms_sim = QCheckBox("使用 CMS 模拟数据")
        self.pcs_sim = QCheckBox("使用 PCS 模拟数据")
        self.bms_sim = QCheckBox("显示 BMS 模拟数据")
        self.freq_sim = QCheckBox("启用模拟频率源")
        self.cms_source_save = QPushButton("保存 CMS 配置")
        self.pcs_source_save = QPushButton("保存 PCS 配置")
        self.cms_source_save.clicked.connect(self._on_save)
        self.pcs_source_save.clicked.connect(self._on_pcs_save)
        self.cms_sim.toggled.connect(self.simulate_check.setChecked)
        self.simulate_check.toggled.connect(self.cms_sim.setChecked)
        self.pcs_sim.toggled.connect(lambda on: self.pcs_collecting_check.setChecked(not on))
        self.pcs_collecting_check.toggled.connect(lambda on: self.pcs_sim.setChecked(not on))
        self.pcs_sim.setChecked(not self.pcs_collecting_check.isChecked())
        self.cms_summary = _hint("")
        self.pcs_summary = _hint("")
        for check, summary, save in ((self.cms_sim, self.cms_summary, self.cms_source_save),
                                     (self.pcs_sim, self.pcs_summary, self.pcs_source_save)):
            row = QHBoxLayout()
            row.addWidget(summary, 1)
            row.addWidget(save)
            form.addRow(check, row)
        for signal in (self.port_combo.currentTextChanged, self.pcs_port_combo.currentTextChanged,
                       self.collecting_check.toggled, self.simulate_check.toggled, self.pcs_collecting_check.toggled):
            signal.connect(self._source_summary)
        layout.addWidget(box)
        local = QGroupBox("本地仿真 · 切换后立即生效")
        options = _form(local)
        options.addRow(self.bms_sim, _hint("关闭后 BMS 页暂停显示模拟读数。当前没有真实 BMS 数据源。"))
        options.addRow(self.freq_sim, _hint("关闭后使用 50 Hz 占位值，策略页暂停扫频和频率调节。总览仍为本地仿真。"))
        layout.addWidget(local)
        layout.addStretch()
        return page

    def update_device_summary(self) -> None:
        """始终读取已应用的参数，避免误把表单草稿或配置状态当作连接结果。"""
        cms = self._get_config()
        bms = self._get_bms_config()
        pcs = self._get_pcs_config()
        source = "模拟数据" if cms.simulate else f"{cms.port} · 站 {cms.slave_id} · {cms.baudrate} bps"
        self.cms_saved.setText(source + (" · 已启用采集" if cms.collecting else " · 已停采"))
        self.bms_saved.setText(f"{bms.port} · 站 {bms.slave_id} · {bms.baudrate} bps · 仅预设" if bms.port else "未配置 · 仅预设")
        self.pcs_saved.setText(f"{pcs.port} · 站 {pcs.slave_id} · {pcs.baudrate} bps · 已启用采集" if pcs.collecting else "本地仿真 · 串口停采")

    def _source_summary(self) -> None:
        cms = "模拟数据" if self.simulate_check.isChecked() else f"串口 {self.port_combo.currentText()}"
        action = "启动采集" if self.collecting_check.isChecked() else "停止采集"
        self.cms_summary.setText(f"保存后使用{cms}，{action}。")
        self.pcs_summary.setText("保存后停止串口采集，切换到本地仿真。" if self.pcs_sim.isChecked()
                                 else f"保存后启动串口 {self.pcs_port_combo.currentText()} 只读采集。")

    def _preferences_page(self) -> QWidget:
        page = QWidget()
        layout = QGridLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        layout.addWidget(self._theme_box(), 0, 0)
        layout.addWidget(self._notification_box(), 1, 0)
        layout.addWidget(self._trend_box(), 0, 1, 2, 1)
        layout.setColumnStretch(0, 1)
        layout.setColumnStretch(1, 1)
        layout.setRowStretch(2, 1)
        return page

    def _notification_box(self) -> QGroupBox:
        box = QGroupBox("告警通知卡片")
        form = _form(box)
        self.notification_check = QCheckBox("新告警出现时，在右下角弹出通知卡片")
        form.addRow("弹窗提醒", self.notification_check)
        form.addRow("显示方式", _hint("最多同时显示 5 张卡片，8 秒后自动收起。鼠标悬停可暂停倒计时，点击卡片可查看详情。"))
        form.addRow("生效范围", _hint("切换后立即保存，与告警中心同步。关闭后会收起当前卡片，仍保留告警记录、未确认计数和日志。"))
        return box

    def _trend_box(self) -> QGroupBox:
        box = QGroupBox("总览 · 运行趋势")
        form = _form(box)
        self.trend_seconds = QSpinBox()
        self.trend_seconds.setRange(MIN_SECONDS, MAX_SECONDS)
        self.trend_seconds.setSuffix(" 秒")
        self.trend_seconds.setValue(DEFAULT_SECONDS)
        self.trend_seconds.setMaximumWidth(220)
        form.addRow("显示时长", self.trend_seconds)
        form.addRow("", _hint(f"可设置 {MIN_SECONDS}–{MAX_SECONDS} 秒，默认 {DEFAULT_SECONDS} 秒。频率和功率共用时间轴，按 24 小时制显示本地时间，右端为最新采样时刻。"))
        self.trend_locked = QCheckBox("锁定图表操作")
        form.addRow("操作限制", self.trend_locked)
        form.addRow("", _hint("锁定后保持实时跟随，禁用滚轮平移、拖动和暂停。"))
        form.addRow("", _hint("应用后恢复实时跟随。仅显示本次启动后采集的数据，未采集的区间留空。"))
        self.trend_apply = QPushButton("保存并应用")
        self.trend_apply.setObjectName("btnPrimary")
        form.addRow("", _actions(self.trend_apply))
        return box

    def _theme_box(self) -> QGroupBox:
        box = QGroupBox("界面主题")
        form = _form(box)
        self.theme_combo = QComboBox()
        self.theme_combo.setMaximumWidth(360)
        for theme in list_themes():
            self.theme_combo.addItem(theme.name, theme.key)
        apply = QPushButton("应用主题")
        apply.setObjectName("btnPrimary")
        apply.clicked.connect(lambda: self.theme_requested.emit(self.theme_combo.currentData()))
        selection = QHBoxLayout()
        selection.addWidget(self.theme_combo, 1)
        selection.addWidget(apply)
        selection.addStretch()
        form.addRow("主题选择", selection)
        form.addRow("", _hint("应用后立即切换界面主题，下次启动继续使用所选主题。"))
        self.theme_apply_btn = apply
        return box

    def _update_port_state(self) -> None:
        self.port_combo.setEnabled(self._can_control and not self.simulate_check.isChecked())
        combo = self._ports[self.config_tabs.currentWidget()]
        self.ports_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection if combo.isEnabled()
            else QAbstractItemView.SelectionMode.NoSelection
        )
        count = self.ports_table.rowCount()
        if not self._can_control:
            hint = "当前仅可查看，串口参数由管理员修改。"
        elif not combo.isEnabled():
            hint = "取消勾选「使用模拟数据源」后可选择或输入 CMS 串口。"
        elif count:
            hint = f"检测到 {count} 个串口，选择一行填入当前设备。"
        else:
            hint = "也可在左侧手动输入串口名称。"
        self.port_hint.setText(hint)
        self._sync_port_selection()

    def _on_port_selected(self, row: int, _column: int, _prev_row: int, _prev_column: int) -> None:
        combo = self._ports[self.config_tabs.currentWidget()]
        item = self.ports_table.item(row, 0)
        if combo.isEnabled() and item is not None:
            combo.setCurrentText(item.text())

    def _sync_port_selection(self) -> None:
        port = self._ports[self.config_tabs.currentWidget()].currentText().strip()
        with QSignalBlocker(self.ports_table):
            self.ports_table.clearSelection()
            self.ports_table.setCurrentCell(-1, -1)
            for row in range(self.ports_table.rowCount()):
                item = self.ports_table.item(row, 0)
                if item is not None and item.text() == port:
                    self.ports_table.setCurrentCell(row, 0)
                    break

    def _refresh_ports(self) -> None:
        ports = available_serial_ports()
        self.empty_ports.setVisible(not ports)
        self.ports_table.setVisible(bool(ports))
        for combo in self._ports.values():
            current = combo.currentText()
            with QSignalBlocker(combo):
                combo.clear()
                for device, desc in ports:
                    combo.addItem(device)
                    combo.setItemData(combo.count() - 1, desc, Qt.ItemDataRole.ToolTipRole)
                combo.setCurrentText(current)
        with QSignalBlocker(self.ports_table):
            self.ports_table.setRowCount(len(ports))
            for row, (device, desc) in enumerate(ports):
                for col, value in enumerate((device, desc or "设备说明不可用")):
                    item = QTableWidgetItem(value)
                    item.setToolTip(value)
                    self.ports_table.setItem(row, col, item)
        self._update_port_state()

    def _pin_config(self, config: CmsConfig) -> None:
        self.port_combo.setCurrentText(config.port)
        self.baud_combo.setCurrentText(str(config.baudrate))
        self.slave_spin.setValue(config.slave_id)
        self.timeout_spin.setValue(config.timeout_s)
        self.interval_spin.setValue(config.interval_ms)
        self.simulate_check.setChecked(config.simulate)
        self.collecting_check.setChecked(config.collecting)

    def _pin_pcs_config(self, config: PcsConfig) -> None:
        self.pcs_port_combo.setCurrentText(config.port)
        self.pcs_baud_combo.setCurrentText(str(config.baudrate))
        self.pcs_slave_spin.setValue(config.slave_id)
        self.pcs_timeout_spin.setValue(config.timeout_s)
        self.pcs_interval_spin.setValue(config.interval_ms)
        self.pcs_collecting_check.setChecked(config.collecting)

    def _on_bms_save(self) -> None:
        config = BmsConfig(self.bms_port_combo.currentText().strip(), _baud_value(self.bms_baud_combo),
                           self.bms_timeout_spin.value(), self.bms_interval_spin.value(), self.bms_slave_spin.value())
        if error := config.validation_error():
            self.show_status(error, "error")
            return
        self.bms_apply_requested.emit(config)

    def _build_config(self) -> CmsConfig:
        """从表单生成 CMS 配置快照，超时以秒计，轮询间隔以毫秒计。"""
        return CmsConfig(
            port=self.port_combo.currentText().strip(),
            slave_id=self.slave_spin.value(),
            baudrate=_baud_value(self.baud_combo),
            timeout_s=float(self.timeout_spin.value()),
            interval_ms=int(self.interval_spin.value()),
            simulate=self.simulate_check.isChecked(),
            collecting=self.collecting_check.isChecked(),
        )

    def _build_pcs_config(self) -> PcsConfig:
        """读取 PCS 串口、从站地址及轮询参数。"""
        return PcsConfig(
            port=self.pcs_port_combo.currentText().strip(),
            slave_id=self.pcs_slave_spin.value(),
            baudrate=_baud_value(self.pcs_baud_combo),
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
        self.show_status("已恢复默认值；点击「保存 CMS 配置」后生效。", "warn")

    def _pin_bms_config(self, bms: BmsConfig) -> None:
        self.bms_port_combo.setCurrentText(bms.port)
        self.bms_baud_combo.setCurrentText(str(bms.baudrate) if bms.baudrate else "")
        self.bms_slave_spin.setValue(bms.slave_id)
        self.bms_timeout_spin.setValue(bms.timeout_s)
        self.bms_interval_spin.setValue(bms.interval_ms)

    def _on_bms_defaults(self) -> None:
        self._pin_bms_config(BmsConfig())
        self.show_status("已恢复 BMS 默认值，请填写串口和波特率后点击「保存 BMS 配置」。", "warn")

    def refresh(self) -> None:
        """离开系统配置再返回时，按当前生效的配置刷新。"""
        self.theme_combo.setCurrentIndex(self.theme_combo.findData(current_theme().key))
        self._refresh_accounts()
        self._pin_config(self._get_config())
        self._pin_pcs_config(self._get_pcs_config())
        self._pin_bms_config(self._get_bms_config())
        self._refresh_ports()
        self._source_summary()
        self.update_device_summary()
        if not self._testing:
            self.show_status("串口配置分设备保存。连接测试只读取数据，离开配置页会放弃未保存的修改。"
                             if self._can_control else "当前账号只能查看串口参数。")

    def set_user(self, user: User | None) -> None:
        self._username = user.username if user else ""
        active = bool(user and user.enabled)
        self._can_control = bool(active and user and user.is_admin)
        self.account_name.setText(f"{user.display_name}（{user.username}）" if user else "未登录")
        self.account_role.setText(user.role_label if user else "—")
        self.role_label.setText(user.role_label if user else "未登录")
        self.manage_btn.setEnabled(self._can_control)
        self.point_page.set_admin(self._can_control)
        self.password_btn.setEnabled(active)
        self.switch_btn.setEnabled(active)
        self.freq_sim.setEnabled(bool(active and user and user.can_control))
        for widget in (self.cms_box, self.bms_box, self.pcs_box, self.refresh_ports_btn,
                       self.cms_sim, self.pcs_sim, self.bms_sim, self.cms_source_save, self.pcs_source_save):
            widget.setEnabled(self._can_control)
        self.set_testing(self._testing)
        self.refresh()

    def set_local_sources(self, bms: bool, frequency: bool) -> None:
        with QSignalBlocker(self.bms_sim), QSignalBlocker(self.freq_sim):
            self.bms_sim.setChecked(bms)
            self.freq_sim.setChecked(frequency)

    def set_testing(self, testing: bool) -> None:
        """连接测试共享结果区，测试完成前两个测试按钮均不可重复点击。"""
        self._testing = testing
        for button in (self.test_btn, self.pcs_test_btn):
            button.setEnabled(self._can_control and not testing)

    def show_status(self, text: str, level: str = "info") -> None:
        """按结果级别展示纯文本提示，保留级别供切换主题后重新着色。"""
        self._status_level = level
        th = current_theme()
        color = {
            "ok": th.green,
            "warn": th.yellow,
            "error": th.red,
        }.get(level, th.muted)
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color:{color};font-size:12px;")

    def apply_theme(self) -> None:
        self.theme_combo.setCurrentIndex(self.theme_combo.findData(current_theme().key))
        self.show_status(self.status_label.text(), self._status_level)
