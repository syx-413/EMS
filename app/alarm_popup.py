# -*- coding: utf-8 -*-
"""告警/警告处理中心与通知事件（PySide6）。

特点：
- 新告警通过信号交给通知卡片，处理中心由用户点击详情或底部按钮打开；
- 按级别区分颜色（ALARM/ERROR 红、WARN 黄），支持列表查看未确认/已确认/已恢复状态；
- 支持「确认选中」「全部确认」「故障复位」「查看历史日志」「新告警显示通知」；
- 所有确认/处理动作同步写入 SQLite 操作日志。
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from .db import LEVEL_ALARM, LEVEL_ERROR, LEVEL_WARN
from .theme import current_theme, install_glass_backdrop


def _t():
    return current_theme()


@dataclass
class AlarmRecord:
    seq: int
    ts: str
    level: str
    source: str
    message: str
    key: str = ""  # 用于匹配恢复（如 EMS:过频、CMS:断线）
    acked: bool = False
    cleared: bool = False


class AlarmPopupDialog(QDialog):
    """实时告警/警告弹窗处理窗口（非模态、可复用）。"""

    # 信号：(records_acked) / 请求故障复位 / 请求跳转日志页(level) / 未确认数变更(unacked_count, has_alarm)
    acknowledged = Signal(list)
    reset_requested = Signal()
    view_logs_requested = Signal(str)
    badge_changed = Signal(int, bool)
    notification_requested = Signal(object)
    records_changed = Signal()

    def __init__(self, parent=None, max_records: int = 200):
        super().__init__(parent)
        self._max_records = max_records
        self._seq = 0
        self._records: list[AlarmRecord] = []
        self._can_control = True

        self.setWindowTitle("告警与警告处理中心 — 储能柜EMS")
        self.resize(780, 440)
        self.setModal(False)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self._glass_bg = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # 顶部状态横幅
        self.banner = QFrame(self)
        self.banner.setObjectName("alarmBannerNormal")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(14, 10, 14, 10)
        self.lbl_title = QLabel("当前无未确认告警", self.banner)
        self.lbl_title.setStyleSheet(
            f"color:{_t().green};font-size:16px;font-weight:bold;background:transparent;"
        )
        self.lbl_sub = QLabel("", self.banner)
        self.lbl_sub.setStyleSheet(
            f"color:{_t().text};font-size:12px;background:transparent;"
        )
        bl.addWidget(self.lbl_title)
        bl.addStretch(1)
        bl.addWidget(self.lbl_sub)
        root.addWidget(self.banner)

        # 告警列表
        self.table = QTableWidget(0, 6, self)
        self.table.setHorizontalHeaderLabels(
            ["序号", "时间", "级别", "来源", "告警 / 警告内容", "处理状态"]
        )
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        widths = [50, 145, 72, 76, 320, 92]
        for i, w in enumerate(widths):
            self.table.setColumnWidth(i, w)
            hdr.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)

        # 底部操作区
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.chk_auto_popup = QCheckBox("新告警显示通知", self)
        self.chk_auto_popup.setChecked(True)
        bar.addWidget(self.chk_auto_popup)
        bar.addStretch(1)

        self.btn_ack_sel = QPushButton("确认选中", self)
        self.btn_ack_all = QPushButton("全部确认", self)
        self.btn_ack_all.setObjectName("btnAck")
        self.btn_reset = QPushButton("故障复位", self)
        self.btn_reset.setObjectName("btnReset")
        self.btn_logs = QPushButton("查看历史日志", self)
        self.btn_clear_done = QPushButton("清除已处理", self)
        self.btn_close = QPushButton("隐藏窗口", self)

        for b in (
            self.btn_ack_sel,
            self.btn_ack_all,
            self.btn_reset,
            self.btn_logs,
            self.btn_clear_done,
            self.btn_close,
        ):
            bar.addWidget(b)
        root.addLayout(bar)

        self.btn_ack_sel.clicked.connect(self._on_ack_selected)
        self.btn_ack_all.clicked.connect(self._on_ack_all)
        self.btn_reset.clicked.connect(self.reset_requested.emit)
        self.btn_logs.clicked.connect(self._on_view_logs)
        self.btn_clear_done.clicked.connect(self._on_clear_handled)
        self.btn_close.clicked.connect(self.hide)

    # ==================== 权限与配置 ====================
    def set_can_control(self, can_control: bool) -> None:
        self._can_control = bool(can_control)
        self.btn_ack_sel.setEnabled(self._can_control)
        self.btn_ack_all.setEnabled(self._can_control)
        self.btn_reset.setEnabled(self._can_control)

    @property
    def auto_popup_enabled(self) -> bool:
        return self.chk_auto_popup.isChecked()

    @property
    def unacked_count(self) -> int:
        return sum(1 for r in self._records if not r.acked)

    @property
    def has_unacked_alarm(self) -> bool:
        return any(
            not r.acked and r.level in (LEVEL_ALARM, LEVEL_ERROR) for r in self._records
        )

    # ==================== 告警推送与恢复 ====================
    def push_alert(
        self,
        level: str,
        source: str,
        message: str,
        key: str = "",
        ts: Optional[str] = None,
    ) -> AlarmRecord:
        """记录告警并更新计数；开启通知时发送通知请求。"""
        self._seq += 1
        rec = AlarmRecord(
            seq=self._seq,
            ts=ts or time.strftime("%Y-%m-%d %H:%M:%S"),
            level=level,
            source=source,
            message=message,
            key=key,
        )
        self._records.insert(0, rec)
        if len(self._records) > self._max_records:
            self._records = self._records[: self._max_records]

        self._render()
        self.badge_changed.emit(self.unacked_count, self.has_unacked_alarm)

        if self.auto_popup_enabled:
            self.notification_requested.emit(rec)
        return rec

    def mark_cleared(self, key: str) -> None:
        """将匹配 key 的活动记录标记为已恢复（不自动确认，仍等待操作员知晓）。"""
        if not key:
            return
        changed = False
        for r in self._records:
            if r.key == key and not r.cleared:
                r.cleared = True
                changed = True
        if changed:
            self._render()

    def open_dialog(self) -> None:
        self._render()
        self.show()
        self.raise_()
        self.activateWindow()

    def open_record(self, seq: int) -> None:
        """打开详情并选中通知对应的记录，不隐式确认告警。"""
        self.open_dialog()
        for row, record in enumerate(self._records):
            if record.seq == seq:
                self.table.selectRow(row)
                item = self.table.item(row, 4)
                if item is not None:
                    self.table.scrollToItem(item)
                break

    def apply_theme(self) -> None:
        self.lbl_sub.setStyleSheet(
            f"color:{_t().text};font-size:12px;background:transparent;"
        )
        self._render()
        self.update()

    # ==================== 渲染与按钮动作 ====================
    def _render(self) -> None:
        unacked = self.unacked_count
        has_alarm = self.has_unacked_alarm
        if unacked == 0:
            self.banner.setObjectName("alarmBannerNormal")
            self.lbl_title.setText("当前无未确认告警 / 警告")
            self.lbl_title.setStyleSheet(
                f"color:{_t().green};font-size:16px;font-weight:bold;background:transparent;"
            )
        elif has_alarm:
            self.banner.setObjectName("alarmBannerAlarm")
            self.lbl_title.setText(f"存在 {unacked} 条未确认告警，请及时处理！")
            self.lbl_title.setStyleSheet(
                f"color:{_t().red};font-size:16px;font-weight:bold;background:transparent;"
            )
        else:
            self.banner.setObjectName("alarmBannerWarn")
            self.lbl_title.setText(f"提示：存在 {unacked} 条未确认警告")
            self.lbl_title.setStyleSheet(
                f"color:{_t().yellow};font-size:16px;font-weight:bold;background:transparent;"
            )
        self.lbl_sub.setText(f"列表共 {len(self._records)} 条  |  未确认 {unacked} 条")
        # 刷新 objectName 样式
        self.banner.style().unpolish(self.banner)
        self.banner.style().polish(self.banner)

        self.table.setRowCount(len(self._records))
        level_cn = {
            LEVEL_ALARM: "告警",
            LEVEL_ERROR: "错误",
            LEVEL_WARN: "警告",
        }
        for row, r in enumerate(self._records):
            if r.acked and r.cleared:
                st_txt, st_col = "已确认(恢复)", _t().green
            elif r.acked:
                st_txt, st_col = "已确认", _t().accent
            elif r.cleared:
                st_txt, st_col = "未确认(已恢复)", _t().yellow
            else:
                st_txt, st_col = (
                    "未确认",
                    _t().red if r.level in (LEVEL_ALARM, LEVEL_ERROR) else _t().yellow,
                )

            lvl_txt = level_cn.get(r.level, r.level)
            lvl_col = _t().red if r.level in (LEVEL_ALARM, LEVEL_ERROR) else _t().yellow

            vals = [str(r.seq), r.ts, lvl_txt, r.source, r.message, st_txt]
            for col, text in enumerate(vals):
                it = QTableWidgetItem(text)
                if col == 2:
                    it.setForeground(QColor(lvl_col))
                elif col == 3:
                    it.setForeground(QColor(_t().accent))
                elif col == 4 and not r.acked:
                    it.setForeground(QColor(lvl_col))
                elif col == 5:
                    it.setForeground(QColor(st_col))
                elif r.acked:
                    it.setForeground(QColor(_t().muted))
                self.table.setItem(row, col, it)
        self.records_changed.emit()

    def _on_ack_selected(self) -> None:
        if not self._can_control:
            return
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()})
        acked_list: list[AlarmRecord] = []
        for row in rows:
            if 0 <= row < len(self._records) and not self._records[row].acked:
                self._records[row].acked = True
                acked_list.append(self._records[row])
        if acked_list:
            self._render()
            self.badge_changed.emit(self.unacked_count, self.has_unacked_alarm)
            self.acknowledged.emit(acked_list)

    def _on_ack_all(self) -> None:
        if not self._can_control:
            return
        acked_list = [r for r in self._records if not r.acked]
        if not acked_list:
            return
        for r in acked_list:
            r.acked = True
        self._render()
        self.badge_changed.emit(self.unacked_count, self.has_unacked_alarm)
        self.acknowledged.emit(acked_list)

    def _on_clear_handled(self) -> None:
        self._records = [r for r in self._records if not r.acked]
        self._render()
        self.badge_changed.emit(self.unacked_count, self.has_unacked_alarm)

    def _on_view_logs(self) -> None:
        target_level = LEVEL_ALARM if self.has_unacked_alarm else ""
        self.view_logs_requested.emit(target_level)
        self.hide()

    def closeEvent(self, event) -> None:
        # 点右上角 X 时仅隐藏，保留未确认计数供底部告警按钮随时重开
        event.ignore()
        self.hide()
