# -*- coding: utf-8 -*-
"""储能柜 EMS 监控界面（Qt / PySide6）

基础布局来自 ui/ems_hmi.ui。用 Designer 修改后运行 build_ui.sh 或 build_ui.bat，
由 pyside6-uic 重新生成 app/ui/ui_ems_hmi.py。运行时再挂载日志页和 PCS 监测等控件。

EmsCore 负责本地仿真，CMS 和 PCS 工作线程只读采集设备数据并发回快照。
界面线程处理权限、告警和显示。定时采样在 _on_tick，重绘入口是 _refresh。
"""
from __future__ import annotations

import csv
import json
import logging
import math
import sqlite3
import struct
import sys
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QPoint, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QPainter, QPalette, QPen, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QDialog, QDialogButtonBox, QHeaderView, QLabel, QMainWindow, QMenu, QMessageBox,
    QPushButton, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)

from .ui_ems_hmi import Ui_MainWindow
from .hmi_widgets import Led
from .plan_chart import PlanChart
from .strategy_dialog import EXTRA_LIMITS, StrategyDialog
from .device_layout import DeviceLayout
from .layout_controller import LayoutController
from .point_view import BitEditor, DevicePoints, PointEditor
from ..core.point_table import BMS_FIELDS, validate as validate_points
from .trend_chart import DEFAULT_SECONDS
from .theme import (
    build_qss, current_theme, install_glass_backdrop, list_themes,
    parse_qcolor, set_current_theme,
)
from ..storage.db import (
    EmsDatabase, LEVEL_ALARM, LEVEL_ERROR, LEVEL_INFO, LEVEL_WARN,
    ROLE_VIEWER, User,
)
from .auth_ui import AdminAuthDialog, ChangePasswordDialog, LoginDialog, UserManageDialog
from .log_page import LogManagePage
from .pcs_monitor import PcsMonitor
from ..alarms.alarm_popup import AlarmPopupDialog, AlarmRecord
from ..alarms.alarm_notifications import AlarmNotificationCenter
from ..communications.bms_config import BmsConfig
from ..communications.cms_config import CmsConfig
from ..communications.pcs_config import PcsConfig, port_conflict
from ..communications.pcs_worker import PcsPollingThread, PcsPollResult
from ..communications.cms_worker import CmsPollingThread, CmsPollResult
from ..communications.polling import ProbeResult
from .settings_page import SettingsPage
from ..core.ems_core import (
    EmsCore, MODE_AUTO, MODE_MANUAL, STRATEGY_FREQ, STRATEGY_PLAN, STRATEGY_NAME,
    ALARM_COMM_FAULT,
    ST_CHARGE, ST_DISCHARGE, ST_FAULT,
    STATE_NAME, MODE_NAME, alarm_text,
)
from protocols.cms_modbus import POINTS, REG_START as CMS_START, WARN_BITS, ALARM_BITS, CmsData
from protocols.pcs_modbus import STATUS_STARTS, PcsData, REG_COUNT as PCS_REG_COUNT, REGISTERS_BY_ADDRESS
#----------------- 全局常量 -----------------
# 顺序对应 stack 的页索引。保留原八页索引，系统配置追加在日志页后。
PAGE_NAMES = ["总览", "PCS", "BMS", "CMS", "液冷消防", "通讯/IO状态", "充放电策略", "日志管理", "系统配置"]

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = (Path(sys.executable).parent if getattr(sys, "frozen", False) else BASE_DIR) / "data"
DB_PATH = DATA_DIR / "ems.db"

