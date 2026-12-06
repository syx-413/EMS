# -*- coding: utf-8 -*-
"""储能柜 EMS 监控界面（Qt / PySide6）

界面布局由 ui/ems_hmi.ui 定义（可用 Qt Designer 可视化编辑），经 pyside6-uic
生成 app/ui_ems_hmi.py。本文件只负责：
  1. 实例化界面类（含自定义提升控件 Led / DualTrendChart）
  2. 把控件与事件绑定
  3. 定时刷新数据

修改界面：用 Designer 编辑 ui/ems_hmi.ui → 运行 build_ui.bat 重新生成 app/ui_ems_hmi.py。
控制逻辑来自 ems_core.EmsCore；CMS 采集来自 protocols.cms_modbus。
"""
from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QDialog, QMainWindow, QMenu, QMessageBox,
    QPushButton,
)

from .ui_ems_hmi import Ui_MainWindow
from .hmi_widgets import Led
from .theme import (
    build_qss, current_theme, install_glass_backdrop, list_themes,
    load_custom_theme, parse_qcolor, set_current_theme,
)
from .db import (
    EmsDatabase, LEVEL_ALARM, LEVEL_ERROR, LEVEL_INFO, LEVEL_WARN,
    ROLE_ADMIN, ROLE_LABELS, User,
)
from .auth_ui import AdminAuthDialog, ChangePasswordDialog, LoginDialog, UserManageDialog
from .log_page import LogManagePage
from .alarm_popup import AlarmPopupDialog, AlarmRecord
from .alarm_notifications import AlarmNotificationCenter
from .cms_config import CmsConfig
from .cms_worker import CmsPollingThread, CmsPollResult, CmsProbeResult
from .settings_page import CmsSettingsDialog
from .ems_core import (
    EmsCore, MODE_AUTO, MODE_MANUAL, STRATEGY_FREQ, STRATEGY_PLAN, STRATEGY_NAME,
    ST_STOP, ST_STANDBY, ST_CHARGE, ST_DISCHARGE, ST_FAULT,
    STATE_NAME, MODE_NAME, alarm_text,
)
from protocols.cms_modbus import POINTS, WARN_BITS, ALARM_BITS

PAGE_NAMES = ["总览", "PCS", "BMS", "CMS", "液冷消防", "通讯/IO状态", "充放电策略", "日志管理"]

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "ems.db"

# st_plan 表格 8 行 × 3 组的时段布局：索引=小时，值=(行号, 功率值列号)
# 列 0/1、2/3、4/5 分别为三组"时间/值"，时段交错排布覆盖 24 小时
PLAN_HOUR_CELLS = [
    (0, 1), (1, 1), (0, 3), (2, 1), (3, 1), (1, 3), (4, 1), (5, 1),  # 00-07
    (2, 3), (6, 1), (7, 1), (3, 3), (0, 5), (1, 5), (4, 3), (2, 5),  # 08-15
    (3, 5), (5, 3), (4, 5), (5, 5), (6, 3), (6, 5), (7, 5), (7, 3),  # 16-23
]

def _t():
    return current_theme()


QSS = build_qss(current_theme())


def set_cell(table, row, col, text, color=None, bold=False):
    from PySide6.QtWidgets import QTableWidgetItem
    from PySide6.QtGui import QColor
    item = QTableWidgetItem(str(text))
    item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
    if color:
        item.setForeground(QColor(color))
    if bold:
        f = item.font()
        f.setBold(True)
        item.setFont(f)
    table.setItem(row, col, item)


