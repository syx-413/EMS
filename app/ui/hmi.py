# -*- coding: utf-8 -*-
"""储能柜 EMS 监控界面（Qt / PySide6）

基础布局来自 ui/ems_hmi.ui。用 Designer 修改后运行 build_ui.sh 或 build_ui.bat，
由 pyside6-uic 重新生成 app/ui/ui_ems_hmi.py。运行时再挂载日志页和 PCS 监测等控件。

CMS 和 PCS 工作线程只读采集设备数据并发回快照。
界面线程处理权限、告警和显示。定时调度在 TaskManager.tick，重绘入口是 _refresh。
"""
from __future__ import annotations

import sqlite3
from contextlib import nullcontext
from dataclasses import replace
from typing import Optional

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QDialog, QHeaderView, QLabel, QMainWindow, QMenu, QMessageBox, QPushButton, QSizePolicy,
)

from ..communications.device_state import CmsState, PcsState, endpoint
from ..paths import DATA_DIR, DB_PATH
from ..task_manager import TaskManager
from ..operator_session import OperatorSession
from ..alarms.device_alarms import DeviceAlarms
from .ui_ems_hmi import Ui_MainWindow
from .hmi_widgets import Led
from .device_layout import DeviceLayout
from .layout_controller import LayoutController
from .point_view import BitEditor, DevicePoints, PointEditor
from ..core.point_table import BMS_FIELDS, validate as validate_points
from .trend_chart import DEFAULT_SECONDS
from .theme import (
    build_qss, current_theme, list_themes,
    set_current_theme,
)
from ..storage.db import (
    EmsDatabase, LEVEL_ALARM, LEVEL_ERROR, LEVEL_INFO, LEVEL_WARN,
    ROLE_VIEWER, User,
)
from .auth_ui import AdminAuthDialog, ChangePasswordDialog, LoginDialog, UserManageDialog
from .log_page import LogManagePage
from .cms_page import refresh_cms
from .strategy_page import StrategyPage
from .io_page import init_io, refresh_io
from .overview_page import AcquisitionOverview, refresh_status
from .table_cells import set_cell, set_indicator
from .pcs_monitor import PcsMonitor
from ..alarms.alarm_popup import AlarmPopupDialog, AlarmRecord
from ..alarms.alarm_notifications import AlarmNotificationCenter
from ..communications.bms_config import BmsConfig
from ..communications.cms_config import CmsConfig
from ..communications.pcs_config import PcsConfig, port_conflict
from ..communications.pcs_worker import PcsPollResult
from ..communications.cms_worker import CmsPollResult
from ..communications.polling import ProbeResult
from .settings_page import SettingsPage
from ..core.ems_core import EmsCore
from protocols.cms_modbus import REG_START as CMS_START, WARN_BITS, ALARM_BITS, CmsData
from protocols.pcs_modbus import REGISTERS_BY_ADDRESS, STATUS_STARTS, PcsData
#----------------- 全局常量 -----------------
# 顺序对应 stack 的页索引。保留原八页索引，系统配置追加在日志页后。
PAGE_NAMES = ["总览", "PCS", "BMS", "CMS", "液冷消防", "通信状态", "离线策略", "日志管理", "系统配置"]

def _t():
    """按刷新时的活动主题取色，使现有控件能响应主题切换。"""
    return current_theme()


QSS = build_qss(current_theme())