# 每组自上而下连续 8 小时，索引为小时，值为（行号，功率列）。
PLAN_HOUR_CELLS = [(hour % 8, 2 * (hour // 8) + 1) for hour in range(24)]
STRATEGY_SETTING = "strategy.parameters"
STRATEGY_CHOICE = "strategy.choice"
# 左侧键名也用于 SQLite 的策略快照，右侧是 Designer 控件名。修改前要核对已有配置。
PARAM_WIDGETS = {
    "soc_max_pct": "st_soc_max", "soc_min_pct": "st_soc_min",
    "p_max_kw": "st_pmax", "deadband_hz": "st_dead", "droop_k": "st_droop",
}


def _plan_text(value: float) -> str:
    """保留浮点数的小数精度，仅去掉整数末尾的 .0，便于编辑后再读回。"""
    return str(float(value)).removesuffix(".0")

def _t():
    """按刷新时的活动主题取色，使现有控件能响应主题切换。"""
    return current_theme()


QSS = build_qss(current_theme())


def set_cell(table, row, col, text, color=None, bold=False):
    """复用已有单元格并按需更新前景色，减少定时刷新时的对象分配。"""
    from PySide6.QtWidgets import QTableWidgetItem
    from PySide6.QtGui import QColor
    item = table.item(row, col)
    if item is None:
        item = QTableWidgetItem()
        item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        table.setItem(row, col, item)
    item.setText(str(text))
    if color:
        item.setForeground(QColor(color))
    elif item.data(Qt.ItemDataRole.ForegroundRole) is not None:
        item.setData(Qt.ItemDataRole.ForegroundRole, None)
    if bold and not item.font().bold():
        font = item.font()
        font.setBold(True)
        item.setFont(font)


def set_indicator(table, row, col, state: Optional[bool], label: str) -> None:
    """用三种状态显示告警位。None 表示未知，True 表示置位，False 表示未置位。"""
    from PySide6.QtGui import QColor, QFont
    from PySide6.QtWidgets import QTableWidgetItem

    color = _t().muted if state is None else (_t().red if state else _t().green)
    item = QTableWidgetItem("●")
    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
    item.setForeground(QColor(color))
    item.setFont(QFont("Arial", 16, QFont.Weight.Bold))
    item.setToolTip(label)
    table.setItem(row, col, item)


class ParameterWheelFilter(QObject):
    """避免鼠标经过策略参数时误改数值。"""

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel:
            event.accept()
            return True
        return super().eventFilter(watched, event)


class PlanDelegate(QStyledItemDelegate):
    """分散对齐起止时间，并为可编辑功率画出输入框和笔形图标。"""

    def paint(self, painter, option, index):
        if index.column() % 2 == 0:
            opt = QStyleOptionViewItem(option)
            self.initStyleOption(opt, index)
            start, _, end = opt.text.partition(" - ")
            opt.text = ""
            opt.widget.style().drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
            selected = opt.state & QStyle.StateFlag.State_Selected
            role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
            painter.save()
            painter.setPen(opt.palette.color(role))
            margin = min(18, opt.rect.width() // 12)
            rect = opt.rect.adjusted(margin, 0, -margin, 0)
            align = Qt.AlignmentFlag
            painter.drawText(rect, align.AlignLeft | align.AlignVCenter, start)
            painter.drawText(rect, align.AlignCenter, "–")
            painter.drawText(rect, align.AlignRight | align.AlignVCenter, end)
            painter.restore()
            return
        super().paint(painter, option, index)
        if not option.widget.editTriggers():
            return
        theme = _t()
        rect = option.rect.adjusted(5, 2, -6, -3)
        hover = option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_HasFocus)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(parse_qcolor(theme.accent if hover else theme.btn_border), 1))
        painter.drawRoundedRect(rect, 3, 3)
        painter.translate(rect.right() - 12, rect.center().y())
        painter.rotate(-45)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(parse_qcolor(theme.accent))
        painter.drawRect(-5, -2, 9, 4)
        painter.drawRect(5, -2, 2, 4)
        painter.drawConvexPolygon([QPoint(-8, 0), QPoint(-5, -2), QPoint(-5, 2)])
        painter.restore()


class HmiWindow(QMainWindow):
    """管理监控页面、系统配置和登录会话，在 Qt 主线程汇总仿真状态与设备采集结果。"""
    def __init__(
        self,
        core: EmsCore | None = None,
        db: EmsDatabase | None = None,
        current_user: Optional[User] = None,
    ):
        """先恢复配置和权限，再绑定采集线程及仿真定时器。调用方可传入独立的控制核心和数据库。"""
        super().__init__()
        self.db = db or EmsDatabase(DB_PATH)
        # 外部传入的数据库可由多个窗口共享，本窗口只负责等待写入完成。
        self._owns_db = db is None
        self.current_user: Optional[User] = current_user
        self.core = core or EmsCore()
        self.core.log_callback = self._on_core_log

        self.w = {}
        self.nav_buttons = []
        self.last_event_seq = -1
        self.csv_file = None
        self.bms_config = BmsConfig.load(self.db)
        self.bms_simulate = self.db.get_setting("bms.simulate", "1") != "0"
        if core is None:
            self.core.source_sim = self.db.get_setting("ems.source_sim", "1") != "0"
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
        self.cms_data = None
        self.cms_last_error = ""
        self.cms_stats = "成功 0 / 失败 0"
        self._pcs_dirty = True
        self.pcs_data = None
        self.pcs_last_error = ""
        self.pcs_stats = "成功 0 / 失败 0"
        self.last_plan_hour = -1
        self.last_plan_strategy = -1
        self.alarm_popup: Optional[AlarmPopupDialog] = None
        self._exit_authorized = False
        # 通信中断和设备故障分别跟踪，通信恢复本身不能证明所有故障都已解除。
        self._offline: set[tuple[str, str]] = set()
        self._device_alarms: dict[tuple[str, str], dict[str, str]] = {}

        # 用于记录防抖后的参数与手动功率变化，避免拖动/连点刷屏
        self._last_logged_manual_kw = self.core.manual_set_kw
        self._slider_start_hz = self.core.sim_hz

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
        # 测试或离线回放传入的控制核心已有初始状态，不能用用户的持久化参数覆盖。
        if core is None:
            self._load_saved_strategy()
            choice = self.db.get_setting(STRATEGY_CHOICE)
            self.core.strategy = STRATEGY_PLAN if choice == "plan" else STRATEGY_FREQ
        self._saved_strategy = self.core.strategy
        self._param_snapshot = self._capture_params()
        self._saved_params = self._param_snapshot.copy()
        self._saved_plan = self.core.plan_kw.copy()
        self._saved_controls = self._strategy_controls()
        self._sync_strategy_inputs()
        self._bind_events()
        self._apply_permissions()
        self._apply_theme(current_theme().key, persist=False)

        self.cms_worker = CmsPollingThread(
            config=self.cms_config,
            parent=self, stations=self.point_views["CMS"].stations,
        )
        self.cms_worker.polled.connect(self._on_cms_polled)
        self.cms_worker.probe_result.connect(self._on_probe_result)
        self.cms_worker.station_polled.connect(self._on_cms_station)
        self.cms_worker.start()

        self.pcs_worker = PcsPollingThread(config=self.pcs_config, parent=self, stations=self.point_views["PCS"].stations)
        self.pcs_worker.polled.connect(self._on_pcs_polled)
        self.pcs_worker.probe_result.connect(self._on_probe_result)
        self.pcs_worker.station_polled.connect(self._on_pcs_station)
        self.pcs_worker.start()

        self.timer = QTimer(self)
        # 定时器的毫秒数与 _on_tick 中的 step(0.1) 配套，调整周期时应同步核对积分和趋势时间轴。
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start()
        self.core.log(f"系统上电：{MODE_NAME[self.core.mode]}模式 / {STRATEGY_NAME[self.core.strategy]}")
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

    def _strategy_controls(self):
        return {key: getattr(self.core, key) for key in (*PARAM_WIDGETS, *EXTRA_LIMITS)}

    def _capture_params(self) -> dict[str, float]:
        """保存当前参数用于审计比较，频率死区保留三位小数，其余保留两位。"""
        c = self.core
        return {
            "SOC上限(%)": round(c.soc_max_pct, 2),
            "SOC下限(%)": round(c.soc_min_pct, 2),
            "最大功率(kW)": round(c.p_max_kw, 2),
            "死区(Hz)": round(c.deadband_hz, 3),
            "下垂(kW/Hz)": round(c.droop_k, 2),
            "连续确认周期数": c.confirm_cycles,
            "爬坡率(kW/s)": c.ramp_kw_per_sec,
        }

    def _load_saved_strategy(self) -> None:
        """整组校验后再恢复。开停机、手动模式及其功率不会随配置恢复。"""
        raw = self.db.get_setting(STRATEGY_SETTING)
        if not raw:
            return
        try:
            snapshot = json.loads(raw)
            params = {key: snapshot[key] for key in PARAM_WIDGETS}
            for key, (low, high) in EXTRA_LIMITS.items():
                value = snapshot.get(key, getattr(self.core, key))
                if type(value) not in (int, float) or not low <= value <= high:
                    raise ValueError
                if key == "confirm_cycles" and type(value) is not int:
                    raise ValueError
                params[key] = value
            plan = snapshot["plan_kw"]
            if not isinstance(plan, list) or len(plan) != 24:
                raise ValueError
            # 布尔值也是 Python 整数的子类。这里要求真正的有限数值，防止损坏的 JSON 被部分应用。
            if not all(type(x) in (int, float) and math.isfinite(x) for x in (*params.values(), *plan)):
                raise ValueError
            for key, widget in PARAM_WIDGETS.items():
                spin = self.w[widget]
                if not spin.minimum() <= params[key] <= spin.maximum():
                    raise ValueError
            if params["soc_min_pct"] >= params["soc_max_pct"]:
                raise ValueError
        except (ValueError, KeyError, TypeError, OverflowError):
            self.core.log("保存的策略参数或计划无效，已使用默认值", level=LEVEL_WARN)
            return
        for key, value in params.items():
            setattr(self.core, key, value)
        self.core.plan_kw = plan

    def _sync_strategy_inputs(self) -> None:
        """在连接编辑信号前回填仿真设定，避免把启动时的赋值记作用户操作。"""
        for key, widget in PARAM_WIDGETS.items():
            self.w[widget].setValue(getattr(self.core, key))
        self.w["st_strategy_freq"].setChecked(self.core.strategy == STRATEGY_FREQ)
        self.w["st_strategy_plan"].setChecked(self.core.strategy == STRATEGY_PLAN)
        self.w["ov_auto"].setChecked(self.core.mode == MODE_AUTO)
        self.w["ov_manual"].setChecked(self.core.mode == MODE_MANUAL)
        self.w["pcs_set"].setValue(self.core.manual_set_kw)
        self.w["st_sim_slider"].setValue(round(self.core.sim_hz * 100))
        self.w["io_fault"].setChecked(self.core.comm_fault)
        self.w["st_btn_save"].setText("保存参数与计划")
        self.w["st_btn_save"].setToolTip("编辑立即生效，保存后下次启动恢复参数和 24 小时计划。")

    def _log_op(
        self,
        module: str,
        action: str,
        target: str = "",
        detail: str = "",
        result: str = "成功",
    ) -> None:
        """以调用时的账号和角色记录操作，未登录时使用系统身份。"""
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
        """只有已启用的管理员和操作员可修改仿真、计划或 CMS 采集状态。"""
        return self.current_user is not None and self.current_user.enabled and self.current_user.can_control

    def _is_admin(self) -> bool:
        """核对当前账号已登录、仍启用且具有管理员角色。"""
        return self.current_user is not None and self.current_user.enabled and self.current_user.is_admin

    def _require_admin(self, action: str, target: str) -> bool:
        """检查通信配置和连接测试权限，拒绝时保留操作记录并提示原因。"""
        if self._is_admin():
            return True
        self._log_op("系统配置", action, target, "仅管理员可更改或测试串口配置", result="拒绝")
        self.settings_page.show_status("仅管理员可更改或测试串口配置。", "error")
        return False

    def _require_control(self, module: str, action: str, target: str = "") -> bool:
        """在操作入口再次检查控制权限，拒绝时记录审计和警告，调用方负责还原控件。"""
        if self._can_control():
            return True
        self._log_op(module, action, target, "只读角色无权执行控制操作", result="拒绝")
        self.core.log(f"权限拒绝：{action}（当前账号为只读权限）", level=LEVEL_WARN, source="AUTH")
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
        self._glass_backdrop = install_glass_backdrop(self.w["centralwidget"])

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
            for column in (0, 2, 3, 5):
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
            for column in (1, 4):
                header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)

        self._layout_cooling_page()

        plan = self.w["st_plan"]
        plan.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        plan.setItemDelegate(PlanDelegate(plan))
        self._parameter_wheel_filter = ParameterWheelFilter(self)
        for name in PARAM_WIDGETS.values():
            self.w[name].installEventFilter(self._parameter_wheel_filter)
        plan.setMouseTracking(True)
        plan.verticalHeader().setMinimumSectionSize(19)
        plan.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.w["stPlanBox"].layout().setContentsMargins(5, 13, 5, 5)
        plan.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        plan.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        self.hour_save = QPushButton("保存所选时段")
        self.hour_save.setToolTip("选择时间或功率单元格，仅保存对应小时的功率。")
        self.hour_save.clicked.connect(self._save_selected_hour)
        plan.currentCellChanged.connect(self._update_save_buttons)
        self.strategy_group = QButtonGroup(self)
        for key in ("st_strategy_freq", "st_strategy_plan"):
            self.strategy_group.addButton(self.w[key])
        self.w["stStrategy_vl"].addWidget(self.hour_save)
        self.w["st_strategy_hint"].setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.w["lbl_st_strategy"].setWordWrap(True)
        self.w["st_sim_val"].setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.w["st_sweep"].setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        for index, stretch in enumerate((3, 3, 4)):
            self.w["st_bottom"].setStretch(index, stretch)
        self.plan_chart = PlanChart()
        self.plan_chart.selected.connect(self._select_plan_hour)
        self.plan_chart.edit_requested.connect(lambda hour: self._select_plan_hour(hour, edit=True))
        self.w["stPlan_vl"].insertWidget(0, self.plan_chart, 1)
        self.w["stPlan_vl"].setStretch(1, 2)
        self.w["stPlan_vl"].setSpacing(3)
        self.w["stParams_gl"].setVerticalSpacing(2)
        self.w["pageStrategy_vl"].setSpacing(3)
        self.w["pageStrategy_vl"].setContentsMargins(12, 4, 12, 4)
        plan.setMinimumHeight(8 * plan.verticalHeader().minimumSectionSize() + 38)
        self.w["pageStrategy_vl"].setStretchFactor(self.w["stPlanBox"], 6)
        self.w["pageStrategy_vl"].setStretchFactor(self.w["stLogs"], 2)
        self.w["log"].setMinimumHeight(42)

        # 真实 PCS 为只读 04H 采集，模拟操作只在模拟页面显示。
        self.pcs_monitor = PcsMonitor(self.w["pagePCS"])
        self.w["pagePCS_vl"].insertWidget(1, self.pcs_monitor, 1)
        self._sync_pcs_mode()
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
        self.settings_page.bms_sim.clicked.connect(self._on_bms_sim)
        self.settings_page.freq_sim.clicked.connect(self._on_sim)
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
        nav8.setToolTip("串口配置、用户管理、模拟数据、主题配置、运行趋势与点表配置（Ctrl+9）")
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
        self.alarm_popup.btn_reset.setText("模拟故障复位")
        self.alarm_popup.btn_reset.setToolTip("仅复位 EMS 模拟通信故障，不向设备写入任何指令")
        self.alarm_popup.reset_requested.connect(self._cmd_clear_fault)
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

    def _layout_cooling_page(self) -> None:
        """左侧集中液冷参数，右侧集中消防和告警。"""
        ui = self.ui
        ui.cool_h.removeWidget(ui.coolRun)
        ui.cool_left.removeWidget(ui.coolFire)
        ui.cool_right.removeWidget(ui.coolSet)
        ui.cool_left.removeWidget(ui.cool_alarm_level)
        ui.cool_left.addWidget(ui.coolRun, 2)
        ui.cool_left.addWidget(ui.coolSet, 1)
        ui.cool_right.insertWidget(0, ui.coolFire, 4)
        ui.cool_right.setStretch(1, 3)
        ui.coolFire_vl.insertWidget(0, ui.cool_alarm_level)
        ui.cool_fire.setRowCount(11)
        ui.cool_alarm.setRowCount(8)
        ui.cool_left.setSpacing(4)
        ui.cool_right.setSpacing(4)
        ui.cool_h.setStretch(0, 4)
        ui.cool_h.setStretch(1, 5)
        ui.cool_alarm.setColumnCount(4)
        ui.cool_alarm.setColumnWidth(3, 60)
        ui.cool_alarm.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        ui.cool_alarm.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectItems)
        for box, title, table, labels in (
            (ui.coolFire, "消防系统", ui.cool_fire, ["监测项目", "状态"]),
            (ui.coolSet, "液冷运行设定", ui.cool_set, ["设定项目", "设定值"]),
            (ui.coolRun, "液冷运行数据", ui.cool_run, ["运行参数", "数值", "单位"]),
            (ui.coolAlarm, "液冷告警信息", ui.cool_alarm, ["告警项目", "数值"] * 2),
        ):
            box.setTitle(title)
            box.layout().setContentsMargins(6, 9, 6, 6)
            table.setHorizontalHeaderLabels(labels)
            table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
            table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
            height = ui.cms_data1.verticalHeader().defaultSectionSize()
            table.verticalHeader().setDefaultSectionSize(height)
            table.setMinimumHeight(height * table.rowCount() + max(32, table.horizontalHeader().sizeHint().height())
                                   + 2 * table.frameWidth())
            table.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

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

        fire = ["VOC预警","H2预警","烟感预警","火情已故障","灭火装置启动",
                "传感器1故障","温度传感器2异常","VOC传感器异常","CO传感器异常",
                "H2传感器异常","硬件故障"]
        t = self.w["cool_fire"]
        t.setRowCount(len(fire))
        for i, s in enumerate(fire):
            set_cell(t, i, 0, s); set_cell(t, i, 1, "●", _t().green)
        run = ["制冷点","加热点","制冷回差","加热回差","水泵档位适配","出水温度",
               "回水温度","环境温度","回水压力","出水压力","压缩机运行转速",
               "水泵运行状态","压缩机停机状态"]
        t = self.w["cool_run"]
        for i, s in enumerate(run):
            set_cell(t, i, 0, s)
            if i in (0, 1, 2, 3, 5, 6, 7):
                set_cell(t, i, 2, "℃")
        st = ["系统开关机","运行模式","控制温度适配","制冷点","加热点"]
        t = self.w["cool_set"]
        for i, s in enumerate(st):
            set_cell(t, i, 0, s)
            set_cell(t, i, 1, "—", _t().muted)
        al = ["出水高温","出水低温","出水温度传感器故障","回水温度传感器故障",
              "出水回水压差低","压缩机通信异常","系统高压设定","系统低压设定",
              "排气过热度设定","压缩机过载启动设定","压缩机启动频率设定",
              "压缩机蒸发压力设定","压缩机冷凝压力设定","环境温度传感器异常",
              "压缩机启动频率","缺相逆相故障"]
        t = self.w["cool_alarm"]
        t.setRowCount((len(al) + 1) // 2)
        for i, name in enumerate(al):
            group, row = divmod(i, t.rowCount())
            set_cell(t, row, 2 * group, name)
            set_cell(t, row, 2 * group + 1, "0", _t().muted)

        for table in (self.ui.cool_fire, self.ui.cool_set, self.ui.cool_alarm, self.ui.cool_run):
            for row in range(table.rowCount()):
                for column in range(1, table.columnCount()):
                    if table is self.ui.cool_alarm and column == 2:
                        continue
                    if table.item(row, column) is None:
                        set_cell(table, row, column, "")
                    table.item(row, column).setTextAlignment(Qt.AlignmentFlag.AlignCenter)

        comm = ["PCS通讯状态","BMS通讯状态","液冷通讯状态","DIO通讯状态",
                "消防通讯状态","除湿机通讯状态","水浸通讯状态","烟感通讯状态",
                "电网电表通讯状态", "CMS通讯状态"]
        self.w["io_comm"].setRowCount(len(comm))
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
        t = self.w["st_plan"]
        # 重建表格也会触发 cellChanged，填充期间阻断信号，避免换主题时误记一批用户修改。
        t.blockSignals(True)
        for hour, (row, val_col) in enumerate(PLAN_HOUR_CELLS):
            time_txt = f"{hour:02d}:00 - {(hour + 1) % 24:02d}:00"
            it_time = QTableWidgetItem(time_txt)
            it_time.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            it_time.setFlags(it_time.flags() & ~Qt.ItemFlag.ItemIsEditable)
            t.setItem(row, val_col - 1, it_time)
            it_val = QTableWidgetItem(_plan_text(self.core.plan_kw[hour]))
            it_val.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            it_val.setFlags(it_val.flags() | Qt.ItemFlag.ItemIsEditable)
            t.setItem(row, val_col, it_val)
        t.blockSignals(False)

    # ---------------- 事件绑定 ----------------
    def _bind_events(self):
        """连接主界面信号和槽函数。初始化期间只执行一次，避免一次点击重复触发操作。"""
        for i, b in enumerate(self.nav_buttons):
            # 点击信号自带 checked，页面索引用另一个默认参数固定，避免循环结束后都跳到最后一页。
            b.clicked.connect(lambda checked=False, idx=i: self._goto(idx))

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

        self.w["cms_btn"].clicked.connect(self._on_cms_collect)
        self.w["io_fault"].stateChanged.connect(self._on_comm_fault)

        self.w["st_strategy_save"].clicked.connect(self._save_strategy_choice)
        self.w["st_strategy_freq"].clicked.connect(lambda: self._set_strategy(STRATEGY_FREQ))
        self.w["st_strategy_plan"].clicked.connect(lambda: self._set_strategy(STRATEGY_PLAN))
        self.w["st_plan"].cellChanged.connect(self._on_plan_cell_changed)

        for key in PARAM_WIDGETS.values():
            self.w[key].valueChanged.connect(self._on_param)
        self.w["st_btn_edit"].setText("策略配置…")
        self.w["st_btn_edit"].clicked.connect(self._cmd_param_edit)
        self.w["st_btn_save"].clicked.connect(self._cmd_param_save)
        self.w["st_sweep"].stateChanged.connect(self._on_sweep)
        self.w["st_csv"].stateChanged.connect(self._on_csv)
        self.w["st_sim_slider"].valueChanged.connect(self._on_sim_slider)
        self.w["st_sim_slider"].sliderPressed.connect(self._on_sim_slider_pressed)
        self.w["st_sim_slider"].sliderReleased.connect(self._on_sim_slider_released)
        self.w["st_btn_clear"].clicked.connect(self._cmd_clear_log)

        # 用户账号菜单
        self.act_fullscreen.triggered.connect(self._toggle_fullscreen)
        self.act_logout.triggered.connect(self._on_logout)
        self.act_exit.triggered.connect(self._on_exit)

    # 需控制权限的控件清单（viewer 只读角色下禁用）
    CONTROL_WIDGET_KEYS = (
        "ov_pcs_sw", "ov_brk_sw", "ov_en_sw",
        "ov_auto", "ov_manual",
        "ov_btn_start", "ov_btn_stop", "ov_btn_reset",
        "pcs_btn_run", "pcs_btn_reset", "pcs_set",
        "cms_btn", "st_csv",
        "io_fault",
        "st_strategy_freq", "st_strategy_plan", "st_strategy_save",
        "st_soc_max", "st_soc_min", "st_pmax", "st_dead", "st_droop",
        "st_btn_edit", "st_btn_save", "st_btn_clear",
    )

    def _apply_permissions(self) -> None:
        """登录身份变化时同步各页面、菜单和已创建对话框的操作权限。"""
        u = self.current_user
        can_ctrl = self._can_control()

        for key in self.CONTROL_WIDGET_KEYS:
            w = self.w.get(key)
            if w is not None:
                w.setEnabled(can_ctrl)
        self._sync_cms_controls()
        self._sync_frequency_source()
        self.settings_page.set_user(u)
        self.settings_page.set_local_sources(self.bms_simulate, self.core.source_sim)

        plan_tbl = self.w["st_plan"]
        hint = "双击功率值编辑" if can_ctrl else "只读"
        self.w["stPlanBox"].setTitle(f"24 小时计划功率（kW） · 负值充电 / 正值放电 · {hint}")
        plan_tbl.setHorizontalHeaderLabels(["时间", "功率 (kW) · 双击编辑" if can_ctrl else "功率 (kW) · 只读"] * 3)
        plan_tbl.setEditTriggers(
            (QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
            if can_ctrl else QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self._update_save_buttons()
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
        if self.current_user is None or not self._is_admin():
            self._log_op("用户管理", "打开用户管理", "", "非管理员无权访问", result="拒绝")
            return
        self._flush_pending_operations()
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
        self._flush_pending_operations()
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
        self.last_plan_hour = -1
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
            self._log_op("系统设置", "切换界面主题", th.name, f"{prev.name} -> {th.name}")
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
        self._log_op("告警处理", "确认告警", f"{len(records)} 条", summary, "成功")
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
        # 先结算旧账号待写的变更，再隐藏主窗口并撤销权限。登录对话框运行时 Qt 仍会处理定时器。
        if not self.layout_controller.request_exit():
            return
        was_full = self.isFullScreen()
        previous = self.current_user
        self._flush_pending_operations()
        if previous is not None:
            self._log_op("认证", "退出登录", previous.username, f"{previous.display_name} 主动退出登录")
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
        """按堆叠页索引导航。日志页面在进入时重新查询，避免每个仿真周期都读数据库。"""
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
                (("CMS", self.cms_last_error), ("PCS", self.pcs_last_error)) if error
            ]
            if errors and self._probe_config is None:
                self.settings_page.show_status("    ".join(errors), "error")

    def _design_dashboard(self):
        page = self.settings_page.point_page
        if not self._is_admin() or not page.edit_mode.isChecked():
            return
        view = self.point_views[page.device.currentText()]
        view.toggle.setChecked(False)
        self._goto(("PCS", "BMS", "CMS").index(view.device) + 1)

    def _edit_settings_bits(self, row, column):
        view = self.point_views[self.settings_page.point_page.device.currentText()]
        self._edit_bit_definition(view, view.points[row].key)

    def _edit_pcs_bits(self, row, column):
        if column > 0 and (row or column <= 2):
            key = ("3x", STATUS_STARTS[column - 1] + row - 1)
            self._edit_bit_definition(self.point_views["PCS"], key)

    def _edit_bit_definition(self, view, key, bit=0):
        if not self._is_admin() or not self.layout_controller.session.editing:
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
            if not self._is_admin() or not self.layout_controller.session.editing:
                return
            changed = replace(point, bits=editor.bits, bit_sources=editor.bit_sources)
            points = [changed if p.key == key else p for p in view.points]
            if self._save_points(view, points, view.columns, keep_selection=key):
                self._refresh()
        finally:
            editor.deleteLater()

    def _edit_points(self, import_file=False, device=None, bit_key=None):
        page = self.settings_page.point_page
        if not self._is_admin() or not page.edit_mode.isChecked():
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
            if editor.exec() != QDialog.DialogCode.Accepted or not self._is_admin() or not page.edit_mode.isChecked():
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
        self._log_op("点表管理", "保存显示点表", view.device,
                     f"共 {len(points)} 项，显示 {len(view.displayed)} 项")
        return True

    def _sync_bms_mode(self) -> None:
        """没有 BMS 协议时，关闭模拟显示后不能把示例值当作设备读数。"""
        for name in ("bmsRun", "bmsState", "bmsFault", "bmsBatState", "g_bms_soc", "g_bms_soh"):
            self.w[name].setVisible(self.bms_simulate)
        source = "模拟数据" if self.bms_simulate else "模拟数据已关闭，尚未接入 BMS 采集"
        self.w["navBtn2"].setToolTip(source)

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
        self._log_op("系统配置", "保存BMS串口预设", "BMS", detail)
        self.settings_page.show_status(f"BMS 预设已保存：{detail}。协议未接入，不启动采集。", "ok")

    def _on_bms_sim(self, enabled: bool) -> None:
        if self._require_admin("切换BMS模拟数据", "BMS"):
            try:
                self.db.set_setting("bms.simulate", "1" if enabled else "0")
            except sqlite3.Error as exc:
                self.settings_page.show_status(f"BMS 模拟设置保存失败：{exc}", "error")
            else:
                self.bms_simulate = enabled
                self._sync_bms_mode()
                self._refresh()
                message = "BMS 模拟数据已开启" if enabled else "BMS 模拟数据已关闭"
                self._log_op("系统配置", "切换BMS模拟数据", "BMS", message)
                self.settings_page.show_status(message, "ok")
        self.settings_page.set_local_sources(self.bms_simulate, self.core.source_sim)

    def _sync_pcs_mode(self) -> None:
        """启用串口时只显示 PCS 读数，停采后才显示本地仿真操作区。"""
        real = self.pcs_config.collecting
        self.pcs_monitor.setVisible(real)
        for name in ("pcsRun", "pcsFault", "pcsSet", "pcsRunSet"):
            self.w[name].setVisible(not real)
        self.w["navBtn1"].setToolTip(
            "PCS  /  串口只读监测  ·  04H" if real else "PCS  /  模拟数据与控制"
        )

    # ---------------- 事件处理 ----------------
    def _on_tick(self):
        """每次定时回调推进仿真，并为趋势图和已启用的 CSV 记录各采样一次。"""
        c = self.core
        # 仿真按固定时间步长推进。切换配置也会调用 _refresh，因此 CSV 写入和趋势采样只能留在这里。
        c.step(0.1)
        self.cms_worker.set_hints(c.soc_pct, c.power_kw)
        self.w["trend_chart"].push(c.freq_hz, c.power_kw)
        if self.csv_file:
            try:
                self.writer.writerow([f"{c.runtime_sec:.3f}", f"{c.freq_hz:.4f}",
                                      f"{c.power_kw:.2f}", f"{c.soc_pct:.2f}", STATE_NAME[c.state], c.alarm])
                if c.tick % 50 == 0:
                    self.csv_file.flush()
            except (OSError, csv.Error) as exc:
                self._stop_csv(str(exc))
        self._refresh()

    def _cmd_run(self, value, module="总览"):
        """修改本地仿真的启停请求，下一周期由控制核心执行并重新计算功率。"""
        act = "启动系统" if value else "停机系统"
        if not self._require_control(module, act, "EMS主控"):
            return
        prev = "运行" if self.core.run else "停机"
        self.core.run = value
        self.core.log("系统启动" if value else "系统停机，功率回零")
        self._log_op(module, act, "EMS主控", f"状态：{prev} -> {'运行' if value else '停机'}")

    def _cmd_toggle_run(self):
        """从模拟 PCS 页切换同一个 EMS 仿真开关，审计记录保留操作来源。"""
        self._cmd_run(not self.core.run, module="PCS")

    def _cmd_reset_soc(self):
        """将仿真电池复位至 50% SOC，并记录原值。不会改写设备寄存器。"""
        if not self._require_control("总览", "复位SOC", "电池组"):
            return
        old_soc = self.core.soc_pct
        self.core.set_soc(50.0)
        self._log_op("总览", "复位SOC", "电池组", f"SOC：{old_soc:.1f}% -> 50.0%")

    def _cmd_clear_fault(self):
        """仅取消模拟通信故障注入。实际设备告警由新的有效响应判断是否恢复。"""
        if not self._require_control("PCS", "故障复位", "PCS/通信故障"):
            return
        had_fault = self.core.comm_fault or (self.core.alarm != 0)
        self.core.comm_fault = False
        self.w["io_fault"].blockSignals(True)
        self.w["io_fault"].setChecked(False)
        self.w["io_fault"].blockSignals(False)
        self.core.log("已复位 EMS 模拟通信故障")
        self._log_op("PCS", "故障复位", "系统故障", "清除故障状态" if had_fault else "无激活故障，执行复位")

    def _set_mode(self, mode, from_user=True):
        """同步手动与自动模式按钮，区分总览主动切换和修改手动功率触发的切换。"""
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
        """选择自动运行时的功率计算策略，手动模式下仍优先采用手动设定。"""
        if not self._require_control("充放电策略", "切换控制策略", STRATEGY_NAME[strategy]):
            self.w["st_strategy_freq"].setChecked(self.core.strategy == STRATEGY_FREQ)
            self.w["st_strategy_plan"].setChecked(self.core.strategy == STRATEGY_PLAN)
            return
        prev = self.core.strategy
        self.core.strategy = strategy
        self.w["st_strategy_save"].setText("保存策略 *" if strategy != self._saved_strategy else "保存策略")
        self.w["st_strategy_freq"].setChecked(strategy == STRATEGY_FREQ)
        self.w["st_strategy_plan"].setChecked(strategy == STRATEGY_PLAN)
        self.w["st_strategy_hint"].setText("当前策略：" + STRATEGY_NAME[strategy])
        self.core.log("控制策略切换为：" + STRATEGY_NAME[strategy])
        self._log_op(
            "充放电策略", "切换控制策略", "运行策略",
            f"{STRATEGY_NAME[prev]} -> {STRATEGY_NAME[strategy]}",
        )

    def _save_strategy_choice(self):
        strategy = self.core.strategy
        name = STRATEGY_NAME[strategy]
        if not self._require_control("充放电策略", "保存策略", name):
            return
        dialog = QMessageBox(self)
        dialog.setWindowTitle("确认保存策略")
        dialog.setText(f"下次启动时使用「{name}」策略吗？")
        dialog.setInformativeText("仅保存策略选择。未保存的参数和时段功率不会一起保存。")
        confirm = dialog.addButton("确认保存", QMessageBox.ButtonRole.AcceptRole)
        cancel = dialog.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        dialog.setDefaultButton(cancel)
        dialog.exec()
        dialog.deleteLater()
        if dialog.clickedButton() != confirm:
            return
        try:
            self.db.set_setting(STRATEGY_CHOICE, "plan" if strategy == STRATEGY_PLAN else "frequency")
        except sqlite3.Error as exc:
            self._log_op("充放电策略", "保存策略", name, str(exc), result="失败")
            QMessageBox.warning(self, "保存失败", "策略未保存，请重试。")
            return
        self._saved_strategy = strategy
        self.w["st_strategy_save"].setText("保存策略")
        self.core.log(f"已保存策略：{name}，下次启动自动恢复")
        self._log_op("充放电策略", "保存策略", name)

    def _on_plan_cell_changed(self, row, col):
        """按小时解析编辑后的功率值。无权限或输入无效时，恢复该时段原来的数值。"""
        if (row, col) not in PLAN_HOUR_CELLS:
            return
        table = self.w["st_plan"]
        hour = PLAN_HOUR_CELLS.index((row, col))
        old = self.core.plan_kw[hour]
        item = table.item(row, col)
        if item is None:
            return
        value = old
        if self._require_control("充放电策略", "修改计划功率", f"{hour:02d}:00"):
            try:
                value = float(item.text())
                if not math.isfinite(value):
                    raise ValueError
            except (ValueError, OverflowError):
                value = old
                self.core.log(f"{hour:02d}:00 计划功率输入无效，保留 {_plan_text(old)} kW", level=LEVEL_WARN)
        # 格式化或回退原值也会改变单元格文本，阻断信号以防递归处理同一次编辑。
        with QSignalBlocker(table):
            item.setText(_plan_text(value))
        if value == old:
            return
        self.core.plan_kw[hour] = value
        self._update_save_buttons()
        self.core.log(f"{hour:02d}:00 时段计划功率设为 {_plan_text(value)} kW")
        self._log_op(
            "充放电策略", "修改计划功率",
            f"{hour:02d}:00-{(hour + 1) % 24:02d}:00",
            f"{_plan_text(old)} kW -> {_plan_text(value)} kW",
        )

    def _highlight_plan_hour(self, hour):
        """只改变当前时段的颜色。传入 -1 时取消所有高亮，不修改计划功率。"""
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
        """记录接线图中某一类模拟开关的投退请求，无操作权限时恢复按钮状态。"""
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
        run = self.core.run and self.core.state != ST_FAULT
        given = {kind: self.w[key].isChecked() for key, kind in self.SW_KIND.items()}
        return {(row, kind): bool(run and given[kind])
                for row in range(3) for kind in ("qs", "qf", "km")}

    def _on_cms_collect(self):
        """用系统配置中已生效的参数启停 CMS 采集。"""
        if not self._require_control("CMS", "启停CMS采集", "CMS采集"):
            return
        config = replace(self.cms_config, collecting=not self.cms_config.collecting)
        if not self._commit_cms_config(config):
            self._sync_cms_controls()
            return
        source = "模拟" if config.simulate else f"串口 {config.port}"
        action = "启动" if config.collecting else "停止"
        self.core.log(f"CMS 采集{action}（{source}）", source="CMS")
        self._log_op("CMS", action + "采集", "CMS采集", f"数据源：{source}")

    def _sync_cms_controls(self) -> None:
        """监测页只展示当前数据源，避免启停采集时意外改写端口。"""
        config = self.cms_config
        source = "模拟数据" if config.simulate else f"{config.port} / 站 {config.slave_id} / {config.baudrate} 8N1"
        label = self.w["cms_source"]
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setToolTip(source)
        label.setText("数据源：" + label.fontMetrics().elidedText(source, Qt.TextElideMode.ElideMiddle, 460))
        self.w["cms_btn"].setText("停止采集" if config.collecting else "开始采集")

    def _prepare_serial_config(self, config: CmsConfig | PcsConfig, *, test: bool = False) -> bool:
        """先检查端口占用，只有正式应用的配置才写入数据库。"""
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
        self.cms_data = None
        self.cms_last_error = ""
        self.cms_stats = "成功 0 / 失败 0"
        self._sync_cms_controls()
        self._refresh()
        return True

    def _on_cms_settings_applied(self, config: object) -> None:
        """接收管理员提交的 CMS 配置，应用成功后分别写入系统日志和操作日志。"""
        if not isinstance(config, CmsConfig) or not self._require_admin("保存CMS通信配置", "CMS"):
            return
        if not self._commit_cms_config(config):
            return
        source = "模拟数据源" if config.simulate else f"真实串口 {config.port}"
        detail = (
            f"{source}，从站 {config.slave_id}，波特率 {config.baudrate}，超时 {config.timeout_s:.1f}s，"
            f"轮询 {config.interval_ms}ms，采集{'开启' if config.collecting else '停止'}"
        )
        self.core.log(f"CMS 配置已更新：{detail}", source="CMS")
        self._log_op("系统配置", "保存CMS通信配置", "CMS", detail)
        self.settings_page.show_status(f"CMS 配置已保存并应用：{detail}。", "ok")

    def _commit_pcs_config(self, config: PcsConfig) -> bool:
        """配置生效后清空上一次的 PCS 读数和计数，切换监测或仿真页面。"""
        if not self._prepare_serial_config(config):
            return False
        self.pcs_config = config
        self.settings_page.update_device_summary()
        self._station_frames["PCS"].clear()
        self.pcs_worker.configure(config, stations=self.point_views["PCS"].stations)
        self._pcs_dirty = True
        self.pcs_data = None
        self.pcs_last_error = ""
        self.pcs_stats = "成功 0 / 失败 0"
        self._sync_pcs_mode()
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
        self._log_op("系统配置", "保存PCS通信配置", "PCS", detail)
        self.settings_page.show_status(f"PCS 配置已保存：{detail}。", "ok")

    def _on_cms_disconnect_requested(self) -> None:
        if not self._require_admin("断开CMS连接", "CMS"):
            return
        if not self._commit_cms_config(replace(self.cms_config, collecting=False)):
            return
        self.settings_page.collecting_check.setChecked(False)
        self.core.log("CMS 停止采集请求已提交", source="CMS")
        self._log_op("系统配置", "断开CMS连接", "CMS", "已请求停止采集")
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
        self._log_op("系统配置", "断开PCS连接", "PCS", f"已请求断开 {config.port}")
        self.settings_page.show_status(
            f"正在释放 {config.port}。配置已保留，重新启用采集并保存即可连接。", "ok",
        )

    def _on_cms_test_requested(self, config: object) -> None:
        """按表单中的 CMS 数据源测试一次。模拟测试不会访问真实设备。"""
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
        source = "模拟数据源" if result.simulate else f"串口 {result.port} · 从站 {station}"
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

    def _on_pcs_polled(self, result: PcsPollResult) -> None:
        """接收当前配置的完整 PCS 响应，异常帧按通信中断处理，保留既有故障状态。"""
        # 工作线程发出的信号可能仍在 Qt 事件队列中。仅比较端口名无法识别同一端口的重启。
        if (self._closing or not self.pcs_config.collecting or not result.collecting
                or result.revision != self.pcs_worker.revision or result.port != self.pcs_config.port):
            return
        self._pcs_dirty = True
        self.pcs_data = result.data
        self.pcs_last_error = result.error
        if self.pcs_data is not None and (not self.pcs_data.comm_ok or len(self.pcs_data.raw) != PCS_REG_COUNT):
            self.pcs_data = None
            self.pcs_last_error = result.error or "PCS 响应数据无效"
        self.pcs_stats = f"成功 {result.ok_count} / 失败 {result.fail_count}"
        endpoint = result.port if self.pcs_config.slave_id == 1 else f"{result.port} · 站 {self.pcs_config.slave_id}"
        self._update_device_alarms("PCS", endpoint, self.pcs_data, self.pcs_last_error)

    def _on_cms_polled(self, result: CmsPollResult) -> None:
        """核对 CMS 配置版本、端口和采集源，防止模拟数据覆盖真实串口读数。"""
        if (self._closing or not self.cms_config.collecting
                or result.revision != self.cms_worker.revision or result.port != self.cms_config.port
                or result.simulate != self.cms_config.simulate):
            return
        self._cms_dirty = True
        self.cms_data = result.data
        self.cms_last_error = result.error
        # 缺少寄存器的帧无法证明告警位已清零，必须先验证完整性。
        if self.cms_data is not None and (not self.cms_data.comm_ok or len(self.cms_data.raw) != len(POINTS)):
            self.cms_data = None
            self.cms_last_error = result.error or "CMS 响应数据无效"
        self.cms_stats = f"成功 {result.ok_count} / 失败 {result.fail_count}"
        endpoint = "模拟" if result.simulate else result.port
        if self.cms_config.slave_id != 1:
            endpoint += f" · 站 {self.cms_config.slave_id}"
        self._update_device_alarms("CMS", endpoint, self.cms_data, self.cms_last_error)

    def _update_device_alarms(
        self, source: str, port: str, data: CmsData | PcsData | None, error: str,
    ) -> None:
        """每个数据源独立做边沿检测。只有同一设备新的有效帧才能证实恢复。"""
        endpoint = (source, port)
        comm = f"{source} 通信中断 [{port}]"
        # 无数据时只处理断线告警，保留上次有效帧的设备故障集合，避免制造恢复事件。
        if data is None:
            if endpoint not in self._offline:
                self._offline.add(endpoint)
                self.core.log(f"{comm}（{error or '无响应'}）", level=LEVEL_ALARM, source=source)
            return
        current = {}
        if isinstance(data, CmsData):
            if data.value(0) in (3, 4):
                level = LEVEL_ALARM if data.value(0) == 4 else LEVEL_WARN
                current[f"CMS 运行状态为{data.run_state} [{port}]"] = level
            for bits, names, kind, level in (
                (data.warn_bits, WARN_BITS, "预警", LEVEL_WARN),
                (data.alarm_bits, ALARM_BITS, "报警", LEVEL_ALARM),
            ):
                for bit, name in enumerate(names):
                    if bits & (1 << bit):
                        current[f"CMS {kind} BIT{bit}：{name} [{port}]"] = level
            if data.fault_code:
                current[f"CMS 故障码 {data.fault_code}：{data.fault_text} [{port}]"] = LEVEL_ALARM
        else:
            # 同一名称可能出现在多个单元甚至同一字的不同位上，地址和位号都要参与匹配。
            for (address, bit), name in data.active_faults().items():
                device = REGISTERS_BY_ADDRESS[address].device
                current[f"PCS {device} R{address} BIT{bit}：{name} [{port}]"] = LEVEL_ALARM

        previous = self._device_alarms.get(endpoint, {})
        if previous == current and endpoint not in self._offline:
            return
        popup = self.alarm_popup
        # 一帧可同时改变多个故障位。每个变化独立记日志，表格和卡片待整帧处理完成后统一刷新。
        with popup.batch_updates(self.alarm_notifications.max_visible) if popup else nullcontext():
            if endpoint in self._offline:
                self._offline.remove(endpoint)
                self.core.log(f"{source} 通信已恢复 [{port}]", source=source)
                if popup is not None:
                    popup.mark_cleared(f"{source}:{comm}")
            for message, level in current.items():
                if message not in previous:
                    self.core.log(message, level=level, source=source)
            for message in previous:
                if message not in current:
                    self.core.log(f"告警恢复：{message}", source=source)
                    if popup is not None:
                        popup.mark_cleared(f"{source}:{message}")
        self._device_alarms[endpoint] = current

    def _on_manual_power(self, value):
        """修改模拟功率会同时进入手动模式。设定即时生效，操作记录延迟合并。"""
        if not self._can_control():
            return
        self.core.manual_set_kw = value
        if self.core.mode != MODE_MANUAL:
            self._set_mode(MODE_MANUAL, from_user=False)
        self._manual_log_timer.start()

    def _flush_manual_power_log(self):
        """将一段连续调节合并为从上次记录值到最新值的一次操作。"""
        cur = self.core.manual_set_kw
        if abs(cur - self._last_logged_manual_kw) > 1e-6:
            old = self._last_logged_manual_kw
            self._last_logged_manual_kw = cur
            self._log_op("PCS", "手动功率设定", "手动设定值", f"{old:.1f} kW -> {cur:.1f} kW")

    def _on_comm_fault(self, state):
        """切换仿真故障注入，用于演示停机和告警，不关闭实际串口。"""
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
        """选择模拟频率源或硬件占位接口。当前硬件接口固定返回 50 Hz。"""
        on = bool(state)
        if self._require_control("系统配置", "切换频率源", "频率源"):
            try:
                self.db.set_setting("ems.source_sim", "1" if on else "0")
            except sqlite3.Error as exc:
                message = f"频率源保存失败：{exc}"
                self.settings_page.show_status(message, "error")
                self.core.log(message, level=LEVEL_WARN)
            else:
                self.core.source_sim = on
                desc = "模拟频率源" if on else "硬件采集（占位接口返回 50Hz）"
                self.core.log(f"频率源：{desc}")
                self._log_op("系统配置", "切换频率源", "频率源", f"切换为 {desc}")
                self.settings_page.show_status(f"频率源已保存：{desc}", "ok")
        self._sync_frequency_source()
        self.settings_page.set_local_sources(self.bms_simulate, self.core.source_sim)

    def _sync_frequency_source(self) -> None:
        simulated = self.core.source_sim
        self.w["st_source"].setText("频率源：模拟" if simulated else "频率源：50 Hz 占位")
        editable = simulated and self._can_control()
        with QSignalBlocker(self.w["st_sweep"]):
            self.w["st_sweep"].setChecked(simulated and self.core.auto_sweep)
        self.w["st_sweep"].setEnabled(editable)
        self.w["st_sim_slider"].setEnabled(editable)

    def _on_sweep(self, state):
        """切换模拟扫频演示，界面开关与核心状态保持一致。"""
        on = bool(state)
        if not self.core.source_sim or not self._require_control("充放电策略", "切换自动扫频", "自动扫频"):
            self._sync_frequency_source()
            return
        self.core.auto_sweep = on
        self.core.log("自动扫频演示开启" if on else "自动扫频演示关闭")
        self._log_op("充放电策略", "自动扫频演示", "扫频开关", "开启" if on else "关闭")

    def _on_sim_slider_pressed(self):
        """保存拖动开始时的频率，供释放滑块时生成一条变化记录。"""
        self._slider_start_hz = self.core.sim_hz

    def _on_sim_slider(self, value):
        """滑块每格代表 0.01 Hz，手动调节会关闭自动扫频以保留输入值。"""
        if not self.core.source_sim or not self._can_control():
            return
        self.core.sim_hz = value / 100.0
        if self.core.auto_sweep:
            self.core.auto_sweep = False
            self.w["st_sweep"].blockSignals(True)
            self.w["st_sweep"].setChecked(False)
            self.w["st_sweep"].blockSignals(False)

    def _on_sim_slider_released(self):
        """仅在频率发生实际变化时记录拖动前后的值。"""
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
        """校验 SOC 上下限后同步所有参数，使本次编辑立即用于仿真。"""
        if not self._can_control():
            return
        if self.w["st_soc_min"].value() >= self.w["st_soc_max"].value():
            for key in ("soc_min_pct", "soc_max_pct"):
                spin = self.w[PARAM_WIDGETS[key]]
                with QSignalBlocker(spin):
                    spin.setValue(getattr(self.core, key))
            self.core.log("SOC 下限必须低于上限，已保留原值", level=LEVEL_WARN)
            return
        for key, widget in PARAM_WIDGETS.items():
            setattr(self.core, key, self.w[widget].value())
        self._update_save_buttons()
        self._param_log_timer.start()

    def _flush_param_log(self):
        """按界面显示精度比较参数快照，合并记录变化的字段。"""
        now = self._capture_params()
        diffs = [f"{k}: {self._param_snapshot[k]} -> {now[k]}" for k in now if now[k] != self._param_snapshot[k]]
        if diffs:
            self._param_snapshot = now
            self._log_op("充放电策略", "修改控制参数", "SOC/下垂参数", "；".join(diffs))

    def _cmd_param_edit(self):
        if not self._require_control("充放电策略", "进入策略配置", "参数与计划"):
            return
        controls = {key: self.w[name] for key, name in PARAM_WIDGETS.items()}
        dialog = StrategyDialog(self, self.core, controls, self._parameter_wheel_filter)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or not self._can_control():
                return
            values = dialog.values()
            for key, field in controls.items():
                with QSignalBlocker(field):
                    field.setValue(values[key])
            if self.core.confirm_cycles != values["confirm_cycles"]:
                self.core.dev_count = 0
            for key in EXTRA_LIMITS:
                setattr(self.core, key, values[key])
            self._on_param()
            for hour, value in enumerate(dialog.plan):
                if value != self.core.plan_kw[hour]:
                    row, col = PLAN_HOUR_CELLS[hour]
                    self.w["st_plan"].item(row, col).setText(_plan_text(value))
            self._flush_param_log()
            self.core.log("策略配置已应用到本次仿真，未下发 PCS")
        finally:
            dialog.deleteLater()

    def _select_plan_hour(self, hour: int, edit: bool = False):
        table = self.w["st_plan"]
        row, col = PLAN_HOUR_CELLS[hour]
        table.setCurrentCell(row, col)
        if edit and self._can_control():
            table.editItem(table.item(row, col))

    def _selected_hour(self) -> int | None:
        table = self.w["st_plan"]
        if table.currentRow() < 0 or table.currentColumn() < 0:
            return None
        return (table.currentColumn() // 2) * 8 + table.currentRow()

    def _update_save_buttons(self):
        hour = self._selected_hour()
        self.plan_chart.set_plan(self.core.plan_kw, hour)
        self.hour_save.setText("保存所选时段" if hour is None else
                               f"保存所选时段  {hour:02d}:00 – {(hour + 1) % 24:02d}:00")
        self.hour_save.setEnabled(self._can_control() and hour is not None)
        dirty = self._saved_plan != self.core.plan_kw or self._saved_params != self._capture_params()
        self.w["st_btn_save"].setText("保存参数与计划 *" if dirty else "保存参数与计划")

    def _save_selected_hour(self):
        hour = self._selected_hour()
        if hour is not None:
            self._save_strategy(hour)

    def _confirm_strategy_save(self, params: dict[str, float], plan: list[float], selected: int | None) -> bool:
        rows = [(name, self._saved_params[name], value) for name, value in params.items()
                if value != self._saved_params[name]]
        for hour, (old, new) in enumerate(zip(self._saved_plan, plan)):
            if old != new or hour == selected:
                rows.append((f"{hour:02d}:00 – {(hour + 1) % 24:02d}:00 (kW)", old, new))

        dialog = QDialog(self)
        dialog.setWindowTitle("确认保存所选时段" if selected is not None else "确认保存参数与计划")
        dialog.setMinimumWidth(500)
        layout = QVBoxLayout(dialog)
        layout.setSpacing(12)
        prompt = (f"共修改 {len(rows)} 项，请核对后保存。" if rows else
                  "没有新的修改，仍要保存当前参数与 24 小时计划吗？")
        if selected is not None:
            prompt = "仅保存以下时段的功率，其他时段和控制参数的修改不会一起保存。"
        layout.addWidget(QLabel(prompt))
        if rows:
            table = QTableWidget(len(rows), 3)
            table.setHorizontalHeaderLabels(["参数 / 计划时段", "原值", "新值"])
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            table.verticalHeader().hide()
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            table.setFixedHeight(table.horizontalHeader().sizeHint().height()
                                 + min(len(rows), 10) * table.rowHeight(0) + 6)
            for row, (label, old, new) in enumerate(rows):
                for col, text in enumerate((label, _plan_text(old), _plan_text(new))):
                    item = QTableWidgetItem(text)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    table.setItem(row, col, item)
            layout.addWidget(table)
        layout.addWidget(QLabel("修改已在本次运行中生效。保存后下次启动会自动恢复，取消不会撤销修改。"))
        buttons = QDialogButtonBox()
        cancel = buttons.addButton("取消", QDialogButtonBox.ButtonRole.RejectRole)
        save = buttons.addButton("确认保存", QDialogButtonBox.ButtonRole.AcceptRole)
        save.setObjectName("btnPrimary")
        cancel.setDefault(True)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        return accepted

    def _cmd_param_save(self):
        self._save_strategy(None)

    def _save_strategy(self, hour: int | None):
        """单时段保存以最近一次成功保存的配置为基础，避免写入其他草稿。"""
        action = "保存控制参数" if hour is None else "保存时段功率"
        target = "参数与计划" if hour is None else f"{hour:02d}:00 – {(hour + 1) % 24:02d}:00"
        if not self._require_control("充放电策略", action, target):
            return
        self._flush_param_log()
        if hour is None:
            snap = self._capture_params()
            controls = self._strategy_controls()
            plan = self.core.plan_kw.copy()
            summary = "，".join(f"{k}={v}" for k, v in snap.items())
        else:
            snap = self._saved_params
            controls = self._saved_controls
            plan = self._saved_plan.copy()
            plan[hour] = self.core.plan_kw[hour]
            summary = f"{_plan_text(self._saved_plan[hour])} → {_plan_text(plan[hour])} kW"
        if not self._confirm_strategy_save(snap, plan, hour):
            return
        try:
            snapshot = {**controls, "plan_kw": plan}
            self.db.set_setting(STRATEGY_SETTING, json.dumps(snapshot, allow_nan=False))
        except (ValueError, sqlite3.Error) as exc:
            self.core.log(f"保存{target}失败：{exc}", level=LEVEL_ERROR)
            self._log_op("充放电策略", action, target, str(exc), result="失败")
            QMessageBox.warning(self, "保存失败", f"{target}未保存，请重试。")
            return
        self._saved_params = snap
        self._saved_controls = controls
        self._saved_plan = plan
        self._update_save_buttons()
        self.core.log(f"已保存{target}，下次启动自动恢复")
        self._log_op("充放电策略", action, target, summary)

    def _on_csv(self, state):
        """按追加模式记录仿真采样，仅在空文件中写表头。打开失败时恢复控件状态。"""
        if not self._require_control("充放电策略", "切换CSV记录", "ems_data.csv"):
            with QSignalBlocker(self.w["st_csv"]):
                self.w["st_csv"].setChecked(self.csv_file is not None)
            return
        if state and self.csv_file is None:
            path = DATA_DIR / "ems_data.csv"
            try:
                DATA_DIR.mkdir(parents=True, exist_ok=True)
                self.csv_file = path.open("a", newline="", encoding="utf-8-sig")
                self.writer = csv.writer(self.csv_file)
                # 重新启用记录时沿用原文件。time_s 从本次进程的仿真开始计时，跨启动可能重新从零计时。
                if self.csv_file.tell() == 0:
                    self.writer.writerow(["time_s", "freq_hz", "power_kw", "soc_pct", "state", "alarm"])
                    self.csv_file.flush()
            except (OSError, csv.Error) as exc:
                self._stop_csv(str(exc))
                return
            self.core.log("开始追加记录 ems_data.csv")
            self._log_op("充放电策略", "开始CSV记录", "ems_data.csv", f"追加写入 {path}")
        elif not state and self.csv_file is not None:
            self._stop_csv()

    def _stop_csv(self, error: str = "") -> None:
        """解除文件引用并关闭采样文件，统一处理主动停止和磁盘错误。"""
        file, self.csv_file = self.csv_file, None
        if file is not None:
            try:
                file.close()
            except OSError as exc:
                error = error or str(exc)
        with QSignalBlocker(self.w["st_csv"]):
            self.w["st_csv"].setChecked(False)
        if error:
            self.core.log(f"CSV 记录失败，已停止：{error}", level=LEVEL_ERROR)
            self._log_op("充放电策略", "CSV记录", "ems_data.csv", error, result="失败")
        else:
            self.core.log("停止记录")
            self._log_op("充放电策略", "停止CSV记录", "ems_data.csv", "关闭运行数据记录文件")

    def _cmd_clear_log(self):
        """清空核心中的实时消息缓存并刷新显示，SQLite 历史记录保留。"""
        if not self._require_control("充放电策略", "清空界面日志", "实时日志框"):
            return
        self.core.events.clear()
        self.last_event_seq = -1
        self.w["log"].clear()
        self.core.log("实时显示日志已清空（历史日志保留在 SQLite 数据库中）")
        self._log_op("充放电策略", "清空界面日志", "实时日志框", "清空页面显示缓存，不影响数据库记录")

    # ---------------- 数据刷新 ----------------
    def _refresh_pcs_display(self, c, volt: float) -> None:
        """串口模式只消费新快照，模拟模式按当前仿真值刷新测量表和故障表。"""
        view = self.point_views["PCS"]
        table = self.w["pcs_table"]
        if self.pcs_config.collecting:
            if view.original.isVisible() or view.isVisible():
                raw = self.pcs_data.raw if self.pcs_data else []
                self._display_channel(view, self.pcs_config, raw, "串口在线" if raw else "串口无数据")
            if self._pcs_dirty:
                self.pcs_monitor.display(
                    self.pcs_config.port, self.pcs_data, self.pcs_last_error, self.pcs_stats, view.canvas.sources,
                )
                self._pcs_dirty = False
            return

        # 模拟页按三相均分、功率因数为 1 估算电流幅值。充放电方向由有功功率的符号表示。
        current = abs(c.power_kw) * 1000.0 / (3.0 * volt)
        values = [volt, volt, volt, current, current, current, c.power_kw, 0.0, c.freq_hz]
        if view.original.isVisible() or view.isVisible():
            registers = {}
            for address, value in zip((1, 2, 3, 4, 5, 6, 7, 8, 10), values):
                word = round(value / REGISTERS_BY_ADDRESS[address].scale)
                if -32768 <= word <= 32767:
                    registers["3x", address] = word
            if self.pcs_config.slave_id in view.stations:
                registers.update({(a, i, self.pcs_config.slave_id): v for (a, i), v in registers.items()})
            view.display(registers, "本地仿真")
        units = ["V", "V", "V", "A", "A", "A", "kW", "kVar", "Hz"]
        names = [
            "输出A相电压", "输出B相电压", "输出C相电压", "输出A相电流", "输出B相电流",
            "输出C相电流", "输出总有功功率", "输出总无功功率", "电网频率",
        ]
        for row, (name, value, unit) in enumerate(zip(names, values, units)):
            set_cell(table, row, 0, name)
            set_cell(table, row, 1, f"{value:.3f}" if row == 8 else f"{value:.2f}")
            set_cell(table, row, 2, unit)
        self.w["led_pcs_run"].set_on(c.state in (ST_CHARGE, ST_DISCHARGE))
        self.w["led_pcs_run"].setToolTip("")

    def _refresh_cms_display(self) -> None:
        """刷新 CMS 测量、状态字和统计。无有效数据时显示未知，避免把断线误判为正常。"""
        import time as _time
        # 两张表各容纳 10 个点。有效帧与无数据分支必须沿用同一套行号映射。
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
            self.ui.cms_state.setToolTip(f"故障代码: {d.fault_code}  {d.fault_text}")
            wb, ab = d.warn_bits, d.alarm_bits
            # 左侧三列显示 BIT0～7，右侧三列显示 BIT8～15。预警字与报警字各用自己的名称表。
            for row in range(8):
                for column, bit in ((0, row), (3, row + 8)):
                    w_on = bool(wb & (1 << bit))
                    a_on = bool(ab & (1 << bit))
                    set_cell(self.w["cms_warn"], row, column, f"BIT{bit}")
                    set_cell(self.w["cms_warn"], row, column + 1, WARN_BITS[bit])
                    set_indicator(self.w["cms_warn"], row, column + 2, w_on, "预警" if w_on else "正常")
                    set_cell(self.w["cms_alarm"], row, column, f"BIT{bit}")
                    set_cell(self.w["cms_alarm"], row, column + 1, ALARM_BITS[bit])
                    set_indicator(self.w["cms_alarm"], row, column + 2, a_on, "报警" if a_on else "正常")
            detail = (
                f"数据源: {'模拟' if d.source == 'simulate' else '真实串口 ' + self.cms_config.port}"
                f"   {_time.strftime('%H:%M:%S', _time.localtime(d.timestamp))}"
                f"   {self.cms_stats}"
            )
        else:
            # 等待首帧、主动停采和实际通信中断都没有读数，只有最后一种情况需显示故障色。
            is_collecting = self.cms_config.collecting
            failed = is_collecting and bool(self.cms_last_error)
            state_text = "通信中断" if failed else ("等待响应" if is_collecting else "采集已停止")
            self.ui.cms_state.setToolTip("")
            self.w["cms_state"].setText(state_text)
            self.w["cms_state"].setStyleSheet(
                f"color:{_t().red if failed else _t().muted};font-size:24px;font-weight:bold"
            )
            mode = "模拟数据" if self.cms_config.simulate else f"真实串口 {self.cms_config.port}"
            reason = self.cms_last_error or (
                "请启动采集" if not is_collecting else "等待设备响应"
            )
            detail = f"{mode} | {reason} | {self.cms_stats}"
            for i, (name, unit, _signed, _decimals) in enumerate(POINTS):
                table = self.w["cms_data1"] if i < 10 else self.w["cms_data2"]
                row = i if i < 10 else i - 10
                set_cell(table, row, 0, name)
                set_cell(table, row, 1, "—", _t().muted)
                set_cell(table, row, 2, unit)
            for row in range(8):
                for column, bit in ((0, row), (3, row + 8)):
                    set_cell(self.w["cms_warn"], row, column, f"BIT{bit}")
                    set_cell(self.w["cms_warn"], row, column + 1, WARN_BITS[bit])
                    set_indicator(self.w["cms_warn"], row, column + 2, None, "未知")
                    set_cell(self.w["cms_alarm"], row, column, f"BIT{bit}")
                    set_cell(self.w["cms_alarm"], row, column + 1, ALARM_BITS[bit])
                    set_indicator(self.w["cms_alarm"], row, column + 2, None, "未知")
        # 自定义位名称只影响显示，预警和报警仍由协议掩码决定。
        sources = self.point_views["CMS"].canvas.sources
        for offset, key in ((17, "cms_warn"), (18, "cms_alarm")):
            source = sources.get(("4x", CMS_START + offset))
            if not source or not source[0].bits:
                continue
            table = self.w[key]
            for bit, name, low, high, _ in source[1]:
                row, col = bit % 8, 3 * (bit // 8)
                set_cell(table, row, col + 1, name)
                if d is not None:
                    table.item(row, col + 2).setToolTip(high if d.raw[offset] & (1 << bit) else low)
        self.w["cms_stat"].setToolTip(detail)
        self.w["cms_stat"].setText(f"采集: {self.cms_stats}")

    def _refresh(self):
        """将当前状态同步到各页面，不推进仿真、不写采样文件、不主动读串口。"""
        import time as _time
        c = self.core
        self.w["clock"].setText(_time.strftime("%Y-%m-%d  %H:%M:%S"))

        st_name = STATE_NAME[c.state]
        issues = [alarm_text(c.alarm)] if c.alarm else []
        has_alarm = bool(c.alarm)
        # 持久化失败时直接在状态栏提示，避免将同一错误不断写回故障队列。
        if self.db.write_error:
            issues.insert(0, "部分日志写入失败，请查看日志管理")
            has_alarm = True
        for source, config, port, error in (
            ("PCS", self.pcs_config, self.pcs_config.port, self.pcs_last_error),
            ("CMS", self.cms_config, "模拟" if self.cms_config.simulate else self.cms_config.port, self.cms_last_error),
        ):
            if not config.collecting:
                continue
            active = self._device_alarms.get((source, port), {})
            if error:
                issues.append(f"{source} 通信中断")
                has_alarm = True
            elif active:
                issues.append(f"{source} 告警 {len(active)} 条")
                has_alarm |= LEVEL_ALARM in active.values()
        message = "  ".join(issues) if issues else (c.events[-1] if c.events else "系统就绪")
        text = f"仿真 {st_name}  f={c.freq_hz:.3f}Hz  P={c.power_kw:.2f}kW  SOC={c.soc_pct:.1f}%  {message}"
        status = self.w["status"]
        status.setToolTip(text)
        status.setText(status.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, status.width()))
        color = _t().red if has_alarm else (_t().yellow if issues else _t().green)
        style = f"color:{color};font-size:12px"
        if status.styleSheet() != style:
            status.setStyleSheet(style)

        # 总览
        volt = 230.0 + 0.8 * (c.freq_hz - 50.0)
        self.w["ov_power"].setText(f"{c.power_kw:.2f} kW")
        sw_states = self._switch_states()
        for key, kind in (("ov_pcs_txt","km"),("ov_brk_txt","qf"),("ov_en_txt","qs")):
            on = bool(sw_states[(0, kind)])
            v = self.w[key]
            v.setText("ON" if on else "OFF")
            v.setStyleSheet(f"color:{_t().green if on else _t().red};font-weight:bold")
        self.w["led_run"].set_on(c.run and not has_alarm)
        self.w["led_charge"].set_on(c.state == ST_CHARGE)
        self.w["led_discharge"].set_on(c.state == ST_DISCHARGE)
        self.w["led_fault"].set_on(c.state == ST_FAULT or has_alarm)
        # 串口模式下 CMS 和 PCS 各自使用采集结果。其他模拟状态灯跟随 EMS 的通信故障注入。
        comm_ok = not bool(c.alarm & ALARM_COMM_FAULT)
        pcs_comm_ok = self.pcs_data is not None
        if self.pcs_config.collecting:
            pcs_tip = (
                f"PCS {self.pcs_config.port}: {self.pcs_stats}"
                if pcs_comm_ok
                else f"PCS {self.pcs_config.port}: {self.pcs_last_error or '等待响应'}"
            )
        else:
            pcs_tip = "PCS 本地仿真，串口采集已关闭"
        cms_ok = self.cms_data is not None and (comm_ok or not self.cms_config.simulate)
        for key in ("io", "cool", "fire"):
            light = self.w[f"led_{key}"]
            light.set_on(comm_ok)
            light.setToolTip(light.getLedText() + ("通信 · 模拟正常" if comm_ok else "通信 · 模拟异常"))
        self.w["wiring_diagram"].set_status(c.run and c.state != ST_FAULT, c.state, c.power_kw, c.soc_pct,
                                            volt, c.freq_hz, sw_states=sw_states)

        self._refresh_pcs_display(c, volt)

        if self.bms_simulate:
            # BMS 页由本地仿真推算。电压、电流和温度为示例值，SOH 和绝缘电阻为固定占位值。
            bv = 600.0 + 2.0 * c.soc_pct
            bc = c.power_kw * 1000.0 / bv
            vals = [bv,bc,25.0+abs(c.power_kw)*0.03,c.soc_pct,98.0,9999.0,
                    3.30+c.soc_pct*0.004,25.0,c.soc_pct,1.8,0.012,c.power_kw]
            view = self.point_views["BMS"]
            if view.original.isVisible() or view.isVisible():
                words = struct.unpack(">24H", struct.pack(">12f", *vals))
                self._display_channel(view, self.bms_config, words, "本地仿真")
            for i, ((n, u), v) in enumerate(zip(BMS_FIELDS, vals)):
                set_cell(self.w["bms_table"], i, 0, n)
                set_cell(self.w["bms_table"], i, 1, f"{v:.3f}" if i in (6,10) else f"{v:.2f}")
                set_cell(self.w["bms_table"], i, 2, u)
            self.w["bms_soc"].setValue(int(c.soc_pct))
            self.w["bms_state_txt"].setText(st_name)

        elif self.point_views["BMS"].stack.isVisible():
            self.point_views["BMS"].display({}, "模拟已关闭，未接入采集")

        view = self.point_views["CMS"]
        if view.original.isVisible() or view.isVisible():
            raw = self.cms_data.raw if self.cms_data and self.cms_config.collecting else []
            source = "模拟" if self.cms_config.simulate else "串口"
            self._display_channel(view, self.cms_config, raw, source + (" · 已采集" if raw else " · 无数据"))
        if self._cms_dirty:
            self._refresh_cms_display()
            self._cms_dirty = False

        for view in self.point_views.values():
            if view.original.isVisible():
                view.designer.render()

        # 液冷页只模拟功率变化对温度的影响。读数顺序与 _init_tables 中的运行数据行一致。
        temp = 25.0 + abs(c.power_kw) * 0.02
        runv = ["25.00","2.00","2.00","2.00","0",f"{temp:.2f}",f"{temp:.2f}",
                "25.00","2.50","2.50","0","停止","停止"]
        for i, v in enumerate(runv):
            set_cell(self.w["cool_run"], i, 1, v)
        set_cell(self.w["cool_set"], 0, 1, "on" if c.run else "off")

        # PCS、BMS、CMS 分别标识数据源，其余通道使用仿真通信状态。
        t = self.w["io_comm"]
        for row in range(2, t.rowCount() - 1):
            set_cell(t, row, 1, "●", _t().green if comm_ok else _t().red)
        for row, key, enabled, simulated, ok, error, detail in (
            (1, "bms", self.bms_simulate, True, comm_ok, "", "BMS 通信协议尚未接入"),
            (0, "pcs", True, not self.pcs_config.collecting,
             pcs_comm_ok if self.pcs_config.collecting else comm_ok, self.pcs_last_error, pcs_tip),
            (t.rowCount() - 1, "cms", self.cms_config.collecting,
             self.cms_config.simulate, cms_ok, self.cms_last_error, self.w["cms_stat"].toolTip()),
        ):
            if not enabled:
                label, color = "停采", _t().muted
            elif simulated:
                label, color = "模拟" if ok else "模拟异常", _t().green if ok else _t().red
            elif ok:
                label, color = "在线", _t().green
            elif error:
                label, color = "中断", _t().red
            else:
                label, color = "等待", _t().muted
            set_cell(t, row, 1, label, color)
            tip = f"{key.upper()}通信 · {label}\n{detail}"
            for light in (self.w[f"led_{key}"], self.settings_page.comm_lights[key]):
                light.set_on(enabled and ok)
                light.setToolTip(tip)
            self.settings_page.comm_labels[key].setText(label)
            t.item(row, 1).setToolTip(tip)
        t = self.w["io_do"]
        set_cell(t, 0, 1, "on" if c.run else "off", _t().green if c.run else _t().muted)
        set_cell(t, 1, 1, "on" if c.run else "off", _t().green if c.run else _t().muted)

        # 滑块按 0.01 Hz 取整，程序更新时阻断信号，防止把自动扫频误记成手动调整。
        self.w["st_sim_val"].setText(f"{c.sim_hz:.3f} Hz" if c.source_sim else "—")
        if c.auto_sweep:
            self.w["st_sim_slider"].blockSignals(True)
            self.w["st_sim_slider"].setValue(int(c.sim_hz * 100))
            self.w["st_sim_slider"].blockSignals(False)

        cur_hour = _time.localtime().tm_hour
        hint = "手动模式优先，自动策略暂停" if c.mode == MODE_MANUAL else "当前策略：" + STRATEGY_NAME[c.strategy]
        self.w["st_strategy_hint"].setText(hint)
        if c.strategy == STRATEGY_PLAN:
            pv = c.plan_power()
            self.w["lbl_st_strategy"].setText(
                f"计划模式：当前 {cur_hour:02d}:00 时段计划 {_plan_text(pv)} kW（负值充电 / 正值放电）")
        else:
            self.w["lbl_st_strategy"].setText(
                f"频率策略：f > 50Hz 充电 | f < 50Hz 放电 | 死区 ±{c.deadband_hz:.3f}Hz")
        if self.last_plan_hour != cur_hour or self.last_plan_strategy != c.strategy:
            self._highlight_plan_hour(cur_hour if c.strategy == STRATEGY_PLAN else -1)
            self.last_plan_hour = cur_hour
            self.last_plan_strategy = c.strategy

        # 日志
        # 缓存达到 300 条后长度不变，因此按事件序号刷新。仅在原先位于底部时跟随最新记录。
        if c.event_seq != self.last_event_seq:
            log = self.w["log"]
            scroll = log.verticalScrollBar()
            old = scroll.value()
            follow = old == scroll.maximum()
            log.setPlainText("\n".join(c.events[-80:]))
            scroll.setValue(scroll.maximum() if follow else old)
            self.last_event_seq = c.event_seq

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

    def _flush_pending_operations(self) -> None:
        """停止延迟记录定时器，在身份变化或退出前以原操作员身份写入最后一组修改。"""
        self._manual_log_timer.stop()
        self._param_log_timer.stop()
        self._flush_manual_power_log()
        self._flush_param_log()

    def shutdown(self) -> None:
        """窗口关闭或 Qt 主事件循环退出时，按依赖关系停止后台工作。"""
        # closeEvent 和 aboutToQuit 可能先后调用这里，第二次进入时不能重复写退出记录或关库。
        if self._closing:
            return
        self._closing = True
        self.timer.stop()
        if self.alarm_popup is not None:
            self.alarm_popup.hide()
        self._flush_pending_operations()
        if self.csv_file:
            self._stop_csv()
        # 先停止产生新数据的线程，再等待导出及其审计记录完成，最后才能释放数据库。
        self.cms_worker.stop_polling()
        self.pcs_worker.stop_polling()
        self.log_page.finish_exports()
        if self.current_user is not None:
            self._log_op("认证", "关闭系统", self.current_user.username, "退出 EMS 监控界面")
        self.core.log_callback = None
        try:
            if self._owns_db:
                self.db.close()
            else:
                self.db.flush(timeout=None)
        except sqlite3.Error as exc:
            QMessageBox.critical(self, "部分日志未能保存", f"请检查数据库和磁盘空间。\n{exc}")


def main():
    """建立应用和共享数据库。登录成功后打开全屏主窗口，取消登录也会执行数据库清理。"""
    app = QApplication([])
    app.setApplicationName("储能柜EMS")

    db = EmsDatabase(DB_PATH)
    try:
        saved_theme = db.get_setting("theme", "dark_blue")
        th = set_current_theme(saved_theme)
        app.setStyleSheet(build_qss(th))

        login = LoginDialog(db, switch_mode=False)
        if login.exec() != QDialog.DialogCode.Accepted or login.user is None:
            return
        w = HmiWindow(db=db, current_user=login.user)
        app.aboutToQuit.connect(w.shutdown)
        w.showFullScreen()
        app.exec()
    finally:
        try:
            db.close()
        except sqlite3.Error:
            logging.getLogger(__name__).exception("关闭 EMS 数据库时检测到写入错误")


if __name__ == "__main__":
    main()
