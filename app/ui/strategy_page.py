"""充放电策略页面。管理本次仿真草稿、已保存快照、参数审计与计划表。"""
import math
import sqlite3
import time

from PySide6.QtCore import QEvent, QObject, QPoint, QSignalBlocker, Qt, QTimer
from PySide6.QtGui import QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QDialog, QDialogButtonBox, QHeaderView, QLabel,
    QMessageBox, QPushButton, QSizePolicy, QStyle, QStyledItemDelegate, QStyleOptionViewItem,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..core.ems_core import MODE_MANUAL, STRATEGY_FREQ, STRATEGY_PLAN, STRATEGY_NAME
from ..operator_session import OperatorSession
from ..storage.db import LEVEL_ERROR, LEVEL_WARN
from ..storage.strategy import EXTRA_LIMITS, restore_strategy, save_strategy
from .plan_chart import PlanChart
from .strategy_dialog import StrategyDialog
from .theme import current_theme, parse_qcolor

# 每组自上而下连续 8 小时，索引为小时，值为（行号，功率列）。
PLAN_HOUR_CELLS = [(hour % 8, 2 * (hour // 8) + 1) for hour in range(24)]
STRATEGY_CHOICE = "strategy.choice"
# 左侧键名也用于 SQLite 的策略快照，右侧是 Designer 控件名。修改前要核对已有配置。
PARAM_WIDGETS = {
    "soc_max_pct": "st_soc_max", "soc_min_pct": "st_soc_min",
    "p_max_kw": "st_pmax", "deadband_hz": "st_dead", "droop_k": "st_droop",
}


def _plan_text(value: float) -> str:
    """保留浮点数的小数精度，仅去掉整数末尾的 .0，便于编辑后再读回。"""
    return str(float(value)).removesuffix(".0")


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
        theme = current_theme()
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


class StrategyPage(QObject):
    def __init__(self, parent: QWidget, widgets: dict, session: OperatorSession, *, restore: bool):
        super().__init__(parent)
        self.window = parent
        self.w = widgets
        self.session = session
        self.db = session.db
        self.core = session.core
        self.last_plan_hour = -1
        self.last_plan_strategy = -1
        self.last_event_seq = -1
        self._param_log_timer = QTimer(self)
        self._param_log_timer.setSingleShot(True)
        self._param_log_timer.setInterval(800)
        self._param_log_timer.timeout.connect(self.flush_pending)

        self._setup_layout()
        # 测试或离线回放传入的控制核心已有初始状态，不能用用户的持久化参数覆盖。
        if restore:
            self._load_saved_strategy()
            choice = self.db.get_setting(STRATEGY_CHOICE)
            self.core.strategy = STRATEGY_PLAN if choice == "plan" else STRATEGY_FREQ
        self._saved_strategy = self.core.strategy
        self._param_snapshot = self._capture_params()
        self._saved_params = self._param_snapshot.copy()
        self._saved_plan = self.core.plan_kw.copy()
        # 这里留一份“上次保存”的底稿。后面编辑直接改 core，让仿真马上响应，
        # 保存单个时段时再从底稿取其他参数，避免把没打算保存的改动一起写进去。
        self._saved_controls = self._strategy_controls()
        self._sync_strategy_inputs()
        self._bind_events()

    def _setup_layout(self):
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

    def _bind_events(self):
        self.w["st_strategy_save"].clicked.connect(self._save_strategy_choice)
        self.w["st_strategy_freq"].clicked.connect(lambda: self._set_strategy(STRATEGY_FREQ))
        self.w["st_strategy_plan"].clicked.connect(lambda: self._set_strategy(STRATEGY_PLAN))
        self.w["st_plan"].cellChanged.connect(self._on_plan_cell_changed)

        for key in PARAM_WIDGETS.values():
            self.w[key].valueChanged.connect(self._on_param)
        self.w["st_btn_edit"].setText("策略配置…")
        self.w["st_btn_edit"].clicked.connect(self.edit_parameters)
        self.w["st_btn_save"].clicked.connect(self._cmd_param_save)
        self.w["st_btn_clear"].clicked.connect(self._cmd_clear_log)

    def apply_permissions(self):
        can_ctrl = self.session.can_control()
        for key in (
            "st_strategy_freq", "st_strategy_plan", "st_strategy_save",
            "st_soc_max", "st_soc_min", "st_pmax", "st_dead", "st_droop",
            "st_btn_edit", "st_btn_save", "st_btn_clear",
        ):
            self.w[key].setEnabled(can_ctrl)
        plan_tbl = self.w["st_plan"]
        hint = "双击功率值编辑" if can_ctrl else "只读"
        self.w["stPlanBox"].setTitle(f"24 小时计划功率（kW） · 负值充电 / 正值放电 · {hint}")
        plan_tbl.setHorizontalHeaderLabels(["时间", "功率 (kW) · 双击编辑" if can_ctrl else "功率 (kW) · 只读"] * 3)
        plan_tbl.setEditTriggers(
            (QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
            if can_ctrl else QAbstractItemView.EditTrigger.NoEditTriggers
        )

        self._update_save_buttons()

    def rebuild_table(self):
        self.last_plan_hour = -1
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
        limits = {key: (self.w[name].minimum(), self.w[name].maximum())
                  for key, name in PARAM_WIDGETS.items()}
        restore_strategy(self.db, self.core, limits)

    def _sync_strategy_inputs(self) -> None:
        """在连接编辑信号前回填仿真设定，避免把启动时的赋值记作用户操作。"""
        for key, widget in PARAM_WIDGETS.items():
            self.w[widget].setValue(getattr(self.core, key))
        self.w["st_strategy_freq"].setChecked(self.core.strategy == STRATEGY_FREQ)
        self.w["st_strategy_plan"].setChecked(self.core.strategy == STRATEGY_PLAN)
        self.w["st_btn_save"].setText("保存参数与计划")
        self.w["st_btn_save"].setToolTip("编辑立即生效，保存后下次启动恢复参数和 24 小时计划。")

    def _set_strategy(self, strategy):
        """选择自动运行时的功率计算策略，手动模式下仍优先采用手动设定。"""
        if not self.session.require_control("充放电策略", "切换控制策略", STRATEGY_NAME[strategy]):
            self.w["st_strategy_freq"].setChecked(self.core.strategy == STRATEGY_FREQ)
            self.w["st_strategy_plan"].setChecked(self.core.strategy == STRATEGY_PLAN)
            return
        prev = self.core.strategy
        self.core.strategy = strategy
        self.w["st_strategy_save"].setText("保存策略 *" if strategy != self._saved_strategy else "保存策略")
        self.w["st_strategy_freq"].setChecked(strategy == STRATEGY_FREQ)
        self.w["st_strategy_plan"].setChecked(strategy == STRATEGY_PLAN)
        self.w["st_strategy_hint"].setText("离线策略：" + STRATEGY_NAME[strategy])
        self.core.log("控制策略切换为：" + STRATEGY_NAME[strategy])
        self.session.log(
            "充放电策略", "切换控制策略", "运行策略",
            f"{STRATEGY_NAME[prev]} -> {STRATEGY_NAME[strategy]}",
        )

    def _save_strategy_choice(self):
        strategy = self.core.strategy
        name = STRATEGY_NAME[strategy]
        if not self.session.require_control("充放电策略", "保存策略", name):
            return
        dialog = QMessageBox(self.window)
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
            self.session.log("充放电策略", "保存策略", name, str(exc), result="失败")
            QMessageBox.warning(self.window, "保存失败", "策略未保存，请重试。")
            return
        self._saved_strategy = strategy
        self.w["st_strategy_save"].setText("保存策略")
        self.core.log(f"已保存策略：{name}，下次启动自动恢复")
        self.session.log("充放电策略", "保存策略", name)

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
        if self.session.require_control("充放电策略", "修改计划功率", f"{hour:02d}:00"):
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
        self.session.log(
            "充放电策略", "修改计划功率",
            f"{hour:02d}:00-{(hour + 1) % 24:02d}:00",
            f"{_plan_text(old)} kW -> {_plan_text(value)} kW",
        )

    def _highlight_plan_hour(self, hour):
        """只改变当前时段的颜色。传入 -1 时取消所有高亮，不修改计划功率。"""
        th = current_theme()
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

    def _on_param(self, _=None):
        """校验 SOC 上下限后同步所有参数，使本次编辑立即用于仿真。"""
        if not self.session.can_control():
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

    def flush_pending(self):
        """按界面显示精度比较参数快照，合并记录变化的字段。"""
        self._param_log_timer.stop()
        now = self._capture_params()
        diffs = [f"{k}: {self._param_snapshot[k]} -> {now[k]}" for k in now if now[k] != self._param_snapshot[k]]
        if diffs:
            self._param_snapshot = now
            self.session.log("充放电策略", "修改控制参数", "SOC/下垂参数", "；".join(diffs))

    def edit_parameters(self):
        if not self.session.require_control("充放电策略", "进入策略配置", "参数与计划"):
            return
        controls = {key: self.w[name] for key, name in PARAM_WIDGETS.items()}
        dialog = StrategyDialog(self.window, self.core, controls, self._parameter_wheel_filter)
        try:
            if dialog.exec() != QDialog.DialogCode.Accepted or not self.session.can_control():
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
            self.flush_pending()
            self.core.log("已更新离线策略草稿，未下发 PCS")
        finally:
            dialog.deleteLater()

    def _select_plan_hour(self, hour: int, edit: bool = False):
        table = self.w["st_plan"]
        row, col = PLAN_HOUR_CELLS[hour]
        table.setCurrentCell(row, col)
        if edit and self.session.can_control():
            table.editItem(table.item(row, col))

    def _selected_hour(self) -> int | None:
        table = self.w["st_plan"]
        if table.currentRow() < 0 or table.currentColumn() < 0:
            return None
        # 时间和功率两列共用一个小时。比如第 3 组的最后一行就是 2 × 8 + 7 = 23 点。
        return (table.currentColumn() // 2) * 8 + table.currentRow()

    def _update_save_buttons(self):
        hour = self._selected_hour()
        self.plan_chart.set_plan(self.core.plan_kw, hour)
        self.hour_save.setText("保存所选时段" if hour is None else
                               f"保存所选时段  {hour:02d}:00 – {(hour + 1) % 24:02d}:00")
        self.hour_save.setEnabled(self.session.can_control() and hour is not None)
        dirty = self._saved_plan != self.core.plan_kw or self._saved_params != self._capture_params()
        self.w["st_btn_save"].setText("保存参数与计划 *" if dirty else "保存参数与计划")

    def _save_selected_hour(self):
        hour = self._selected_hour()
        if hour is not None:
            self.save(hour)

    def confirm_save(self, params: dict[str, float], plan: list[float], selected: int | None) -> bool:
        rows = [(name, self._saved_params[name], value) for name, value in params.items()
                if value != self._saved_params[name]]
        for hour, (old, new) in enumerate(zip(self._saved_plan, plan)):
            if old != new or hour == selected:
                rows.append((f"{hour:02d}:00 – {(hour + 1) % 24:02d}:00 (kW)", old, new))

        dialog = QDialog(self.window)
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
        self.save(None)

    def save(self, hour: int | None):
        """单时段保存以最近一次成功保存的配置为基础，避免写入其他草稿。"""
        action = "保存控制参数" if hour is None else "保存时段功率"
        target = "参数与计划" if hour is None else f"{hour:02d}:00 – {(hour + 1) % 24:02d}:00"
        if not self.session.require_control("充放电策略", action, target):
            return
        self.flush_pending()
        if hour is None:
            snap = self._capture_params()
            controls = self._strategy_controls()
            plan = self.core.plan_kw.copy()
            summary = "，".join(f"{k}={v}" for k, v in snap.items())
        else:
            snap = self._saved_params
            controls = self._saved_controls
            # 假设 8 点和 9 点都改了，只点“保存 9 点”。磁盘保留原来的 8 点，
            # 画面继续用刚编辑的 8 点，直到用户决定是否整表保存。
            plan = self._saved_plan.copy()
            plan[hour] = self.core.plan_kw[hour]
            summary = f"{_plan_text(self._saved_plan[hour])} → {_plan_text(plan[hour])} kW"
        if not self.confirm_save(snap, plan, hour):
            return
        try:
            save_strategy(self.db, controls, plan)
        except (ValueError, sqlite3.Error) as exc:
            self.core.log(f"保存{target}失败：{exc}", level=LEVEL_ERROR)
            self.session.log("充放电策略", action, target, str(exc), result="失败")
            QMessageBox.warning(self.window, "保存失败", f"{target}未保存，请重试。")
            return
        self._saved_params = snap
        self._saved_controls = controls
        self._saved_plan = plan
        self._update_save_buttons()
        self.core.log(f"已保存{target}，下次启动自动恢复")
        self.session.log("充放电策略", action, target, summary)

    def _cmd_clear_log(self):
        """清空核心中的实时消息缓存并刷新显示，SQLite 历史记录保留。"""
        if not self.session.require_control("充放电策略", "清空界面日志", "实时日志框"):
            return
        self.core.events.clear()
        self.last_event_seq = -1
        self.w["log"].clear()
        self.core.log("实时显示日志已清空（历史日志保留在 SQLite 数据库中）")
        self.session.log("充放电策略", "清空界面日志", "实时日志框", "清空页面显示缓存，不影响数据库记录")

    def refresh(self):
        c = self.core
        cur_hour = time.localtime().tm_hour
        hint = "手动模式优先，自动策略暂停" if c.mode == MODE_MANUAL else "离线策略：" + STRATEGY_NAME[c.strategy]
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