class HmiWindow(QMainWindow):
    """管理监控页面、系统配置和登录会话，在 Qt 主线程汇总设备采集结果。"""
    def __init__(
        self,
        core: EmsCore | None = None,
        db: EmsDatabase | None = None,
        current_user: Optional[User] = None,
    ):
        """先恢复配置和权限，再绑定采集线程及刷新定时器。调用方可传入独立的控制核心和数据库。"""
        super().__init__()
        self.db = db or EmsDatabase(DB_PATH)
        # 外部传入的数据库可由多个窗口共享，本窗口只负责等待写入完成。
        self._owns_db = db is None
        self.core = core or EmsCore()
        self.core.log_callback = self._on_core_log
        self.session = OperatorSession(self.db, self.core, current_user)

        self.w = {}
        self.nav_buttons = []
        self.bms_config = BmsConfig.load(self.db)
        self.cms_config = CmsConfig.load(self.db)
        self.pcs_config = PcsConfig.load(self.db)
        # 旧配置可能让两个主站占用同一端口。仅暂停本次 PCS 采集，不覆盖已保存的配置。
        conflict = port_conflict(self.cms_config, self.pcs_config)
        if conflict:
            self.pcs_config = replace(self.pcs_config, collecting=False)
        self._closing = False
        self._station_frames = {"PCS": {}, "CMS": {}, "BMS": {}}
        self._probe_config: CmsConfig | PcsConfig | None = None
        self._cms_dirty = True
        self.cms = CmsState()
        self._pcs_dirty = True
        self.pcs = PcsState()
        self.alarm_popup: Optional[AlarmPopupDialog] = None
        self._exit_authorized = False
        # 通信中断和设备故障分别跟踪，通信恢复本身不能证明所有故障都已解除。
        self.device_alarms = DeviceAlarms()

        self.setWindowTitle("储能柜EMS  —  台区储能频率响应系统")
        self._load_ui()
        self.strategy_page = StrategyPage(self, self.w, self.session, restore=core is None)
        for key in ("ioFaultBox", "g_io_di", "g_io_do", "stSource", "st_csv"):
            self.w[key].hide()
            self.w[key].setEnabled(False)
        self.w["navBtn5"].setText("通信状态")
        self.w["navBtn5"].setToolTip("串口采集状态（Ctrl+6）")
        self.w["navBtn6"].setText("离线策略")
        self.w["navBtn6"].setToolTip("编辑本地参数和计划，不下发设备")
        self._bind_events()
        self._apply_permissions()
        self._apply_theme(current_theme().key, persist=False)

        # 先建任务，再接信号，最后启动。这样即使设备马上返回第一帧，也已有接收方。
        self.tasks = TaskManager(
            self, self.core, self.cms_config, self.pcs_config,
            cms_stations=self.point_views["CMS"].stations,
            pcs_stations=self.point_views["PCS"].stations,
        )
        self.cms_worker = self.tasks.cms_worker
        self.pcs_worker = self.tasks.pcs_worker
        self.timer = self.tasks.timer
        self.cms_worker.polled.connect(self._on_cms_polled)
        self.cms_worker.probe_result.connect(self._on_probe_result)
        self.cms_worker.station_polled.connect(self._on_cms_station)
        self.pcs_worker.polled.connect(self._on_pcs_polled)
        self.pcs_worker.probe_result.connect(self._on_probe_result)
        self.pcs_worker.station_polled.connect(self._on_pcs_station)
        self.tasks.sample_ready.connect(self._refresh)
        self.tasks.start_all()
        self.core.log("系统启动：串口只读监测")
        if conflict:
            self.core.log(
                f"CMS 和 PCS 配置了同一串口 {self.pcs_config.port}，本次启动暂停 PCS 采集，请更换串口。",
                level=LEVEL_WARN, source="PCS",
            )
        self._refresh()

    def _on_core_log(self, msg: str, level: str, source: str) -> None:
        """保存系统事件，根据等级推送告警，并将 EMS 恢复事件匹配到原告警。"""
        self.db.add_system_log(msg, level=level, source=source)
        if self.alarm_popup is None:
            return
        if level in (LEVEL_ALARM, LEVEL_WARN, LEVEL_ERROR):
            # 括号内的实时测量值或驱动错误会变化，告警恢复使用括号前的稳定部分匹配。
            key = f"{source}:{msg.split('（', 1)[0]}"
            self.alarm_popup.push_alert(level, source, msg, key=key)
        elif source == "EMS" and msg.startswith("告警恢复："):
            self.alarm_popup.mark_cleared(f"EMS:触发告警：{msg.split('：', 1)[1]}")

    @property
    def current_user(self) -> User | None:
        return self.session.user

    @current_user.setter
    def current_user(self, user: User | None) -> None:
        self.session.user = user

    def _require_admin(self, action: str, target: str) -> bool:
        """检查通信配置和连接测试权限，拒绝时保留操作记录并提示原因。"""
        if self.session.is_admin():
            return True
        self.session.log("系统配置", action, target, "仅管理员可更改或测试串口配置", result="拒绝")
        self.settings_page.show_status("仅管理员可更改或测试串口配置。", "error")
        return False

    # ---------------- 组装主窗口 ----------------
    def _load_ui(self):
        """实例化 Designer 生成的主界面，挂载日志页、PCS 监测、告警和账号等动态控件。"""
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        # 用属性名收集控件引用（与原 self.w[...] 访问方式一致）
        # 注意：事件绑定通过控件名查找实例。修改 Designer 的 objectName 后要同步检查 self.w 的引用。
        for name in dir(self.ui):
            if name.startswith("_"):
                continue
            self.w[name] = getattr(self.ui, name)

        # 清除 .ui 里硬编码的顶栏/底栏内联样式，使全局主题 QSS 生效
        for name, widget in self.w.items():
            if name.startswith("page") and name.endswith("_title"):
                widget.hide()
        self._sync_bms_mode()
        self.w["header"].setStyleSheet("")
        self.w["footer"].setStyleSheet("")
        self.w["subtitle"].hide()
        self.w["status"].setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.w["status"].setTextFormat(Qt.TextFormat.PlainText)

        # .ui 保存表头、行数和默认列宽，运行时再按各列内容设置具体宽度。
        widths = {
            "pcs_table": [200, 120, 70], "pcs_fault": [180, 85, 180, 85],
            "bms_table": [190, 100, 60], "bms_state": [140, 80],
            "bms_fault": [160, 60, 60, 60],
            "cms_data1": [170, 80, 55], "cms_data2": [170, 80, 55],
            "cms_warn": [42, 300, 46, 42, 300, 46],
            "cms_alarm": [42, 300, 46, 42, 300, 46],
            "cool_fire": [170, 150], "cool_run": [170, 90, 60],
            "cool_set": [140, 150], "cool_alarm": [170, 60],
            "io_comm": [220, 70], "io_di": [240, 70], "io_do": [250, 70],
            "st_plan": [170, 90, 170, 90, 170, 90],
        }
        for tname, cols in widths.items():
            t = self.w.get(tname)
            if t is None:
                continue
            for i, wd in enumerate(cols):
                t.setColumnWidth(i, wd)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        for tname in ("cms_data1", "cms_data2"):
            self.w[tname].horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for tname in ("cms_warn", "cms_alarm"):
            header = self.w[tname].horizontalHeader()
            for column in (0, 3):
                self.w[tname].hideColumn(column)
            for column in (2, 5):
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
                header.resizeSection(column, header.fontMetrics().horizontalAdvance("传感器故障") + 32)
            for column in (1, 4):
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)

        self.w["ovLeft"].setEnabled(False)
        self.w["ovLeft"].hide()
        self.overview = AcquisitionOverview(self.w["wiring_diagram"], self.w["trend_chart"])
        self.w["ov_body"].insertWidget(0, self.overview)
        self.w["ovRight_gl"].setRowStretch(0, 5)
        self.w["ovRight_gl"].setRowStretch(1, 4)
        self.w["stack"].setCurrentIndex(0)
        self.pcs_monitor = PcsMonitor(self.w["pagePCS"])
        self.w["pagePCS_vl"].insertWidget(1, self.pcs_monitor, 1)
        self._init_pcs_monitor()
        for name, columns in (("pcs_table", (0, 1)), ("pcs_fault", (0, 2))):
            header = self.w[name].horizontalHeader()
            for column in columns:
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)

        self.point_views = {}
        for device in ("PCS", "BMS", "CMS"):
            view = DevicePoints(device, self.w, self.db.get_setting(f"points.{device}"),
                                self.db.get_setting(f"points.{device}.columns"))
            view.display_button.clicked.connect(lambda checked=False, name=device: self._edit_points(device=name))
            self.point_views[device] = view

        # 将运行状态并入工具栏，数据表使用原右侧说明栏的空间。
        cms_header = self.point_views["CMS"].header
        cms_header.insertWidget(0, QLabel("系统运行状态"))
        cms_header.insertWidget(1, self.ui.cms_state)
        for widget in (self.ui.cmsStateBox, self.ui.cms_fault, self.ui.cmsProtocol, self.ui.cms_comm):
            widget.hide()

        # 第 8 页：日志管理（动态挂载，保持 ui/ems_hmi.ui 与 Qt Designer 兼容）
        self.log_page = LogManagePage(
            db=self.db,
            get_user=lambda: self.current_user,
            default_export_dir=DATA_DIR,
            parent=self.w["stack"],
        )
        self.w["stack"].addWidget(self.log_page)

        nav7 = QPushButton("日志管理", self.w["header"])
        nav7.setObjectName("navBtn7")
        nav7.setCheckable(True)
        nav7.setShortcut("Ctrl+8")
        # 插入到 navBtn6 之后、伸缩空白之前
        hl = self.w["header_hl"]
        idx_nav6 = hl.indexOf(self.w["navBtn6"])
        hl.insertWidget(idx_nav6 + 1, nav7)
        self.w["navBtn7"] = nav7

        self.settings_page = SettingsPage(
            point_views=self.point_views,
            get_users=self.db.list_users,
            get_config=lambda: self.cms_config,
            get_pcs_config=lambda: self.pcs_config,
            get_bms_config=lambda: self.bms_config,
            parent=self.w["stack"],
        )
        self.w["stack"].addWidget(self.settings_page)
        self.layout_controller = LayoutController(self)
        for view in self.point_views.values():
            view.designer = DeviceLayout(self, view)
            view.table.cellDoubleClicked.connect(
                lambda row, col, v=view: self._edit_bit_definition(v, v.displayed[row].key))
            for label in view.bit_labels:
                label.edit_requested.connect(
                    lambda bit, v=view: self._edit_bit_definition(v, v.displayed[v.table.currentRow()].key, bit)
                    if v.table.currentRow() >= 0 else None)
        self.settings_page.point_page.table.cellDoubleClicked.connect(self._edit_settings_bits)
        self.pcs_monitor.words.cellDoubleClicked.connect(self._edit_pcs_bits)
        for offset, name in ((17, "cms_warn"), (18, "cms_alarm")):
            self.w[name].cellDoubleClicked.connect(
                lambda row, col, n=offset: self._edit_bit_definition(
                    self.point_views["CMS"], ("4x", CMS_START + n), row + (8 if col >= 3 else 0)))
        self.settings_page.point_page.design.clicked.connect(self._design_dashboard)
        self.settings_page.point_page.edit.clicked.connect(lambda: self._edit_points())
        self.settings_page.point_page.import_button.clicked.connect(lambda: self._edit_points(True))
        self.settings_page.bms_apply_requested.connect(self._on_bms_settings_applied)
        self.settings_page.manage_btn.clicked.connect(self._on_manage_users)
        self.settings_page.password_btn.clicked.connect(self._on_change_password)
        self.settings_page.switch_btn.clicked.connect(self._on_switch_user)
        self.settings_page.theme_requested.connect(self._apply_theme)
        chart = self.w["trend_chart"]
        try:
            seconds = int(self.db.get_setting("trend.seconds", str(DEFAULT_SECONDS)))
        except ValueError:
            seconds = DEFAULT_SECONDS
        chart.set_window(seconds, self.db.get_setting("trend.locked") == "1")
        self.settings_page.trend_locked.setChecked(chart.locked)
        self.settings_page.trend_seconds.setValue(chart.window_seconds)
        self.settings_page.trend_apply.clicked.connect(self._save_trend_window)
        self.settings_page.apply_requested.connect(self._on_cms_settings_applied)
        self.settings_page.test_requested.connect(self._on_cms_test_requested)
        self.settings_page.pcs_apply_requested.connect(self._on_pcs_settings_applied)
        self.settings_page.pcs_test_requested.connect(self._on_pcs_test_requested)
        self.settings_page.cms_disconnect_requested.connect(self._on_cms_disconnect_requested)
        self.settings_page.pcs_disconnect_requested.connect(self._on_pcs_disconnect_requested)

        nav8 = QPushButton("系统配置", self.w["header"])
        nav8.setObjectName("navBtn8")
        nav8.setCheckable(True)
        nav8.setShortcut("Ctrl+9")
        nav8.setToolTip("串口配置、用户管理、主题配置、运行趋势与点表配置（Ctrl+9）")
        hl.insertWidget(hl.indexOf(nav7) + 1, nav8)
        self.w["navBtn8"] = nav8

        # 顶栏右侧用户信息与账号操作菜单
        self.user_btn = QPushButton("", self.w["header"])
        self.user_btn.setObjectName("userBtn")
        self.user_menu = QMenu(self)
        self.act_user_info = QAction("", self)
        self.act_user_info.setEnabled(False)
        self.act_fullscreen = QAction("退出全屏 (F11)", self)
        self.act_logout = QAction("退出登录", self)
        self.act_exit = QAction("退出系统", self)
        self.user_menu.addAction(self.act_user_info)
        self.user_menu.addSeparator()
        self.user_menu.addAction(self.act_fullscreen)
        self.user_menu.addAction(self.act_logout)
        self.user_menu.addAction(self.act_exit)
        self.user_btn.setMenu(self.user_menu)
        hl.addWidget(self.user_btn)

        # F11 快捷键切换全屏/窗口
        self._sc_fullscreen = QShortcut(QKeySequence("F11"), self)
        self._sc_fullscreen.activated.connect(self._toggle_fullscreen)

        # 导航按钮
        self.nav_buttons = [self.w[f"navBtn{i}"] for i in range(len(PAGE_NAMES))]

        # 告警通知与按需打开的告警处理中心。
        self.alarm_popup = AlarmPopupDialog(parent=self)
        self.alarm_notifications = AlarmNotificationCenter(self)
        self.alarm_popup.notification_requested.connect(self.alarm_notifications.notify)
        self.alarm_popup.records_changed.connect(self.alarm_notifications.refresh_states)
        self.alarm_notifications.details_requested.connect(self.alarm_popup.open_record)
        enabled = self.db.get_setting("alarm.cards", "1") != "0"
        self.alarm_notifications.set_enabled(enabled)
        for check in (self.settings_page.notification_check, self.alarm_popup.chk_auto_popup):
            check.setChecked(enabled)
            check.toggled.connect(self._save_notification_cards)
        self.alarm_popup.acknowledged.connect(self._on_alarms_acked)
        self.alarm_popup.btn_reset.hide()
        self.alarm_popup.view_logs_requested.connect(self._on_alarm_view_logs)
        self.alarm_popup.badge_changed.connect(self._update_alarm_badge)

        self.alarm_btn = QPushButton("告警处理: 0", self.w["footer"])
        self.alarm_btn.setObjectName("alarmBtn")
        self.alarm_btn.setFixedHeight(26)
        self.alarm_btn.clicked.connect(self.alarm_popup.open_dialog)
        footer = self.w["footer_hl"]
        footer.insertWidget(footer.indexOf(self.w["clock"]), self.alarm_btn)
        footer.setStretch(0, 1)
        self._update_alarm_badge(0, False)

    def resizeEvent(self, event):
        """窄屏时隐藏副标题，为导航和账号菜单留足空间。"""
        super().resizeEvent(event)
        self.w["subtitle"].setVisible(self.width() >= 1550)

    def _init_tables(self):
        """初始化静态表项和计划值。切换主题时也会调用，必须使用当前计划而非初始值。"""
        for device in ("PCS", "BMS"):
            self.point_views[device].designer.render_status()

        for row in range(8):
            for column, bit in ((0, row), (3, row + 8)):
                set_cell(self.w["cms_warn"], row, column, f"BIT{bit}")
                set_cell(self.w["cms_warn"], row, column + 1, WARN_BITS[bit])
                set_indicator(self.w["cms_warn"], row, column + 2, None, "未知")
                set_cell(self.w["cms_alarm"], row, column, f"BIT{bit}")
                set_cell(self.w["cms_alarm"], row, column + 1, ALARM_BITS[bit])
                set_indicator(self.w["cms_alarm"], row, column + 2, None, "未知")

        init_io(self.w)
        self.strategy_page.rebuild_table()

    # ---------------- 事件绑定 ----------------
    def _bind_events(self):
        """连接主界面信号和槽函数。初始化期间只执行一次，避免一次点击重复触发操作。"""
        for i, b in enumerate(self.nav_buttons):
            if i == 4:  # 液冷尚无采集协议
                b.hide()
                b.setEnabled(False)
                continue
            # 点击信号自带 checked，页面索引用另一个默认参数固定，避免循环结束后都跳到最后一页。
            b.clicked.connect(lambda checked=False, idx=i: self._goto(idx))

        self.w["cms_btn"].clicked.connect(self._on_cms_collect)

        # 用户账号菜单
        self.act_fullscreen.triggered.connect(self._toggle_fullscreen)
        self.act_logout.triggered.connect(self._on_logout)
        self.act_exit.triggered.connect(self._on_exit)

    def _apply_permissions(self) -> None:
        """登录身份变化时同步各页面、菜单和已创建对话框的操作权限。"""
        u = self.current_user
        can_ctrl = self.session.can_control()

        self.w["cms_btn"].setEnabled(can_ctrl)
        self._sync_cms_controls()
        self.settings_page.set_user(u)
        self.strategy_page.apply_permissions()

        self.log_page.apply_role(u.role if u else ROLE_VIEWER)
        if self.alarm_popup is not None:
            self.alarm_popup.set_can_control(can_ctrl)

        if u is not None:
            tag = "" if can_ctrl else " [只读]"
            self.user_btn.setText(f"用户：{u.display_name} ({u.role_label}){tag}")
            self.act_user_info.setText(f"账号：{u.username}  |  角色：{u.role_label}")
        else:
            self.user_btn.setText("用户：未登录")
            self.act_user_info.setText("当前未登录")

    def _on_change_password(self) -> None:
        """打开当前账号的改密窗口，返回日志页时同步刷新审计结果。"""
        if self.current_user is None:
            return
        dlg = ChangePasswordDialog(self.db, self.current_user, parent=self)
        dlg.exec()
        if self.w["stack"].currentWidget() is self.log_page:
            self.log_page.refresh()

    def _on_manage_users(self) -> None:
        """由管理员维护用户。关闭对话框后重新读取当前用户，立即应用可能变化的权限。"""
        self.strategy_page.flush_pending()
        if self.current_user is None or not self.session.is_admin():
            self.session.log("用户管理", "打开用户管理", "", "非管理员无权访问", result="拒绝")
            return
        if not self.layout_controller.request_exit():
            return
        dlg = UserManageDialog(self.db, self.current_user, parent=self)
        dlg.exec()
        # 刷新当前用户资料（如管理员修改了自己的显示名或角色）
        refreshed = self.db.get_user(self.current_user.username)
        if refreshed is not None:
            self.current_user = refreshed
            self._apply_permissions()
        if self.w["stack"].currentWidget() is self.log_page:
            self.log_page.refresh()

    def _on_switch_user(self) -> None:
        """验证新账号后再替换当前会话，取消切换时保持原登录状态。"""
        self.strategy_page.flush_pending()
        prev = self.current_user
        dlg = LoginDialog(self.db, switch_mode=True, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.user is not None:
            if not self.layout_controller.request_exit():
                return
            if prev is not None and prev.username != dlg.user.username:
                self.db.add_operation_log(
                    prev.username, prev.role, "认证", "切换登出", prev.username,
                    f"切换为新账号 {dlg.user.username}（{dlg.user.role_label}）", "成功",
                )
            self.current_user = dlg.user
            self._apply_permissions()
            self.core.log(
                f"当前操作员切换为：{dlg.user.display_name}（{dlg.user.username} / {dlg.user.role_label}）",
                level=LEVEL_INFO, source="AUTH",
            )
            if self.w["stack"].currentWidget() is self.log_page:
                self.log_page.refresh()

    def _save_notification_cards(self, enabled: bool) -> None:
        if self.alarm_popup is None:
            return
        try:
            self.db.set_setting("alarm.cards", "1" if enabled else "0")
        except sqlite3.Error as exc:
            enabled = not enabled
            self.settings_page.show_status(f"通知弹窗设置保存失败：{exc}", "error")
        else:
            self.settings_page.show_status("已开启通知卡片。" if enabled else "已关闭通知卡片。", "ok")
        for check in (self.settings_page.notification_check, self.alarm_popup.chk_auto_popup):
            with QSignalBlocker(check):
                check.setChecked(enabled)
        self.alarm_notifications.set_enabled(enabled)

    def _save_trend_window(self):
        seconds = self.settings_page.trend_seconds.value()
        locked = self.settings_page.trend_locked.isChecked()
        try:
            self.db.set_settings({"trend.seconds": str(seconds), "trend.locked": "1" if locked else "0"})
        except sqlite3.Error as exc:
            self.settings_page.show_status(f"趋势时长保存失败：{exc}", "error")
            return
        self.w["trend_chart"].set_window(seconds, locked)
        self.settings_page.show_status(f"总览运行趋势已设置为最近 {seconds} 秒。", "ok")

    def _apply_theme(self, theme_key: str, persist: bool = True) -> None:
        """应用全局样式并更新静态表格、告警和自绘控件。启动恢复时不重复写设置或日志。"""
        prev = current_theme()
        if not any(theme.key == theme_key for theme in list_themes()):
            return
        if persist and prev.key != theme_key:
            try:
                self.db.set_setting("theme", theme_key)
            except sqlite3.Error as exc:
                self.settings_page.apply_theme()
                message = f"主题保存失败：{exc}"
                self.settings_page.show_status(message, "error")
                self.core.log(message, level=LEVEL_WARN)
                return
        th = set_current_theme(theme_key)
        qss = build_qss(th)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            if app.styleSheet() != qss:
                # 重建全局样式，避免 Qt 在重新应用样式时访问已销毁窗口的控件。
                if app.styleSheet():
                    app.setStyleSheet("")
                app.setStyleSheet(qss)
        else:
            self.setStyleSheet(qss)

        # 刷新静态表格、计划高亮、告警角标与自定义绘图控件
        self._init_tables()
        self._pcs_dirty = self._cms_dirty = True
        if self.alarm_popup is not None:
            self.alarm_popup.apply_theme()
            self._update_alarm_badge(
                self.alarm_popup.unacked_count, self.alarm_popup.has_unacked_alarm
            )
        self.log_page.apply_theme()
        self.settings_page.apply_theme()
        self.w["centralwidget"].update()
        self.w["wiring_diagram"].update()
        self.w["trend_chart"].apply_theme()
        for w in self.findChildren(Led):
            w.update()

        if persist and prev.key != th.key:
            self.settings_page.show_status(f"主题已应用：{th.name}", "ok")
            self.session.log("系统设置", "切换界面主题", th.name, f"{prev.name} -> {th.name}")
            self.core.log(f"界面主题切换为：{th.name}", level=LEVEL_INFO, source="SYSTEM")

    def _update_alarm_badge(self, unacked: int, has_alarm: bool) -> None:
        """区分无未确认项、仅有警告和存在严重告警三种角标状态。"""
        th = _t()
        if unacked == 0:
            self.alarm_btn.setText("告警处理: 0")
            self.alarm_btn.setStyleSheet(
                f"QPushButton{{background:{th.panel_alt};border:1px solid {th.border};color:{th.green};padding:2px 10px;font-size:12px;}}"
                f"QPushButton:hover{{background:{th.btn_hover};}}"
            )
        elif has_alarm:
            self.alarm_btn.setText(f"⚠ 未确认告警: {unacked}")
            self.alarm_btn.setStyleSheet(
                f"QPushButton{{background:{th.danger_bg};border:1px solid {th.danger_border};color:{th.danger_text};font-weight:bold;padding:2px 10px;font-size:12px;}}"
                f"QPushButton:hover{{background:{th.danger_hover};}}"
            )
        else:
            self.alarm_btn.setText(f"⚠ 未确认警告: {unacked}")
            self.alarm_btn.setStyleSheet(
                f"QPushButton{{background:{th.banner_warn_bg};border:1px solid {th.yellow};color:{th.yellow};font-weight:bold;padding:2px 10px;font-size:12px;}}"
                f"QPushButton:hover{{background:{th.btn_hover};}}"
            )

    def _on_alarms_acked(self, records: list[AlarmRecord]) -> None:
        """记录人工确认的总数和前五条摘要，避免大批量确认产生过长的审计消息。"""
        summary = "；".join(f"[{r.source}]{r.message}" for r in records[:5])
        if len(records) > 5:
            summary += f" 等共 {len(records)} 条"
        self.session.log("告警处理", "确认告警", f"{len(records)} 条", summary, "成功")
        self.core.log(f"操作员已确认 {len(records)} 条告警/警告", level=LEVEL_INFO, source="EMS")

    def _on_alarm_view_logs(self, level: str) -> None:
        """跳转到动态添加的日志页，预选系统日志和指定级别。"""
        self._goto(self.w["stack"].indexOf(self.log_page))
        self.log_page.show_system_logs(level)

    def _toggle_fullscreen(self) -> None:
        """在全屏和普通窗口间切换，保持菜单中的下一步动作与窗口状态一致。"""
        if self.isFullScreen():
            self.showNormal()
            self.act_fullscreen.setText("进入全屏 (F11)")
        else:
            self.showFullScreen()
            self.act_fullscreen.setText("退出全屏 (F11)")

    def _on_exit(self) -> None:
        """管理员直接确认退出，其他账号需管理员授权，验证通过后再走统一关闭流程。"""
        if self.current_user is not None and not self.current_user.is_admin:
            dlg = AdminAuthDialog(self.db, self.current_user, parent=self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            self._exit_authorized = True
            self.close()
            return

        ans = QMessageBox.question(
            self,
            "确认退出",
            "确定要退出储能柜 EMS 监控系统吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self._exit_authorized = True
            self.close()

    def _on_logout(self) -> None:
        """注销时先撤销旧会话。若取消重新登录且退出未获授权，继续要求登录。"""
        self.strategy_page.flush_pending()
        # 先结算旧账号待写的变更，再隐藏主窗口并撤销权限。登录对话框运行时 Qt 仍会处理定时器。
        if not self.layout_controller.request_exit():
            return
        was_full = self.isFullScreen()
        previous = self.current_user
        if previous is not None:
            self.session.log("认证", "退出登录", previous.username, f"{previous.display_name} 主动退出登录")
            self.core.log(f"用户 {previous.username} 退出登录", source="AUTH")
        if self.alarm_popup is not None:
            self.alarm_popup.hide()
        self.hide()
        self.current_user = None
        self._apply_permissions()

        # 真正退出登录后不能通过取消验证返回原账号。切换用户仍可取消。
        while not self._closing:
            dlg = LoginDialog(self.db)
            if dlg.exec() == QDialog.DialogCode.Accepted and dlg.user is not None:
                self.current_user = dlg.user
                self._apply_permissions()
                if was_full:
                    self.showFullScreen()
                else:
                    self.show()
                if self.w["stack"].currentWidget() is self.log_page:
                    self.log_page.refresh()
                return
            if previous is not None and not previous.is_admin:
                auth = AdminAuthDialog(self.db, previous)
                if auth.exec() != QDialog.DialogCode.Accepted:
                    continue
            self._exit_authorized = True
            self.close()
            QApplication.quit()
            return

    def _goto(self, index):
        """按堆叠页索引导航。日志页面在进入时重新查询，避免每个刷新周期都读数据库。"""
        stack = self.w["stack"]
        changed = stack.currentIndex() != index
        stack.setCurrentIndex(index)
        for i, button in enumerate(self.nav_buttons):
            button.setChecked(i == index)
        if stack.currentWidget() is self.log_page:
            self.log_page.refresh()
        elif changed and stack.currentWidget() is self.settings_page:
            self.settings_page.trend_seconds.setValue(self.w["trend_chart"].window_seconds)
            self.settings_page.trend_locked.setChecked(self.w["trend_chart"].locked)
            self.settings_page.refresh()
            errors = [
                f"{name} · {error}" for name, error in
                (("CMS", self.cms.error), ("PCS", self.pcs.error)) if error
            ]
            if errors and self._probe_config is None:
                self.settings_page.show_status("    ".join(errors), "error")

    def _design_dashboard(self):
        page = self.settings_page.point_page
        if not self.session.is_admin() or not page.edit_mode.isChecked():
            return
        view = self.point_views[page.device.currentText()]
        view.toggle.setChecked(False)
        self._goto(("PCS", "BMS", "CMS").index(view.device) + 1)

    def _edit_settings_bits(self, row, column):
        view = self.point_views[self.settings_page.point_page.device.currentText()]
        self._edit_bit_definition(view, view.points[row].key)

    def _edit_pcs_bits(self, row, column):
        if column > 0 and row >= 0:
            key = ("3x", STATUS_STARTS[column - 1] + row)
            self._edit_bit_definition(self.point_views["PCS"], key)

    def _edit_bit_definition(self, view, key, bit=0):
        if not self.session.is_admin() or not self.layout_controller.session.editing:
            return
        source = view.canvas.sources.get(key)
        if not source:
            QMessageBox.information(self, "位解析", "当前点表缺少此寄存器，请先在点表中添加。")
            return
        point = source[0]
        if point.words != 1 or point.scale != 1:
            QMessageBox.information(self, "位解析", "位解析需要倍率为 1 的 16 位整数。")
            return
        editor = BitEditor(point, view.device, self, view.points, direct=True)
        editor.table.setCurrentCell(bit, 2)
        try:
            if editor.exec() != QDialog.DialogCode.Accepted:
                return
            if not self.session.is_admin() or not self.layout_controller.session.editing:
                return
            changed = replace(point, bits=editor.bits, bit_sources=editor.bit_sources)
            points = [changed if p.key == key else p for p in view.points]
            if self._save_points(view, points, view.columns, keep_selection=key):
                self._refresh()
        finally:
            editor.deleteLater()

    def _edit_points(self, import_file=False, device=None, bit_key=None):
        page = self.settings_page.point_page
        if not self.session.is_admin() or not page.edit_mode.isChecked():
            return
        view = self.point_views[device or page.device.currentText()]
        display_only = device and bit_key is None
        editor = PointEditor(view.device, view.points, self, display_columns=view.columns if display_only else None)
        try:
            if bit_key:
                row = next(i for i, p in enumerate(view.points) if p.key == bit_key)
                editor.table.setCurrentCell(row, 2)
                QTimer.singleShot(0, editor.edit_bits)
            if import_file:
                QTimer.singleShot(0, editor.load_csv)
            if editor.exec() != QDialog.DialogCode.Accepted or not self.session.is_admin() or not page.edit_mode.isChecked():
                return
            points = editor.result_points
            columns = ([name for name, check in editor.column_checks.items() if check.isChecked()]
                       if display_only else view.columns)
            self._save_points(view, points, columns)
        finally:
            editor.deleteLater()

    def _save_points(self, view, points, columns, *, keep_selection=None):
        page = self.settings_page.point_page
        try:
            validate_points(points)
            self.db.set_settings({f"points.{view.device}": view.serialize(points),
                                  f"points.{view.device}.columns": ",".join(columns)})
        except (ValueError, sqlite3.Error) as exc:
            QMessageBox.warning(self, "保存失败", f"点表未更改：{exc}")
            return False
        view.set_columns(columns)
        old_stations = view.stations
        view.show_points(points, keep_selection=keep_selection)
        if old_stations != view.stations:
            self._station_frames[view.device].clear()
            if view.device == "PCS":
                self.pcs_worker.configure(self.pcs_config, stations=view.stations)
            elif view.device == "CMS":
                self.cms_worker.configure(self.cms_config, stations=view.stations)
        if keep_selection is None:
            config = self.layout_controller.session.snapshot(view.device)
            issues = list(config.invalid_bindings(view.canvas.sources))
            if issues:
                QMessageBox.warning(self, "点表已保存", f"{view.device} 有 {len(issues)} 处绑定失效：\n"
                                    + "\n".join(issues[:10]) + ("\n…" if len(issues) > 10 else ""))
        self._pcs_dirty = self._cms_dirty = True
        view.invalid = False
        if keep_selection is None:
            view.toggle.setChecked(False)
        page.device.setCurrentText(view.device)
        page.refresh()
        page.count.setText(f"已保存 · 共 {len(points)} 项，显示 {len(view.displayed)} 项")
        self.session.log("点表管理", "保存显示点表", view.device,
                     f"共 {len(points)} 项，显示 {len(view.displayed)} 项")
        return True

    def _sync_bms_mode(self) -> None:
        """没有 BMS 协议时，关闭模拟显示后不能把示例值当作设备读数。"""
        self.w["bmsRun"].setTitle("BMS · 未接入采集")
        for name in ("bmsState", "bmsFault", "bmsBatState", "g_bms_soc", "g_bms_soh"):
            self.w[name].hide()
        self.w["navBtn2"].setToolTip("BMS 尚未接入采集")

    def _on_bms_settings_applied(self, config: object) -> None:
        if not isinstance(config, BmsConfig) or not self._require_admin("保存BMS串口预设", "BMS"):
            return
        if error := config.validation_error():
            self.settings_page.show_status(error, "error")
            return
        try:
            config.save(self.db)
        except sqlite3.Error as exc:
            self.settings_page.show_status(f"BMS 预设保存失败：{exc}", "error")
            return
        self.bms_config = config
        self.settings_page.update_device_summary()
        detail = (f"{config.port}，{config.baudrate} bps，超时 {config.timeout_s:.1f}s，"
                  f"轮询 {config.interval_ms}ms")
        self.session.log("系统配置", "保存BMS串口预设", "BMS", detail)
        self.settings_page.show_status(f"BMS 预设已保存：{detail}。协议未接入，不启动采集。", "ok")

    def _init_pcs_monitor(self) -> None:
        self.w["pcsRun"].hide()
        for name in ("pcsFault", "pcsSet", "pcsRunSet"):
            self.w[name].hide()
            self.w[name].setEnabled(False)
        self.w["navBtn1"].setToolTip("PCS 串口只读监测 · 04H")

    def _on_tick(self):
        """手动推进完整周期，供单步调试使用。"""
        self.tasks.tick()

    def _on_cms_collect(self):
        """用系统配置中已生效的参数启停 CMS 采集。"""
        if not self.session.require_control("CMS", "启停CMS采集", "CMS采集"):
            return
        config = replace(self.cms_config, collecting=not self.cms_config.collecting)
        if not self._commit_cms_config(config):
            self._sync_cms_controls()
            return
        source = f"串口 {config.port}"
        action = "启动" if config.collecting else "停止"
        self.core.log(f"CMS 采集{action}（{source}）", source="CMS")
        self.session.log("CMS", action + "采集", "CMS采集", f"数据源：{source}")

    def _sync_cms_controls(self) -> None:
        """监测页只展示当前数据源，避免启停采集时意外改写端口。"""
        config = self.cms_config
        source = f"{config.port} / 站 {config.slave_id} / {config.baudrate} 8N1"
        label = self.w["cms_source"]
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setToolTip(source)
        label.setText("数据源：" + label.fontMetrics().elidedText(source, Qt.TextElideMode.ElideMiddle, 460))
        self.w["cms_btn"].setText("停止采集" if config.collecting else "开始采集")

    def _prepare_serial_config(self, config: CmsConfig | PcsConfig, *, test: bool = False) -> bool:
        """先检查端口占用，只有正式应用的配置才写入数据库。"""
        if isinstance(config, CmsConfig) and config.simulate:
            self.settings_page.show_status("请选择 CMS 实机串口。", "error")
            return False
        error = config.validation_error()
        # 即使表单没有勾选持续采集，真实连接测试也会占用串口。
        candidate = replace(config, collecting=True) if test else config
        cms = candidate if isinstance(candidate, CmsConfig) else self.cms_config
        pcs = candidate if isinstance(candidate, PcsConfig) else self.pcs_config
        if not error and port_conflict(cms, pcs):
            error = f"CMS 与 PCS 不能同时使用串口 {candidate.port}，请先停止另一设备采集或更换串口。"
        probe = self._probe_config
        if not error and probe is not None:
            if test:
                error = "正在测试串口，请等待测试结束。"
            elif ((isinstance(probe, CmsConfig) and port_conflict(probe, pcs))
                  or (isinstance(probe, PcsConfig) and port_conflict(cms, probe))):
                error = f"正在测试串口 {probe.port}，请等待测试结束后再启用采集。"
        # 只有持久化成功才允许调用方更换运行配置，避免界面显示与重启后配置不一致。
        if not error and not test:
            try:
                config.save(self.db)
            except sqlite3.Error as exc:
                error = f"串口配置保存失败：{exc}"
        if error:
            self.settings_page.show_status(error, "error")
            self.core.log(error, level=LEVEL_WARN, source="SYSTEM")
            return False
        return True

    def _commit_cms_config(self, config: CmsConfig) -> bool:
        """先校验并保存 CMS 配置，再通知工作线程，清空旧数据并立即更新显示。"""
        if not self._prepare_serial_config(config):
            return False
        self.cms_config = config
        self.settings_page.update_device_summary()
        self._station_frames["CMS"].clear()
        self.cms_worker.configure(config, stations=self.point_views["CMS"].stations)
        self._cms_dirty = True
        self.cms = CmsState()
        self._sync_cms_controls()
        self._refresh()
        return True

    def _on_cms_settings_applied(self, config: object) -> None:
        """接收管理员提交的 CMS 配置，应用成功后分别写入系统日志和操作日志。"""
        if not isinstance(config, CmsConfig) or not self._require_admin("保存CMS通信配置", "CMS"):
            return
        if not self._commit_cms_config(config):
            return
        source = f"真实串口 {config.port}"
        detail = (
            f"{source}，从站 {config.slave_id}，波特率 {config.baudrate}，超时 {config.timeout_s:.1f}s，"
            f"轮询 {config.interval_ms}ms，采集{'开启' if config.collecting else '停止'}"
        )
        self.core.log(f"CMS 配置已更新：{detail}", source="CMS")
        self.session.log("系统配置", "保存CMS通信配置", "CMS", detail)
        self.settings_page.show_status(f"CMS 配置已保存并应用：{detail}。", "ok")

    def _commit_pcs_config(self, config: PcsConfig) -> bool:
        """配置生效后清空上一次的 PCS 读数和计数，刷新只读监测页面。"""
        if not self._prepare_serial_config(config):
            return False
        self.pcs_config = config
        self.settings_page.update_device_summary()
        self._station_frames["PCS"].clear()
        self.pcs_worker.configure(config, stations=self.point_views["PCS"].stations)
        self._pcs_dirty = True
        self.pcs = PcsState()
        self.w["trend_chart"].clear_samples()
        self._refresh()
        return True

    def _on_pcs_settings_applied(self, config: object) -> None:
        """应用管理员提交的 PCS 连接参数，记录配置和采集状态。"""
        if not isinstance(config, PcsConfig) or not self._require_admin("保存PCS通信配置", "PCS"):
            return
        if not self._commit_pcs_config(config):
            return
        detail = (
            f"串口 {config.port}，{config.baudrate} bps / 8N1，从站 ID {config.slave_id}，"
            f"超时 {config.timeout_s:.1f}s，轮询 {config.interval_ms}ms，"
            f"采集{'开启' if config.collecting else '停止'}"
        )
        self.core.log(f"PCS 配置已更新：{detail}", source="PCS")
        self.session.log("系统配置", "保存PCS通信配置", "PCS", detail)
        self.settings_page.show_status(f"PCS 配置已保存：{detail}。", "ok")

    def _on_cms_disconnect_requested(self) -> None:
        if not self._require_admin("断开CMS连接", "CMS"):
            return
        if not self._commit_cms_config(replace(self.cms_config, collecting=False)):
            return
        self.settings_page.collecting_check.setChecked(False)
        self.core.log("CMS 停止采集请求已提交", source="CMS")
        self.session.log("系统配置", "断开CMS连接", "CMS", "已请求停止采集")
        self.settings_page.show_status("已请求停止 CMS 采集。配置已保留，重新启用采集并保存即可连接。", "ok")

    def _on_pcs_disconnect_requested(self) -> None:
        """只关闭 PCS 采集，保留端口和时间参数，实际端口由后台线程释放。"""
        if not self._require_admin("断开PCS连接", "PCS"):
            return
        config = replace(self.pcs_config, collecting=False)
        if not self._commit_pcs_config(config):
            return
        self.settings_page.pcs_collecting_check.setChecked(False)
        self.core.log("PCS 串口断开请求已提交", source="PCS")
        self.session.log("系统配置", "断开PCS连接", "PCS", f"已请求断开 {config.port}")
        self.settings_page.show_status(
            f"正在释放 {config.port}。配置已保留，重新启用采集并保存即可连接。", "ok",
        )

    def _on_cms_test_requested(self, config: object) -> None:
        """按表单中的 CMS 参数执行一次只读测试。"""
        if isinstance(config, CmsConfig) and self._begin_probe(config, "CMS"):
            self.cms_worker.probe(config)

    def _on_pcs_test_requested(self, config: object) -> None:
        """把本次 PCS 连接测试发给专属线程，不改变长期采集配置。"""
        if isinstance(config, PcsConfig) and self._begin_probe(config, "PCS"):
            self.pcs_worker.probe(config)

    def _begin_probe(self, config: CmsConfig | PcsConfig, device: str) -> bool:
        """校验测试权限和端口占用情况。两台设备共用测试结果区，同一时间只发起一次测试。"""
        if not self._require_admin(f"测试{device}连接", device):
            return False
        if not self._prepare_serial_config(config, test=True):
            return False
        self._probe_config = replace(config, collecting=True)
        self.settings_page.set_testing(True)
        self.settings_page.show_status(f"正在测试 {device} · {config.port} / 从站 {config.slave_id} / {config.baudrate} bps…", "warn")
        return True

    def _on_probe_result(self, result: ProbeResult) -> None:
        """恢复测试按钮，显示本次耗时或失败原因，不把测试数据当作连续采集结果。"""
        if self._closing or self._probe_config is None:
            return
        device = "CMS" if isinstance(self._probe_config, CmsConfig) else "PCS"
        station = self._probe_config.slave_id
        self._probe_config = None
        self.settings_page.set_testing(False)
        source = f"串口 {result.port} · 从站 {station}"
        if result.ok:
            self.settings_page.show_status(
                f"{device} 连接测试成功：{source}，耗时 {result.elapsed_ms} ms。", "ok",
            )
        else:
            self.settings_page.show_status(
                f"{device} 连接测试失败：{source}，{result.error or '无响应'}", "error",
            )

    def _on_pcs_station(self, revision, station, raw):
        if not self._closing and revision == self.pcs_worker.revision:
            self._station_frames["PCS"][station] = raw

    def _on_cms_station(self, revision, station, raw):
        if not self._closing and revision == self.cms_worker.revision:
            self._station_frames["CMS"][station] = raw

    # 点表里的“默认站”和“指定站”可以同时出现。比如默认站从 3 改为 4，
    # 未填站号的电压表应切到 4，明确写了 3 的电压表仍然只认 3 号站。
    def _display_channel(self, view, config, words, state):
        """默认站保留旧二元键，显式站号只匹配同一设备通道下的站帧。"""
        area, start = ("4x", CMS_START) if view.device == "CMS" else ("3x", 1)
        registers = {(area, i): word for i, word in enumerate(words, start)}
        frames = self._station_frames[view.device]
        for station in view.stations:
            raw = words if station == config.slave_id else frames.get(station)
            if raw:
                registers.update({(area, i, station): word for i, word in enumerate(raw, start)})
        view.display(registers, f"{state} · 默认站 {config.slave_id}")

    # 从这里追一帧 PCS 数据。accept 筛掉旧任务的响应，随后立即判断告警。
    # 表格显示则等下一次刷新，_pcs_dirty 表示有新内容待画。
    def _on_pcs_polled(self, result: PcsPollResult) -> None:
        if self._closing or not self.pcs.accept(result, self.pcs_config, self.pcs_worker.revision):
            return
        self._pcs_dirty = True
        data = self.pcs.data
        if data and data.comm_ok and len(data.raw) >= 67 and not self.pcs.error:
            self.w["trend_chart"].push(data.engineering_value(10), data.engineering_value(7))
        self._update_device_alarms("PCS", endpoint(self.pcs_config), self.pcs.data, self.pcs.error)

    def _on_cms_polled(self, result: CmsPollResult) -> None:
        if self._closing or not self.cms.accept(result, self.cms_config, self.cms_worker.revision):
            return
        self._cms_dirty = True
        self._update_device_alarms("CMS", endpoint(self.cms_config), self.cms.data, self.cms.error)

    def _update_device_alarms(
        self, source: str, port: str, data: CmsData | PcsData | None, error: str,
    ) -> None:
        """每个数据源独立做边沿检测。只有同一设备新的有效帧才能证实恢复。"""
        changes = self.device_alarms.update(source, port, data, error)
        if not changes:
            return
        popup = self.alarm_popup
        with popup.batch_updates(self.alarm_notifications.max_visible) if popup else nullcontext():
            for change in changes:
                self.core.log(change.message, level=change.level, source=source)
                if popup is not None and change.cleared:
                    popup.mark_cleared(f"{source}:{change.cleared}")

    @property
    def cms_data(self):
        return self.cms.data

    @cms_data.setter
    def cms_data(self, data):
        self.cms.data = data

    @property
    def pcs_data(self):
        return self.pcs.data

    @pcs_data.setter
    def pcs_data(self, data):
        self.pcs.data = data

    def _refresh_pcs_display(self):
        view = self.point_views["PCS"]
        data = self.pcs.data if self.pcs_config.collecting else None
        if view.original.isVisible():
            for row, address in enumerate((1, 2, 3, 4, 5, 6, 7, 8, 10)):
                reg = REGISTERS_BY_ADDRESS[address]
                value = f"{data.engineering_value(address):g}" if data else "—"
                for col, text in enumerate((reg.name, value, reg.unit)):
                    set_cell(self.w["pcs_table"], row, col, text, current_theme().muted if text == "—" else None)
        if view.original.isVisible() or view.isVisible():
            self._display_channel(view, self.pcs_config, data.raw if data else [],
                                  "串口在线" if data else "串口无数据")
        if self._pcs_dirty:
            self.pcs_monitor.display(
                self.pcs_config.port,
                data, self.pcs.error, self.pcs.stats, view.canvas.sources, collecting=self.pcs_config.collecting,
            )
            self._pcs_dirty = False

    def _refresh_cms_display(self):
        view = self.point_views["CMS"]
        if view.original.isVisible() or view.isVisible():
            raw = self.cms.data.raw if self.cms.data and self.cms_config.collecting else []
            source = "串口"
            self._display_channel(view, self.cms_config, raw, source + (" · 已采集" if raw else " · 无数据"))
        if self._cms_dirty:
            refresh_cms(self.w, self.cms_config, self.cms, self.point_views["CMS"].canvas.sources)
            self._cms_dirty = False

    # 排查“画面上怎么还是旧值”时，可以先在这里看 self.core、self.pcs.data 和 self.cms.data。
    # 这里的值已经正确，就沿对应的 refresh_* 找控件。值不对，再往上追采集或仿真。
    def _refresh(self):
        """将当前状态同步到各页面，不推进仿真、不写采样文件、不主动读串口。"""
        import time as _time
        self.w["clock"].setText(_time.strftime("%Y-%m-%d  %H:%M:%S"))

        channels = (
            ("PCS", self.pcs_config, self.pcs.error),
            ("CMS", self.cms_config, self.cms.error),
        )
        refresh_status(self.w["status"], self.db.write_error, channels, self.device_alarms)
        self.overview.display("PCS", self.pcs_config, self.pcs)
        self.overview.display("CMS", self.cms_config, self.cms)
        self._refresh_pcs_display()
        bms = self.point_views["BMS"]
        if bms.original.isVisible() or bms.isVisible():
            bms.display({}, "未接入 BMS 采集")
            for row, (name, unit) in enumerate(BMS_FIELDS):
                for col, text in enumerate((name, "—", unit)):
                    set_cell(self.w["bms_table"], row, col, text, current_theme().muted if text == "—" else None)
        self._refresh_cms_display()
        for view in self.point_views.values():
            if view.original.isVisible():
                view.designer.render()

        refresh_io(self.w, self.settings_page, self.pcs_config, self.pcs, self.cms_config, self.cms)
        self.strategy_page.refresh()

    def closeEvent(self, event):
        """处理系统窗口关闭请求，非管理员同样需要退出授权，取消后保持运行。"""
        if (
            not self._exit_authorized
            and self.current_user is not None
            and not self.current_user.is_admin
        ):
            dlg = AdminAuthDialog(self.db, self.current_user, parent=self)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                event.ignore()
                return
            self._exit_authorized = True

        if not self.layout_controller.request_exit():
            self._exit_authorized = False
            event.ignore()
            return
        self.shutdown()
        super().closeEvent(event)

    # 例如小王刚调完功率就切换到小李。等 600 ms 定时器自己到点，这笔操作就可能记错人。
    def shutdown(self) -> None:
        """窗口关闭或 Qt 主事件循环退出时，按依赖关系停止后台工作。"""
        # closeEvent 和 aboutToQuit 可能先后调用这里，第二次进入时不能重复写退出记录或关库。
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        self.strategy_page.flush_pending()
        if self.alarm_popup is not None:
            self.alarm_popup.hide()
        # 先停止产生新数据的线程，再等待导出及其审计记录完成，最后才能释放数据库。
        self.tasks.stop_all()
        self.log_page.finish_exports()
        if self.current_user is not None:
            self.session.log("认证", "关闭系统", self.current_user.username, "退出 EMS 监控界面")
        self.core.log_callback = None
        try:
            if self._owns_db:
                self.db.close()
            else:
                self.db.flush(timeout=None)
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "部分日志未能保存", f"请检查数据库和磁盘空间。\n{exc}")


def main():
    """兼容旧安装入口。"""
    from ..application import main as run
    return run()


if __name__ == "__main__":
    main()