class HmiWindow(QMainWindow):
    def __init__(
        self,
        core: EmsCore | None = None,
        db: EmsDatabase | None = None,
        current_user: Optional[User] = None,
    ):
        super().__init__()
        self.db = db or EmsDatabase(DB_PATH)
        self._owns_db = db is None
        self.current_user: Optional[User] = current_user
        self.core = core or EmsCore()
        self.core.log_callback = self._on_core_log

        self.w = {}
        self.nav_buttons = []
        self.last_event_count = 0
        self.csv_file = None
        self.cms_config = CmsConfig.load(self.db)
        self.cms_data = None
        self.cms_last_error = ""
        self.cms_stats = "成功 0 / 失败 0"
        self.last_plan_hour = -1
        self.last_plan_strategy = -1
        self.alarm_popup: Optional[AlarmPopupDialog] = None
        self._exit_authorized = False
        self._prev_cms_comm_ok = True
        self._prev_cms_warn_bits = 0
        self._prev_cms_alarm_bits = 0
        self._prev_cms_fault_code = 0

        # 用于记录防抖后的参数与手动功率变化，避免拖动/连点刷屏
        self._last_logged_manual_kw = self.core.manual_set_kw
        self._slider_start_hz = self.core.sim_hz
        self._param_snapshot = self._capture_params()

        self._manual_log_timer = QTimer(self)
        self._manual_log_timer.setSingleShot(True)
        self._manual_log_timer.setInterval(600)
        self._manual_log_timer.timeout.connect(self._flush_manual_power_log)

        self._param_log_timer = QTimer(self)
        self._param_log_timer.setSingleShot(True)
        self._param_log_timer.setInterval(800)
        self._param_log_timer.timeout.connect(self._flush_param_log)

        self.setWindowTitle("储能柜EMS  —  台区储能频率响应系统")
        self._load_ui()
        self.w["cms_port"].setText(self.cms_config.port)
        self.w["cms_baud"].setText(f"{self.cms_config.baudrate} 8N1")
        self.w["cms_sim"].setChecked(self.cms_config.simulate)
        self._bind_events()
        self._apply_permissions()
        self._apply_theme(current_theme().key, persist=False)

        self.cms_worker = CmsPollingThread(
            config=self.cms_config,
            parent=self,
        )
        self.cms_worker.polled.connect(self._on_cms_polled)
        self.cms_worker.probe_result.connect(self._on_cms_probe_result)
        self.cms_worker.start()

        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start()
        self.w["cms_btn"].setText("停止采集" if self.cms_config.collecting else "开始采集")
        self.core.log("系统上电：自动模式 / 模拟频率源 / 自动扫频演示")
        self.core.log("策略：频率响应（f>50Hz 充电 / f<50Hz 放电）；可在策略页切换为计划充放电")
        self._refresh()

    def _on_core_log(self, msg: str, level: str, source: str) -> None:
        self.db.add_system_log(msg, level=level, source=source)
        if self.alarm_popup is None:
            return
        if level in (LEVEL_ALARM, LEVEL_WARN, LEVEL_ERROR):
            key = f"{source}:{msg.split('（', 1)[0]}"
            self.alarm_popup.push_alert(level, source, msg, key=key)
        elif source == "EMS" and msg.startswith("告警恢复："):
            # 将对应已恢复的 EMS 告警标记为已恢复
            cleared_names = [x.strip() for x in msg.split("：", 1)[1].split("、") if x.strip()]
            for rec in self.alarm_popup._records:
                if rec.source == "EMS" and not rec.cleared:
                    if any(name in rec.message for name in cleared_names):
                        rec.cleared = True
            self.alarm_popup._render()

    def _capture_params(self) -> dict[str, float]:
        c = self.core
        return {
            "SOC上限(%)": round(c.soc_max_pct, 2),
            "SOC下限(%)": round(c.soc_min_pct, 2),
            "最大功率(kW)": round(c.p_max_kw, 2),
            "死区(Hz)": round(c.deadband_hz, 3),
            "下垂(kW/Hz)": round(c.droop_k, 2),
        }

    def _log_op(
        self,
        module: str,
        action: str,
        target: str = "",
        detail: str = "",
        result: str = "成功",
    ) -> None:
        uname = self.current_user.username if self.current_user else "system"
        role = self.current_user.role if self.current_user else "system"
        self.db.add_operation_log(
            username=uname,
            role=role,
            module=module,
            action=action,
            target=target,
            detail=detail,
            result=result,
        )

    def _can_control(self) -> bool:
        return self.current_user is None or self.current_user.can_control

    def _require_control(self, module: str, action: str, target: str = "") -> bool:
        if self._can_control():
            return True
        self._log_op(module, action, target, "只读角色无权执行控制操作", result="拒绝")
        self.core.log(f"权限拒绝：{action}（当前账号为只读权限）", level=LEVEL_WARN, source="AUTH")
        return False

    # ---------------- 加载 .ui ----------------
    def _load_ui(self):
        self.ui = Ui_MainWindow()
        self.ui.setupUi(self)

        # 用属性名收集控件引用（与原 self.w[...] 访问方式一致）
        for name in dir(self.ui):
            if name.startswith("_"):
                continue
            self.w[name] = getattr(self.ui, name)

        # 清除 .ui 里硬编码的顶栏/底栏内联样式，使全局主题 QSS 生效
        self.w["header"].setStyleSheet("")
        self.w["footer"].setStyleSheet("")
        self._glass_backdrop = install_glass_backdrop(self.w["centralwidget"])

        # 表格列宽（.ui 只定义表头与行数，列宽在此按设计值设置）
        widths = {
            "pcs_table": [200, 120, 70], "pcs_fault": [180, 85, 180, 85],
            "bms_table": [190, 100, 60], "bms_state": [140, 80],
            "bms_fault": [160, 60, 60, 60],
            "cms_data1": [170, 80, 55], "cms_data2": [170, 80, 55],
            "cms_warn": [42, 165, 50], "cms_alarm": [42, 165, 50],
            "cool_fire": [170, 70], "cool_run": [170, 90, 60],
            "cool_set": [140, 80], "cool_alarm": [170, 60],
            "io_comm": [220, 70], "io_di": [240, 70], "io_do": [250, 70],
            "st_plan": [170, 90, 170, 90, 170, 90],
        }
        from PySide6.QtWidgets import QHeaderView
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
            self.w[tname].horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)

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

        # 串口配置改为可复用的非模态弹窗，不占用监控页面。
        self.settings_dialog = CmsSettingsDialog(
            get_config=lambda: self.cms_config,
            parent=self,
        )
        self.settings_page = self.settings_dialog.page
        self.settings_page.apply_requested.connect(self._on_cms_settings_applied)
        self.settings_page.test_requested.connect(self._on_cms_test_requested)

        nav8 = QPushButton("串口配置", self.w["header"])
        nav8.setObjectName("navBtn8")
        nav8.setToolTip("打开 CMS 串口配置窗口（Ctrl+9）")
        nav8.setShortcut("Ctrl+9")
        hl.insertWidget(hl.indexOf(nav7) + 1, nav8)
        self.w["navBtn8"] = nav8

        # 顶栏右侧主题切换按钮（用户菜单左侧）
        self.theme_btn = QPushButton("", self.w["header"])
        self.theme_btn.setObjectName("themeBtn")
        self.theme_menu = QMenu(self)
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        self.theme_actions: dict[str, QAction] = {}
        for th in list_themes():
            act = QAction(th.name, self)
            act.setCheckable(True)
            act.setData(th.key)
            act.triggered.connect(lambda checked=False, k=th.key: self._apply_theme(k, persist=True))
            self.theme_group.addAction(act)
            self.theme_menu.addAction(act)
            self.theme_actions[th.key] = act
        self.theme_btn.setMenu(self.theme_menu)
        idx_clock = hl.indexOf(self.w["clock"])
        hl.insertWidget(idx_clock, self.theme_btn)

        # 顶栏右侧用户信息与账号操作菜单（时钟之前）
        self.user_btn = QPushButton("", self.w["header"])
        self.user_btn.setObjectName("userBtn")
        self.user_menu = QMenu(self)
        self.act_user_info = QAction("", self)
        self.act_user_info.setEnabled(False)
        self.act_change_pwd = QAction("修改密码", self)
        self.act_user_mgr = QAction("用户管理", self)
        self.act_switch_user = QAction("切换用户", self)
        self.act_fullscreen = QAction("退出全屏 (F11)", self)
        self.act_logout = QAction("退出登录", self)
        self.act_exit = QAction("退出系统", self)
        self.user_menu.addAction(self.act_user_info)
        self.user_menu.addSeparator()
        self.user_menu.addAction(self.act_change_pwd)
        self.user_menu.addAction(self.act_user_mgr)
        self.user_menu.addAction(self.act_switch_user)
        self.user_menu.addSeparator()
        self.user_menu.addAction(self.act_fullscreen)
        self.user_menu.addAction(self.act_logout)
        self.user_menu.addAction(self.act_exit)
        self.user_btn.setMenu(self.user_menu)
        idx_clock = hl.indexOf(self.w["clock"])
        hl.insertWidget(idx_clock, self.user_btn)

        # 顶栏最右侧独立退出按钮（全屏无标题栏时方便直接退出）
        self.exit_btn = QPushButton("退出", self.w["header"])
        self.exit_btn.setObjectName("exitBtn")
        self.exit_btn.setToolTip("退出储能柜 EMS 系统")
        hl.addWidget(self.exit_btn)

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
        self.alarm_popup.chk_auto_popup.toggled.connect(self.alarm_notifications.set_enabled)
        self.alarm_popup.acknowledged.connect(self._on_alarms_acked)
        self.alarm_popup.reset_requested.connect(self._cmd_clear_fault)
        self.alarm_popup.view_logs_requested.connect(self._on_alarm_view_logs)
        self.alarm_popup.badge_changed.connect(self._update_alarm_badge)

        self.alarm_btn = QPushButton("告警处理: 0", self.w["footer"])
        self.alarm_btn.setObjectName("alarmBtn")
        self.alarm_btn.setFixedHeight(26)
        self.alarm_btn.clicked.connect(self.alarm_popup.open_dialog)
        self.w["footer_hl"].addWidget(self.alarm_btn)
        self._update_alarm_badge(0, False)

        # 表格静态初始化（属于数据，不属于布局）
        self._init_tables()

    def _init_tables(self):
        f1 = ["EPO故障","IGBT OCP故障","母线硬件过压故障","功率模块逐波限流故障",
              "平衡模块逐波限流故障","24V电源故障","风扇故障","外部输入干接点3故障",
              "电感过温故障标志","功率模块过温故障","平衡模块过温故障","15V电源故障"]
        f2 = ["系统火警故障","外部输入干接点1故障","外部输入干接点2故障","环境温度过高故障",
              "干接点过温故障","STS通信故障","BMS通信故障","从机CAN通信故障",
              "EMS通信故障","预留","电网频率异常","直流母线欠压"]
        t = self.w["pcs_fault"]
        for i in range(12):
            set_cell(t, i, 0, f1[i]); set_cell(t, i, 1, "正常", _t().green)
            set_cell(t, i, 2, f2[i]); set_cell(t, i, 3, "正常", _t().green)

        states = ["初始状态","充电","放电","放完","维护","禁充","禁放","充放禁止","故障"]
        t = self.w["bms_state"]
        for i, s in enumerate(states):
            set_cell(t, i, 0, s); set_cell(t, i, 1, "正常", _t().green)
        faults = ["电压欠压","电压过压","充电电流","放电电流","单体欠压","单体过压",
                  "单体欠温","单体过温","SOC低","SOH低","单体压差","单体温差"]
        t = self.w["bms_fault"]
        for i, s in enumerate(faults):
            set_cell(t, i, 0, s)
            for c in (1, 2, 3):
                set_cell(t, i, c, "●", _t().green)

        for i in range(16):
            wn = WARN_BITS[i] if i < len(WARN_BITS) else ""
            an = ALARM_BITS[i] if i < len(ALARM_BITS) else ""
            set_cell(self.w["cms_warn"], i, 0, f"BIT{i}")
            set_cell(self.w["cms_warn"], i, 1, wn)
            set_cell(self.w["cms_warn"], i, 2, "正常", _t().green)
            set_cell(self.w["cms_alarm"], i, 0, f"BIT{i}")
            set_cell(self.w["cms_alarm"], i, 1, an)
            set_cell(self.w["cms_alarm"], i, 2, "正常", _t().green)

        fire = ["VOC预警","H2预警","烟感预警","火情已故障","灭火装置启动",
                "传感器1故障","温度传感器2异常","VOC传感器异常","CO传感器异常",
                "H2传感器异常","硬件故障"]
        t = self.w["cool_fire"]
        for i, s in enumerate(fire):
            set_cell(t, i, 0, s); set_cell(t, i, 1, "●", _t().green)
        run = ["制冷点","加热点","制冷回差","加热回差","水泵档位适配","出水温度",
               "回水温度","环境温度","回水压力","出水压力","压缩机运行转速",
               "水泵运行状态","压缩机停机状态"]
        t = self.w["cool_run"]
        for i, s in enumerate(run):
            set_cell(t, i, 0, s)
        st = ["系统开关机","运行模式","控制温度适配","制冷点","加热点"]
        t = self.w["cool_set"]
        for i, s in enumerate(st):
            set_cell(t, i, 0, s)
        al = ["出水高温","出水低温","出水温度传感器故障","回水温度传感器故障",
              "出水回水压差低","压缩机通信异常","系统高压设定","系统低压设定",
              "排气过热度设定","压缩机过载启动设定","压缩机启动频率设定",
              "压缩机蒸发压力设定","压缩机冷凝压力设定","环境温度传感器异常",
              "压缩机启动频率","缺相逆相故障"]
        t = self.w["cool_alarm"]
        for i, s in enumerate(al):
            set_cell(t, i, 0, s); set_cell(t, i, 1, "0", _t().muted)

        comm = ["PCS通讯状态","BMS通讯状态","液冷通讯状态","DIO通讯状态",
                "消防通讯状态","除湿机通讯状态","水浸通讯状态","烟感通讯状态",
                "电网电表通讯状态"]
        di = ["急停信号","电网侧开关合闸","浪涌故障信号","灭火装置1启动",
              "灭火装置2启动","灭火装置3启动","灭火装置4启动","灭火装置5启动"]
        do = ["电网侧断路器分励","电网侧运行指示","电网侧故障指示",
              "备用","备用","备用","备用","备用"]
        for i, s in enumerate(comm):
            set_cell(self.w["io_comm"], i, 0, s); set_cell(self.w["io_comm"], i, 1, "●", _t().green)
        for i, s in enumerate(di):
            set_cell(self.w["io_di"], i, 0, s); set_cell(self.w["io_di"], i, 1, "off", _t().muted)
        for i, s in enumerate(do):
            set_cell(self.w["io_do"], i, 0, s); set_cell(self.w["io_do"], i, 1, "off", _t().muted)

        # 计划功率曲线：时间列只读、功率值列可双击编辑
        from PySide6.QtWidgets import QTableWidgetItem
        t = self.w["st_plan"]
        t.blockSignals(True)
        for hour, (row, val_col) in enumerate(PLAN_HOUR_CELLS):
            time_txt = f"{hour:02d}:00 - {(hour + 1) % 24:02d}:00"
            it_time = QTableWidgetItem(time_txt)
            it_time.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            it_time.setFlags(it_time.flags() & ~Qt.ItemFlag.ItemIsEditable)
            t.setItem(row, val_col - 1, it_time)
            it_val = QTableWidgetItem(f"{self.core.plan_kw[hour]:.0f}")
            it_val.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            it_val.setFlags(it_val.flags() | Qt.ItemFlag.ItemIsEditable)
            t.setItem(row, val_col, it_val)
        t.blockSignals(False)

    # ---------------- 事件绑定 ----------------
    def _bind_events(self):
        for i, b in enumerate(self.nav_buttons):
            b.clicked.connect(lambda checked=False, idx=i: self._goto(idx))
        self.w["navBtn8"].clicked.connect(self._open_cms_settings)
        self.w["cms_config_btn"].clicked.connect(self._open_cms_settings)

        # 总览页三个开关按钮分别控制接线图中三类开关位
        for key, name in (("ov_pcs_sw", "PCS 接触器 KM"),
                          ("ov_brk_sw", "电网侧断路器 QF"),
                          ("ov_en_sw", "电池侧隔离开关 QS")):
            self.w[key].setChecked(True)
            self.w[key].clicked.connect(
                lambda checked=False, k=key, n=name: self._on_ov_switch(k, n))
        self.w["ov_auto"].clicked.connect(lambda: self._set_mode(MODE_AUTO))
        self.w["ov_manual"].clicked.connect(lambda: self._set_mode(MODE_MANUAL))
        self.w["ov_btn_start"].clicked.connect(lambda: self._cmd_run(True))
        self.w["ov_btn_stop"].clicked.connect(lambda: self._cmd_run(False))
        self.w["ov_btn_reset"].clicked.connect(self._cmd_reset_soc)

        self.w["pcs_btn_run"].clicked.connect(self._cmd_toggle_run)
        self.w["pcs_btn_reset"].clicked.connect(self._cmd_clear_fault)
        self.w["pcs_set"].valueChanged.connect(self._on_manual_power)

        self.w["cms_sim"].stateChanged.connect(self._on_cms_sim)
        self.w["cms_btn"].clicked.connect(self._on_cms_collect)
        self.w["io_fault"].stateChanged.connect(self._on_comm_fault)

        self.w["st_strategy_freq"].clicked.connect(lambda: self._set_strategy(STRATEGY_FREQ))
        self.w["st_strategy_plan"].clicked.connect(lambda: self._set_strategy(STRATEGY_PLAN))
        self.w["st_plan"].cellChanged.connect(self._on_plan_cell_changed)

        for key in ("st_soc_max","st_soc_min","st_pmax","st_dead","st_droop"):
            self.w[key].valueChanged.connect(self._on_param)
        self.w["st_btn_edit"].clicked.connect(self._cmd_param_edit)
        self.w["st_btn_save"].clicked.connect(self._cmd_param_save)
        self.w["st_sim"].stateChanged.connect(self._on_sim)
        self.w["st_sweep"].stateChanged.connect(self._on_sweep)
        self.w["st_csv"].stateChanged.connect(self._on_csv)
        self.w["st_sim_slider"].valueChanged.connect(self._on_sim_slider)
        self.w["st_sim_slider"].sliderPressed.connect(self._on_sim_slider_pressed)
        self.w["st_sim_slider"].sliderReleased.connect(self._on_sim_slider_released)
        self.w["st_btn_clear"].clicked.connect(self._cmd_clear_log)

        # 用户账号菜单
        self.act_change_pwd.triggered.connect(self._on_change_password)
        self.act_user_mgr.triggered.connect(self._on_manage_users)
        self.act_switch_user.triggered.connect(self._on_switch_user)
        self.act_fullscreen.triggered.connect(self._toggle_fullscreen)
        self.act_logout.triggered.connect(self._on_logout)
        self.act_exit.triggered.connect(self._on_exit)
        self.exit_btn.clicked.connect(self._on_exit)

    # 需控制权限的控件清单（viewer 只读角色下禁用）
    CONTROL_WIDGET_KEYS = (
        "ov_pcs_sw", "ov_brk_sw", "ov_en_sw",
        "ov_auto", "ov_manual",
        "ov_btn_start", "ov_btn_stop", "ov_btn_reset",
        "pcs_btn_run", "pcs_btn_reset", "pcs_set",
        "cms_sim", "cms_btn",
        "io_fault",
        "st_strategy_freq", "st_strategy_plan",
        "st_soc_max", "st_soc_min", "st_pmax", "st_dead", "st_droop",
        "st_btn_edit", "st_btn_save",
        "st_sim", "st_sweep", "st_sim_slider", "st_btn_clear",
    )

    def _apply_permissions(self) -> None:
        u = self.current_user
        can_ctrl = self._can_control()
        is_admin = u is None or u.is_admin

        for key in self.CONTROL_WIDGET_KEYS:
            w = self.w.get(key)
            if w is not None:
                w.setEnabled(can_ctrl)
        self.w["cms_port"].setEnabled(can_ctrl and not self.cms_config.simulate)
        self.settings_page.set_can_control(is_admin)

        plan_tbl = self.w["st_plan"]
        plan_tbl.setEditTriggers(
            (QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
            if can_ctrl else QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self.act_user_mgr.setVisible(is_admin)
        self.act_change_pwd.setEnabled(u is not None)
        self.log_page.apply_role(u.role if u else ROLE_ADMIN)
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
        if self.current_user is None:
            return
        dlg = ChangePasswordDialog(self.db, self.current_user, parent=self)
        dlg.exec()
        if self.w["stack"].currentWidget() is self.log_page:
            self.log_page.refresh()

    def _on_manage_users(self) -> None:
        if self.current_user is None or not self.current_user.is_admin:
            self._log_op("用户管理", "打开用户管理", "", "非管理员无权访问", result="拒绝")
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
        prev = self.current_user
        dlg = LoginDialog(self.db, switch_mode=True, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.user is not None:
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

    def _apply_theme(self, theme_key: str, persist: bool = True) -> None:
        prev = current_theme()
        th = set_current_theme(theme_key)
        qss = build_qss(th)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(qss)
        else:
            self.setStyleSheet(qss)

        self.theme_btn.setText(f"主题：{th.name}")
        for k, act in self.theme_actions.items():
            act.setChecked(k == th.key)

        # 刷新静态表格、计划高亮、告警角标与自定义绘图控件
        self._init_tables()
        self.last_plan_hour = -1
        if self.alarm_popup is not None:
            self.alarm_popup.apply_theme()
            self._update_alarm_badge(
                self.alarm_popup.unacked_count, self.alarm_popup.has_unacked_alarm
            )
        self.log_page.apply_theme()
        self.settings_dialog.apply_theme()
        self.w["centralwidget"].update()
        self.w["wiring_diagram"].update()
        self.w["trend_chart"].update()
        for w in self.findChildren(Led):
            w.update()

        if persist and prev.key != th.key:
            self.db.set_setting("theme", th.key)
            self._log_op("系统设置", "切换界面主题", th.name, f"{prev.name} -> {th.name}")
            self.core.log(f"界面主题切换为：{th.name}", level=LEVEL_INFO, source="SYSTEM")

    def _update_alarm_badge(self, unacked: int, has_alarm: bool) -> None:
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
        summary = "；".join(f"[{r.source}]{r.message}" for r in records[:5])
        if len(records) > 5:
            summary += f" 等共 {len(records)} 条"
        self._log_op("告警处理", "确认告警", f"{len(records)} 条", summary, "成功")
        self.core.log(f"操作员已确认 {len(records)} 条告警/警告", level=LEVEL_INFO, source="EMS")

    def _on_alarm_view_logs(self, level: str) -> None:
        self._goto(len(PAGE_NAMES) - 1)
        self.log_page.show_system_logs(level)

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
            self.act_fullscreen.setText("进入全屏 (F11)")
        else:
            self.showFullScreen()
            self.act_fullscreen.setText("退出全屏 (F11)")

    def _on_exit(self) -> None:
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
        was_full = self.isFullScreen()
        was_admin = self.current_user is None or self.current_user.is_admin
        if self.current_user is not None:
            u = self.current_user
            self._log_op("认证", "退出登录", u.username, f"{u.display_name} 主动退出登录")
            self.core.log(f"用户 {u.username} 退出登录", level=LEVEL_INFO, source="AUTH")
        if self.alarm_popup is not None:
            self.alarm_popup.hide()
        self.settings_dialog.hide()
        self.hide()
        dlg = LoginDialog(self.db, switch_mode=not was_admin, parent=None)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.user is not None:
            self.current_user = dlg.user
            self._apply_permissions()
            if was_full:
                self.showFullScreen()
                self.act_fullscreen.setText("退出全屏 (F11)")
            else:
                self.show()
                self.act_fullscreen.setText("进入全屏 (F11)")
            if self.w["stack"].currentWidget() is self.log_page:
                self.log_page.refresh()
        elif was_admin:
            self._exit_authorized = True
            self.close()
            QApplication.quit()
        else:
            # 非管理员取消登录时不可直接退回桌面，恢复原界面（退出需管理员密码）
            if was_full:
                self.showFullScreen()
            else:
                self.show()

    def _goto(self, index):
        self.w["stack"].setCurrentIndex(index)
        for i, b in enumerate(self.nav_buttons):
            b.setChecked(i == index)
        if self.w["stack"].currentWidget() is self.log_page:
            self.log_page.refresh()

    def _open_cms_settings(self) -> None:
        self.settings_dialog.open_dialog()

    # ---------------- 事件处理 ----------------
    def _on_tick(self):
        self.core.step(0.1)
        self.cms_worker.set_hints(self.core.soc_pct, self.core.power_kw)
        self._refresh()

    def _cmd_run(self, value, module="总览"):
        act = "启动系统" if value else "停机系统"
        if not self._require_control(module, act, "EMS主控"):
            return
        prev = "运行" if self.core.run else "停机"
        self.core.run = value
        self.core.log("系统启动" if value else "系统停机，功率回零")
        self._log_op(module, act, "EMS主控", f"状态：{prev} -> {'运行' if value else '停机'}")

    def _cmd_toggle_run(self):
        self._cmd_run(not self.core.run, module="PCS")

    def _cmd_reset_soc(self):
        if not self._require_control("总览", "复位SOC", "电池组"):
            return
        old_soc = self.core.soc_pct
        self.core.set_soc(50.0)
        self._log_op("总览", "复位SOC", "电池组", f"SOC：{old_soc:.1f}% -> 50.0%")

    def _cmd_clear_fault(self):
        if not self._require_control("PCS", "故障复位", "PCS/通信故障"):
            return
        had_fault = self.core.comm_fault or (self.core.alarm != 0)
        self.core.comm_fault = False
        self.w["io_fault"].blockSignals(True)
        self.w["io_fault"].setChecked(False)
        self.w["io_fault"].blockSignals(False)
        self.core.log("故障复位")
        self._log_op("PCS", "故障复位", "系统故障", "清除故障状态" if had_fault else "无激活故障，执行复位")

    def _set_mode(self, mode, from_user=True):
        if from_user and not self._require_control("总览", "切换控制模式", MODE_NAME[mode]):
            self.w["ov_auto"].setChecked(self.core.mode == MODE_AUTO)
            self.w["ov_manual"].setChecked(self.core.mode == MODE_MANUAL)
            return
        prev = self.core.mode
        self.core.mode = mode
        self.w["ov_auto"].setChecked(mode == MODE_AUTO)
        self.w["ov_manual"].setChecked(mode == MODE_MANUAL)
        if prev != mode or from_user:
            self.core.log("切换至" + MODE_NAME[mode] + "模式")
            self._log_op(
                "总览" if from_user else "PCS",
                "切换控制模式",
                "控制模式",
                f"{MODE_NAME[prev]} -> {MODE_NAME[mode]}",
            )

    def _set_strategy(self, strategy):
        if not self._require_control("充放电策略", "切换控制策略", STRATEGY_NAME[strategy]):
            self.w["st_strategy_freq"].setChecked(self.core.strategy == STRATEGY_FREQ)
            self.w["st_strategy_plan"].setChecked(self.core.strategy == STRATEGY_PLAN)
            return
        prev = self.core.strategy
        self.core.strategy = strategy
        self.w["st_strategy_freq"].setChecked(strategy == STRATEGY_FREQ)
        self.w["st_strategy_plan"].setChecked(strategy == STRATEGY_PLAN)
        self.w["st_strategy_hint"].setText("当前策略：" + STRATEGY_NAME[strategy])
        self.core.log("控制策略切换为：" + STRATEGY_NAME[strategy])
        self._log_op(
            "充放电策略", "切换控制策略", "运行策略",
            f"{STRATEGY_NAME[prev]} -> {STRATEGY_NAME[strategy]}",
        )

    def _on_plan_cell_changed(self, row, col):
        t = self.w["st_plan"]
        for hour, (r, val_col) in enumerate(PLAN_HOUR_CELLS):
            if r == row and val_col == col:
                old_val = self.core.plan_kw[hour]
                if not self._require_control("充放电策略", "修改计划功率", f"{hour:02d}:00"):
                    t.blockSignals(True)
                    t.item(row, col).setText(f"{old_val:.0f}")
                    t.blockSignals(False)
                    return
                item = t.item(row, col)
                try:
                    val = float(item.text())
                except (ValueError, TypeError, AttributeError):
                    val = 0.0
                if abs(val - old_val) < 1e-6:
                    break
                self.core.plan_kw[hour] = val
                self.core.log(f"{hour:02d}:00 时段计划功率设为 {val:.1f} kW")
                self._log_op(
                    "充放电策略", "修改计划功率",
                    f"{hour:02d}:00-{(hour + 1) % 24:02d}:00",
                    f"{old_val:.1f} kW -> {val:.1f} kW",
                )
                break

    def _highlight_plan_hour(self, hour):
        th = _t()
        t = self.w["st_plan"]
        t.blockSignals(True)
        try:
            for h, (r, val_col) in enumerate(PLAN_HOUR_CELLS):
                it = t.item(r, val_col)
                if it is None:
                    continue
                if h == hour:
                    it.setBackground(parse_qcolor(th.plan_active_bg))
                    it.setForeground(parse_qcolor(th.plan_active_fg))
                else:
                    it.setBackground(parse_qcolor(th.panel))
                    it.setForeground(parse_qcolor(th.text))
        finally:
            t.blockSignals(False)

    # 开关按钮 -> 接线图位号类别
    SW_KIND = {"ov_pcs_sw": "km", "ov_brk_sw": "qf", "ov_en_sw": "qs"}

    def _on_ov_switch(self, key, name):
        on = self.w[key].isChecked()
        if not self._require_control("总览", "开关投退", name):
            self.w[key].setChecked(not on)
            return
        self.core.log(f"{name}{'合闸投入' if on else '分闸退出'}")
        self._log_op("总览", "开关投退", name, "合闸投入" if on else "分闸退出")

    def _switch_states(self):
        """生成 9 个开关位状态 dict[(row, kind)] -> bool。
        系统停机时联锁全部分闸；运行时按总览页三个开关按钮的投退状态。
        """
        run = self.core.run
        given = {kind: self.w[key].isChecked() for key, kind in self.SW_KIND.items()}
        return {(row, kind): bool(run and given[kind])
                for row in range(3) for kind in ("qs", "qf", "km")}

    def _on_cms_sim(self, state):
        sim = bool(state)
        if not self._require_control("CMS", "切换数据源", "CMS采集"):
            self.w["cms_sim"].blockSignals(True)
            self.w["cms_sim"].setChecked(self.cms_config.simulate)
            self.w["cms_sim"].blockSignals(False)
            return
        port = self.cms_config.port
        if not sim:
            port = self.w["cms_port"].text().strip() or port
        self._commit_cms_config(
            replace(self.cms_config, port=port, simulate=sim)
        )
        src_desc = "模拟数据源" if sim else f"真实串口 {port}"
        self.core.log(f"CMS 数据源切换为{src_desc}", source="CMS")
        self._log_op("CMS", "切换数据源", "CMS采集", f"切换为 {src_desc}")

    def _on_cms_collect(self):
        if not self._require_control("CMS", "启停CMS采集", "CMS采集"):
            return
        collecting = not self.cms_config.collecting
        port = self.cms_config.port
        if collecting and not self.cms_config.simulate:
            port = self.w["cms_port"].text().strip() or port
        self._commit_cms_config(
            replace(self.cms_config, port=port, collecting=collecting)
        )
        src_desc = "模拟" if self.cms_config.simulate else f"串口 {port}"
        self.core.log(f"CMS 采集{'启动' if collecting else '停止'}（{src_desc}）", source="CMS")
        self._log_op(
            "CMS",
            "启动采集" if collecting else "停止采集",
            "CMS采集",
            f"数据源：{src_desc}",
        )

    def _commit_cms_config(self, config: CmsConfig) -> None:
        """保存配置、同步 CMS 页面控件并通知后台线程。"""
        old = self.cms_config
        endpoint_changed = old.port != config.port or old.simulate != config.simulate
        self.cms_config = config
        config.save(self.db)
        self.cms_worker.configure(config)
        if endpoint_changed:
            self.cms_data = None
            self.cms_last_error = ""
            self._prev_cms_comm_ok = True
        self.w["cms_port"].blockSignals(True)
        self.w["cms_port"].setText(config.port)
        self.w["cms_port"].blockSignals(False)
        self.w["cms_baud"].setText(f"{config.baudrate} 8N1")
        self.w["cms_sim"].blockSignals(True)
        self.w["cms_sim"].setChecked(config.simulate)
        self.w["cms_sim"].blockSignals(False)
        self.w["cms_port"].setEnabled(self._can_control() and not config.simulate)
        self.w["cms_btn"].setEnabled(self._can_control())
        self.w["cms_btn"].setText("停止采集" if config.collecting else "开始采集")

    def _on_cms_settings_applied(self, config: object) -> None:
        if not isinstance(config, CmsConfig):
            return
        if not self._require_control("系统配置", "保存CMS通信配置", "CMS"):
            return
        error = config.validation_error()
        if error:
            self.settings_page.show_status(error, "error")
            return

        self._commit_cms_config(config)
        self.settings_page.refresh()
        self.settings_page.show_status(
            f"配置已保存并应用：{config.port} / {config.baudrate} bps / "
            f"{config.interval_ms} ms。",
            "ok",
        )
        source = "模拟数据源" if config.simulate else f"真实串口 {config.port}"
        detail = (
            f"{source}，波特率 {config.baudrate}，超时 {config.timeout_s:.1f}s，"
            f"轮询 {config.interval_ms}ms，采集{'开启' if config.collecting else '停止'}"
        )
        self.core.log(f"CMS 配置已更新：{detail}", level=LEVEL_INFO, source="CMS")
        self._log_op("系统配置", "保存CMS通信配置", "CMS", detail)

    def _on_cms_test_requested(self, config: object) -> None:
        if not isinstance(config, CmsConfig):
            return
        if not self._require_control("系统配置", "测试CMS连接", "CMS"):
            return
        error = config.validation_error()
        if error:
            self.settings_page.show_status(error, "error")
            return
        self.cms_worker.probe(config)

    def _on_cms_probe_result(self, result: object) -> None:
        if not isinstance(result, CmsProbeResult):
            return
        source = "模拟数据源" if result.simulate else f"串口 {result.port}"
        if result.ok:
            self.settings_page.show_status(
                f"连接测试成功：{source}，耗时 {result.elapsed_ms} ms。",
                "ok",
            )
        else:
            self.settings_page.show_status(
                f"连接测试失败：{source}，{result.error or '无响应'}",
                "error",
            )

    def _on_cms_polled(self, result: CmsPollResult) -> None:
        """消费后台采集快照，并在主线程更新告警边沿。"""
        self.cms_data = result.data
        self.cms_last_error = result.error
        self.cms_stats = f"成功 {result.ok_count} / 失败 {result.fail_count}"

        d = result.data
        if d is not None:
            if not self._prev_cms_comm_ok:
                self._prev_cms_comm_ok = True
                self.core.log("CMS 通信已恢复", level=LEVEL_INFO, source="CMS")
                if self.alarm_popup is not None:
                    self.alarm_popup.mark_cleared("CMS:CMS 通信中断")

            wb, ab = d.warn_bits, d.alarm_bits
            new_warn = wb & ~self._prev_cms_warn_bits
            if new_warn:
                names = "、".join(WARN_BITS[i] for i in range(16) if new_warn & (1 << i))
                self.core.log(f"CMS 预警：{names}", level=LEVEL_WARN, source="CMS")
            self._prev_cms_warn_bits = wb
            new_alarm = ab & ~self._prev_cms_alarm_bits
            if new_alarm:
                names = "、".join(ALARM_BITS[i] for i in range(16) if new_alarm & (1 << i))
                self.core.log(f"CMS 报警：{names}", level=LEVEL_ALARM, source="CMS")
            self._prev_cms_alarm_bits = ab
            if d.fault_code and d.fault_code != self._prev_cms_fault_code:
                self.core.log(
                    f"CMS 故障码 {d.fault_code}：{d.fault_text}",
                    level=LEVEL_ALARM,
                    source="CMS",
                )
            self._prev_cms_fault_code = d.fault_code
        elif self._prev_cms_comm_ok and self.cms_config.collecting:
            self._prev_cms_comm_ok = False
            self.core.log(
                f"CMS 通信中断（{self.cms_last_error or '无响应'}）",
                level=LEVEL_ALARM,
                source="CMS",
            )

    def _on_manual_power(self, value):
        if not self._can_control():
            return
        self.core.manual_set_kw = value
        if self.core.mode != MODE_MANUAL:
            self._set_mode(MODE_MANUAL, from_user=False)
        self._manual_log_timer.start()

    def _flush_manual_power_log(self):
        cur = self.core.manual_set_kw
        if abs(cur - self._last_logged_manual_kw) > 1e-6:
            old = self._last_logged_manual_kw
            self._last_logged_manual_kw = cur
            self._log_op("PCS", "手动功率设定", "手动设定值", f"{old:.1f} kW -> {cur:.1f} kW")

    def _on_comm_fault(self, state):
        on = bool(state)
        if not self._require_control("通讯IO", "通信故障注入", "通信故障"):
            self.w["io_fault"].blockSignals(True)
            self.w["io_fault"].setChecked(self.core.comm_fault)
            self.w["io_fault"].blockSignals(False)
            return
        self.core.comm_fault = on
        self.core.log(
            "注入通信故障：系统保护停机" if on else "通信故障解除",
            level=LEVEL_INFO,
            source="EMS",
        )
        self._log_op("通讯IO", "通信故障注入" if on else "解除通信故障", "模拟故障", "系统保护停机" if on else "恢复正常")

    def _on_sim(self, state):
        on = bool(state)
        if not self._require_control("充放电策略", "切换频率源", "频率源"):
            self.w["st_sim"].blockSignals(True)
            self.w["st_sim"].setChecked(self.core.source_sim)
            self.w["st_sim"].blockSignals(False)
            return
        self.core.source_sim = on
        desc = "模拟频率源" if on else "硬件采集（占位接口返回 50Hz）"
        self.core.log(f"频率源：{desc}")
        self._log_op("充放电策略", "切换频率源", "频率源", f"切换为 {desc}")

    def _on_sweep(self, state):
        on = bool(state)
        if not self._require_control("充放电策略", "切换自动扫频", "自动扫频"):
            self.w["st_sweep"].blockSignals(True)
            self.w["st_sweep"].setChecked(self.core.auto_sweep)
            self.w["st_sweep"].blockSignals(False)
            return
        self.core.auto_sweep = on
        self.core.log("自动扫频演示开启" if on else "自动扫频演示关闭")
        self._log_op("充放电策略", "自动扫频演示", "扫频开关", "开启" if on else "关闭")

    def _on_sim_slider_pressed(self):
        self._slider_start_hz = self.core.sim_hz

    def _on_sim_slider(self, value):
        if not self._can_control():
            return
        self.core.sim_hz = value / 100.0
        if self.core.auto_sweep:
            self.core.auto_sweep = False
            self.w["st_sweep"].blockSignals(True)
            self.w["st_sweep"].setChecked(False)
            self.w["st_sweep"].blockSignals(False)

    def _on_sim_slider_released(self):
        if not self._can_control():
            return
        new_hz = self.core.sim_hz
        if abs(new_hz - self._slider_start_hz) > 1e-4:
            self._log_op(
                "充放电策略", "手动调整模拟频率", "模拟频率",
                f"{self._slider_start_hz:.2f} Hz -> {new_hz:.2f} Hz",
            )
            self._slider_start_hz = new_hz

    def _on_param(self, _=None):
        if not self._can_control():
            return
        c = self.core
        c.soc_max_pct = self.w["st_soc_max"].value()
        c.soc_min_pct = self.w["st_soc_min"].value()
        c.p_max_kw = self.w["st_pmax"].value()
        c.deadband_hz = self.w["st_dead"].value()
        c.droop_k = self.w["st_droop"].value()
        self._param_log_timer.start()

    def _flush_param_log(self):
        now = self._capture_params()
        diffs = [f"{k}: {self._param_snapshot[k]} -> {now[k]}" for k in now if now[k] != self._param_snapshot[k]]
        if diffs:
            self._param_snapshot = now
            self._log_op("充放电策略", "修改控制参数", "SOC/下垂参数", "；".join(diffs))

    def _cmd_param_edit(self):
        if not self._require_control("充放电策略", "进入参数编辑", "SOC/下垂参数"):
            return
        self.core.log("参数已进入编辑状态")
        self._log_op("充放电策略", "进入参数编辑", "SOC/下垂参数", "开始编辑控制参数")

    def _cmd_param_save(self):
        if not self._require_control("充放电策略", "保存控制参数", "SOC/下垂参数"):
            return
        self._flush_param_log()
        snap = self._capture_params()
        summary = "，".join(f"{k}={v}" for k, v in snap.items())
        self.core.log("参数已保存（运行时生效）")
        self._log_op("充放电策略", "保存控制参数", "SOC/下垂参数", summary)

    def _on_csv(self, state):
        if state and self.csv_file is None:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            path = DATA_DIR / "ems_data.csv"
            self.csv_file = open(path, "w", newline="", encoding="utf-8-sig")
            self.writer = csv.writer(self.csv_file)
            self.writer.writerow(["time_s","freq_hz","power_kw","soc_pct","state","alarm"])
            self.core.log("开始记录 ems_data.csv")
            self._log_op("充放电策略", "开始CSV记录", "ems_data.csv", f"写入 {path}")
        elif not state and self.csv_file is not None:
            self.csv_file.close(); self.csv_file = None
            self.core.log("停止记录")
            self._log_op("充放电策略", "停止CSV记录", "ems_data.csv", "关闭运行数据记录文件")

    def _cmd_clear_log(self):
        if not self._require_control("充放电策略", "清空界面日志", "实时日志框"):
            return
        self.core.events.clear()
        self.last_event_count = 0
        self.w["log"].clear()
        self.core.log("实时显示日志已清空（历史日志保留在 SQLite 数据库中）")
        self._log_op("充放电策略", "清空界面日志", "实时日志框", "清空页面显示缓存，不影响数据库记录")

    # ---------------- 数据刷新 ----------------
    def _refresh(self):
        import time as _time
        c = self.core
        self.w["clock"].setText(_time.strftime("%Y-%m-%d  %H:%M:%S"))

        st_name = STATE_NAME[c.state]
        if c.alarm:
            txt = "告警  " + alarm_text(c.alarm) + f"  f={c.freq_hz:.3f}Hz  P={c.power_kw:.2f}kW  SOC={c.soc_pct:.1f}%"
        else:
            txt = f"告知  f={c.freq_hz:.3f}Hz  P={c.power_kw:.2f}kW  SOC={c.soc_pct:.1f}%  " + c.events[-1] if c.events else "系统就绪"
        self.w["status"].setText(txt)
        self.w["status"].setStyleSheet(f"color:{_t().red if c.alarm else _t().green};font-size:12px")

        # 总览
        volt = 230.0 + 0.8 * (c.freq_hz - 50.0)
        self.w["ov_power"].setText(f"{c.power_kw:.2f} kW")
        sw_states = self._switch_states()
        for key, kind in (("ov_pcs_txt","km"),("ov_brk_txt","qf"),("ov_en_txt","qs")):
            on = bool(sw_states[(0, kind)])
            v = self.w[key]
            v.setText("ON" if on else "OFF")
            v.setStyleSheet(f"color:{_t().green if on else _t().red};font-weight:bold")
        self.w["led_run"].set_on(c.run and c.alarm == 0)
        self.w["led_charge"].set_on(c.state == ST_CHARGE)
        self.w["led_discharge"].set_on(c.state == ST_DISCHARGE)
        self.w["led_fault"].set_on(c.state == ST_FAULT or c.alarm != 0)
        # 总览页通信状态灯（靠左）：CMS 由实际采集结果判断，其余按 EMS 通信故障位模拟
        comm_ok = not bool(c.alarm & 0x0010)
        self.w["led_pcs"].set_on(comm_ok)
        self.w["led_bms"].set_on(comm_ok)
        self.w["led_cms"].set_on(comm_ok and self.cms_data is not None)
        self.w["led_io"].set_on(comm_ok)
        self.w["led_cool"].set_on(comm_ok)
        self.w["led_fire"].set_on(comm_ok)
        self.w["wiring_diagram"].set_status(c.run, c.state, c.power_kw, c.soc_pct,
                                            volt, c.freq_hz, sw_states=sw_states)
        self.w["trend_chart"].push(c.freq_hz, c.power_kw)

        # PCS
        cur = abs(c.power_kw) * 1000.0 / (3.0 * volt)
        pcs_vals = [volt, volt, volt, cur, cur, cur, c.power_kw, 0.0, c.freq_hz]
        pcs_units = ["V","V","V","A","A","A","kW","kVar","Hz"]
        pcs_names = ["输出A相电压","输出B相电压","输出C相电压","输出A相电流","输出B相电流",
                     "输出C相电流","输出总有功功率","输出总无功功率","电网频率"]
        for i, (n, v, u) in enumerate(zip(pcs_names, pcs_vals, pcs_units)):
            set_cell(self.w["pcs_table"], i, 0, n)
            set_cell(self.w["pcs_table"], i, 1, f"{v:.3f}" if i == 8 else f"{v:.2f}")
            set_cell(self.w["pcs_table"], i, 2, u)
        t = self.w["pcs_fault"]
        bad_comm = bool(c.alarm & 0x0010); bad_freq = bool(c.alarm & 0x0003)
        set_cell(t, 10, 3, "故障" if bad_comm else "正常", _t().red if bad_comm else _t().green)
        set_cell(t, 11, 3, "故障" if bad_freq else "正常", _t().red if bad_freq else _t().green)
        self.w["led_pcs_run"].set_on(c.state in (ST_CHARGE, ST_DISCHARGE))

        # BMS
        bv = 600.0 + 2.0 * c.soc_pct
        bc = c.power_kw * 1000.0 / bv
        vals = [bv,bc,25.0+abs(c.power_kw)*0.03,c.soc_pct,98.0,9999.0,
                3.30+c.soc_pct*0.004,25.0,c.soc_pct,1.8,0.012,c.power_kw]
        units = ["V","A","℃","%","%","KΩ","V","℃","%","℃","V","kW"]
        names = ["簇组电压","簇组电流","簇组模块温度","簇组SOC","簇组SOH","簇组绝缘电阻",
                 "簇平均单体电压","簇平均单体温度","簇组SOE","单体温度极差值",
                 "单体电压极差值","簇实时充放电功率"]
        for i, (n, v, u) in enumerate(zip(names, vals, units)):
            set_cell(self.w["bms_table"], i, 0, n)
            set_cell(self.w["bms_table"], i, 1, f"{v:.3f}" if i in (6,10) else f"{v:.2f}")
            set_cell(self.w["bms_table"], i, 2, u)
        s = self.w["bms_state"]
        set_cell(s, 1, 1, "动作" if c.state == ST_CHARGE else "正常", _t().accent if c.state == ST_CHARGE else _t().green)
        set_cell(s, 2, 1, "动作" if c.state == ST_DISCHARGE else "正常", _t().yellow if c.state == ST_DISCHARGE else _t().green)
        set_cell(s, 5, 1, "动作" if c.alarm & 0x0004 else "正常", _t().red if c.alarm & 0x0004 else _t().green)
        set_cell(s, 6, 1, "动作" if c.alarm & 0x0008 else "正常", _t().red if c.alarm & 0x0008 else _t().green)
        set_cell(s, 8, 1, "故障" if c.state == ST_FAULT else "正常", _t().red if c.state == ST_FAULT else _t().green)
        self.w["bms_soc"].setValue(int(c.soc_pct))
        self.w["bms_state_txt"].setText(st_name)

        # CMS（Modbus RTU 采集）
        d = self.cms_data
        if d is not None:
            for i, (name, unit, signed, dec) in enumerate(POINTS):
                val = d.value(i)
                if i == 0:
                    text = d.run_state
                elif i == 1:
                    text = f"{val} ({d.fault_text})" if val else "0"
                elif i in (17, 18):
                    text = f"0x{val:04X}"
                else:
                    text = f"{val}"
                t = self.w["cms_data1"] if i < 10 else self.w["cms_data2"]
                r = i if i < 10 else i - 10
                set_cell(t, r, 0, name)
                set_cell(t, r, 1, text)
                set_cell(t, r, 2, unit)
            self.w["cms_state"].setText(d.run_state)
            self.w["cms_state"].setStyleSheet(
                f"color:{_t().green if d.normal else (_t().red if d.run_state == '故障' else _t().yellow)};"
                f"font-size:24px;font-weight:bold")
            self.w["cms_fault"].setText(f"故障代码: {d.fault_code}  {d.fault_text}")
            self.w["cms_fault"].setStyleSheet(f"color:{_t().red if d.fault_code else _t().green};font-size:12px")
            wb, ab = d.warn_bits, d.alarm_bits
            for i in range(16):
                w_on = bool(wb & (1 << i)); a_on = bool(ab & (1 << i))
                set_cell(self.w["cms_warn"], i, 2, "预警" if w_on else "正常", _t().red if w_on else _t().green, w_on)
                set_cell(self.w["cms_alarm"], i, 2, "报警" if a_on else "正常", _t().red if a_on else _t().green, a_on)
            self.w["cms_comm"].setText(
                f"数据源: {'模拟' if d.source == 'simulate' else '真实串口 ' + self.cms_config.port}"
                f"   {_time.strftime('%H:%M:%S', _time.localtime(d.timestamp))}"
                f"   {self.cms_stats}")
        else:
            self.w["cms_state"].setText("通信中断")
            self.w["cms_state"].setStyleSheet(f"color:{_t().red};font-size:24px;font-weight:bold")
            self.w["cms_comm"].setText(f"采集失败: {self.cms_last_error}")
        self.w["cms_stat"].setText(f"采集: {self.cms_stats}")

        # 液冷
        temp = 25.0 + abs(c.power_kw) * 0.02
        runv = ["25.00","2.00","2.00","2.00","0",f"{temp:.2f}",f"{temp:.2f}",
                "25.00","2.50","2.50","0","停止","停止"]
        for i, v in enumerate(runv):
            set_cell(self.w["cool_run"], i, 1, v)
        set_cell(self.w["cool_set"], 0, 1, "on" if c.run else "off")

        # 通讯 IO
        t = self.w["io_comm"]
        bad = bool(c.alarm & 0x0010)
        set_cell(t, 1, 1, "●", _t().red if bad else _t().green)
        t = self.w["io_do"]
        set_cell(t, 0, 1, "on" if c.run else "off", _t().green if c.run else _t().muted)
        set_cell(t, 1, 1, "on" if c.run else "off", _t().green if c.run else _t().muted)

        # 策略
        self.w["st_sim_val"].setText(f"{c.sim_hz:.3f} Hz")
        if c.auto_sweep:
            self.w["st_sim_slider"].blockSignals(True)
            self.w["st_sim_slider"].setValue(int(c.sim_hz * 100))
            self.w["st_sim_slider"].blockSignals(False)

        cur_hour = _time.localtime().tm_hour
        self.w["st_strategy_hint"].setText("当前策略：" + STRATEGY_NAME[c.strategy])
        if c.strategy == STRATEGY_PLAN:
            pv = c.plan_power()
            self.w["lbl_st_strategy"].setText(
                f"计划模式：当前 {cur_hour:02d}:00 时段计划 {pv:.1f} kW（负值充电 / 正值放电）")
        else:
            self.w["lbl_st_strategy"].setText(
                f"频率策略：f > 50Hz 充电 | f < 50Hz 放电 | 死区 ±{c.deadband_hz:.2f}Hz")
        if self.last_plan_hour != cur_hour or self.last_plan_strategy != c.strategy:
            self._highlight_plan_hour(cur_hour if c.strategy == STRATEGY_PLAN else -1)
            self.last_plan_hour = cur_hour
            self.last_plan_strategy = c.strategy

        # 日志
        if len(c.events) != self.last_event_count:
            self.w["log"].setPlainText("\n".join(c.events[-80:]))
            self.last_event_count = len(c.events)

        # CSV
        if self.csv_file:
            self.writer.writerow([f"{c.runtime_sec:.3f}",f"{c.freq_hz:.4f}",
                                  f"{c.power_kw:.2f}",f"{c.soc_pct:.2f}",st_name,c.alarm])
            if c.tick % 50 == 0:
                self.csv_file.flush()

    def closeEvent(self, event):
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

        if self.alarm_popup is not None:
            self.alarm_popup.hide()
        self.settings_dialog.hide()
        self._flush_manual_power_log()
        self._flush_param_log()
        if self.current_user is not None:
            self._log_op("认证", "关闭系统", self.current_user.username, "退出 EMS 监控界面")
        if self.csv_file:
            self.csv_file.close()
        self.cms_worker.stop_polling()
        if self._owns_db:
            self.db.close()
        else:
            self.db.flush()
        super().closeEvent(event)


def main():
    app = QApplication([])
    app.setApplicationName("储能柜EMS")

    load_custom_theme(DATA_DIR / "custom_theme.json")
    db = EmsDatabase(DB_PATH)
    try:
        saved_theme = db.get_setting("theme", "dark_blue")
        th = set_current_theme(saved_theme)
        app.setStyleSheet(build_qss(th))

        login = LoginDialog(db, switch_mode=False)
        if login.exec() != QDialog.DialogCode.Accepted or login.user is None:
            return
        w = HmiWindow(db=db, current_user=login.user)
        w.showFullScreen()
        app.exec()
    finally:
        db.close()


if __name__ == "__main__":
    main()
