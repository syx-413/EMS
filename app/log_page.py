# -*- coding: utf-8 -*-
"""日志管理页面（操作日志 + SQLite 系统/告警日志查询与导出）。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QDateTime, Qt, QThread, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .db import (
    LEVEL_ALARM,
    LEVEL_ERROR,
    LEVEL_INFO,
    LEVEL_WARN,
    ROLE_LABELS,
    EmsDatabase,
    User,
)
from .theme import current_theme

PAGE_SIZES = (50, 100, 200)


def _t():
    return current_theme()


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


class _AsyncExportThread(QThread):
    """后台导出 CSV，"""

    finished_ok = Signal(int, str)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], int], path: str, parent=None):
        super().__init__(parent)
        self._fn = fn
        self._path = path

    def run(self) -> None:
        try:
            cnt = self._fn()
            self.finished_ok.emit(cnt, self._path)
        except Exception as exc:
            self.failed.emit(str(exc))


class LogManagePage(QWidget):
    """第 8 页：SQLite 日志查询、筛选、导出与清理界面。"""

    def __init__(
        self,
        db: EmsDatabase,
        get_user: Callable[[], Optional[User]],
        default_export_dir: Path,
        parent=None,
    ):
        super().__init__(parent)
        self.db = db
        self._get_user = get_user
        self._export_dir = default_export_dir

        self._op_page = 0
        self._op_total = 0
        self._sys_page = 0
        self._sys_total = 0
        self._export_workers: list[_AsyncExportThread] = []

        self.setObjectName("pageLogs")

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        # 页面标题（与其余 7 页风格一致）
        self.lbl_title = QLabel("日志管理  /  操作审计与 SQLite 系统日志", self)
        self.lbl_title.setAlignment(
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter
        )
        self.lbl_title.setStyleSheet(
            f"color:{_t().accent};font-size:16px;font-weight:bold;"
        )
        root.addWidget(self.lbl_title)

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_op_tab(), "操作日志")
        self.tabs.addTab(self._build_sys_tab(), "系统与告警日志")
        self.tabs.currentChanged.connect(lambda _: self.refresh())
        root.addWidget(self.tabs, 1)

        # 底部 SQLite 存储状态条
        stats_bar = QHBoxLayout()
        self.lbl_db_info = QLabel("", self)
        self.lbl_db_info.setStyleSheet(f"color:{_t().muted};font-size:12px;")
        stats_bar.addWidget(self.lbl_db_info)
        stats_bar.addStretch(1)
        root.addLayout(stats_bar)

        self.apply_role("viewer")

    # ==================== Tab 1: 操作日志 ====================
    def _build_op_tab(self) -> QWidget:
        tab = QWidget(self)
        vl = QVBoxLayout(tab)
        vl.setContentsMargins(10, 10, 10, 10)
        vl.setSpacing(8)

        # 筛选栏
        fbox = QGroupBox("查询筛选", tab)
        fl = QVBoxLayout(fbox)
        fl.setSpacing(6)

        row1 = QHBoxLayout()
        self.op_use_time = QCheckBox("按时间段", fbox)
        self.op_start = QDateTimeEdit(QDateTime.currentDateTime().addDays(-7), fbox)
        self.op_start.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.op_start.setCalendarPopup(True)
        self.op_start.setEnabled(False)
        self.op_end = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600), fbox)
        self.op_end.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.op_end.setCalendarPopup(True)
        self.op_end.setEnabled(False)
        self.op_use_time.toggled.connect(self.op_start.setEnabled)
        self.op_use_time.toggled.connect(self.op_end.setEnabled)

        row1.addWidget(self.op_use_time)
        row1.addWidget(self.op_start)
        row1.addWidget(QLabel("至", fbox))
        row1.addWidget(self.op_end)

        row1.addSpacing(8)
        row1.addWidget(QLabel("用户:", fbox))
        self.op_user = QComboBox(fbox)
        self.op_user.setMinimumWidth(100)
        row1.addWidget(self.op_user)

        row1.addWidget(QLabel("模块:", fbox))
        self.op_module = QComboBox(fbox)
        self.op_module.setMinimumWidth(110)
        row1.addWidget(self.op_module)

        row1.addWidget(QLabel("结果:", fbox))
        self.op_result = QComboBox(fbox)
        self.op_result.addItems(["全部", "成功", "失败", "拒绝"])
        row1.addWidget(self.op_result)
        row1.addStretch(1)
        fl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("关键词:", fbox))
        self.op_kw = QLineEdit(fbox)
        self.op_kw.setPlaceholderText("按操作 / 对象 / 详情 / 用户名搜索...")
        self.op_kw.setMinimumWidth(260)
        row2.addWidget(self.op_kw, 1)

        btn_q = QPushButton("查询", fbox)
        btn_reset = QPushButton("重置", fbox)
        self.op_btn_export = QPushButton("导出 CSV", fbox)
        self.op_btn_clear = QPushButton("清空操作日志", fbox)
        self.op_btn_clear.setObjectName("btnDanger")
        for b in (btn_q, btn_reset, self.op_btn_export, self.op_btn_clear):
            row2.addWidget(b)
        fl.addLayout(row2)
        vl.addWidget(fbox)

        # 表格
        self.op_table = QTableWidget(0, 9, tab)
        self.op_table.setHorizontalHeaderLabels(
            ["ID", "时间", "用户名", "角色", "模块", "操作", "对象", "详情", "结果"]
        )
        self.op_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.op_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.op_table.setAlternatingRowColors(True)
        self.op_table.verticalHeader().setVisible(False)
        hdr = self.op_table.horizontalHeader()
        widths = [55, 148, 88, 95, 92, 118, 120, 320, 62]
        for i, w in enumerate(widths):
            self.op_table.setColumnWidth(i, w)
            hdr.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        vl.addWidget(self.op_table, 1)

        # 分页栏
        pager = QHBoxLayout()
        self.op_lbl_page = QLabel("共 0 条", tab)
        self.op_size = QComboBox(tab)
        for sz in PAGE_SIZES:
            self.op_size.addItem(f"每页 {sz} 条", sz)
        self.op_size.setCurrentIndex(1)
        self.op_btn_prev = QPushButton("上一页", tab)
        self.op_btn_next = QPushButton("下一页", tab)
        pager.addWidget(self.op_lbl_page)
        pager.addStretch(1)
        pager.addWidget(self.op_size)
        pager.addWidget(self.op_btn_prev)
        pager.addWidget(self.op_btn_next)
        vl.addLayout(pager)

        # 事件
        btn_q.clicked.connect(self._op_search)
        self.op_kw.returnPressed.connect(self._op_search)
        btn_reset.clicked.connect(self._op_reset)
        self.op_btn_export.clicked.connect(self._op_export)
        self.op_btn_clear.clicked.connect(self._op_clear)
        self.op_size.currentIndexChanged.connect(self._op_search)
        self.op_btn_prev.clicked.connect(lambda: self._op_turn(-1))
        self.op_btn_next.clicked.connect(lambda: self._op_turn(1))

        return tab

    # ==================== Tab 2: 系统与告警日志 ====================
    def _build_sys_tab(self) -> QWidget:
        tab = QWidget(self)
        vl = QVBoxLayout(tab)
        vl.setContentsMargins(10, 10, 10, 10)
        vl.setSpacing(8)

        fbox = QGroupBox("查询筛选", tab)
        fl = QVBoxLayout(fbox)
        fl.setSpacing(6)

        row1 = QHBoxLayout()
        self.sys_use_time = QCheckBox("按时间段", fbox)
        self.sys_start = QDateTimeEdit(QDateTime.currentDateTime().addDays(-7), fbox)
        self.sys_start.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.sys_start.setCalendarPopup(True)
        self.sys_start.setEnabled(False)
        self.sys_end = QDateTimeEdit(QDateTime.currentDateTime().addSecs(3600), fbox)
        self.sys_end.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.sys_end.setCalendarPopup(True)
        self.sys_end.setEnabled(False)
        self.sys_use_time.toggled.connect(self.sys_start.setEnabled)
        self.sys_use_time.toggled.connect(self.sys_end.setEnabled)

        row1.addWidget(self.sys_use_time)
        row1.addWidget(self.sys_start)
        row1.addWidget(QLabel("至", fbox))
        row1.addWidget(self.sys_end)

        row1.addSpacing(8)
        row1.addWidget(QLabel("级别:", fbox))
        self.sys_level = QComboBox(fbox)
        self.sys_level.addItems(
            ["全部", LEVEL_INFO, LEVEL_WARN, LEVEL_ALARM, LEVEL_ERROR]
        )
        row1.addWidget(self.sys_level)

        row1.addWidget(QLabel("来源:", fbox))
        self.sys_source = QComboBox(fbox)
        self.sys_source.setMinimumWidth(100)
        row1.addWidget(self.sys_source)
        row1.addStretch(1)
        fl.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("关键词:", fbox))
        self.sys_kw = QLineEdit(fbox)
        self.sys_kw.setPlaceholderText("按日志内容或来源搜索...")
        self.sys_kw.setMinimumWidth(260)
        row2.addWidget(self.sys_kw, 1)

        btn_q = QPushButton("查询", fbox)
        btn_reset = QPushButton("重置", fbox)
        self.sys_btn_export = QPushButton("导出 CSV", fbox)
        self.sys_btn_clear = QPushButton("清空系统日志", fbox)
        self.sys_btn_clear.setObjectName("btnDanger")
        for b in (btn_q, btn_reset, self.sys_btn_export, self.sys_btn_clear):
            row2.addWidget(b)
        fl.addLayout(row2)
        vl.addWidget(fbox)

        self.sys_table = QTableWidget(0, 5, tab)
        self.sys_table.setHorizontalHeaderLabels(
            ["ID", "时间", "级别", "来源", "日志内容"]
        )
        self.sys_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.sys_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.sys_table.setAlternatingRowColors(True)
        self.sys_table.verticalHeader().setVisible(False)
        hdr = self.sys_table.horizontalHeader()
        widths = [65, 160, 82, 95, 500]
        for i, w in enumerate(widths):
            self.sys_table.setColumnWidth(i, w)
            hdr.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        vl.addWidget(self.sys_table, 1)

        pager = QHBoxLayout()
        self.sys_lbl_page = QLabel("共 0 条", tab)
        self.sys_size = QComboBox(tab)
        for sz in PAGE_SIZES:
            self.sys_size.addItem(f"每页 {sz} 条", sz)
        self.sys_size.setCurrentIndex(1)
        self.sys_btn_prev = QPushButton("上一页", tab)
        self.sys_btn_next = QPushButton("下一页", tab)
        pager.addWidget(self.sys_lbl_page)
        pager.addStretch(1)
        pager.addWidget(self.sys_size)
        pager.addWidget(self.sys_btn_prev)
        pager.addWidget(self.sys_btn_next)
        vl.addLayout(pager)

        btn_q.clicked.connect(self._sys_search)
        self.sys_kw.returnPressed.connect(self._sys_search)
        btn_reset.clicked.connect(self._sys_reset)
        self.sys_btn_export.clicked.connect(self._sys_export)
        self.sys_btn_clear.clicked.connect(self._sys_clear)
        self.sys_size.currentIndexChanged.connect(self._sys_search)
        self.sys_btn_prev.clicked.connect(lambda: self._sys_turn(-1))
        self.sys_btn_next.clicked.connect(lambda: self._sys_turn(1))

        return tab

    # ==================== 权限与刷新 ====================
    def apply_role(self, role: str) -> None:
        is_admin = role == "admin"
        self.op_btn_clear.setVisible(is_admin)
        self.sys_btn_clear.setVisible(is_admin)

    def apply_theme(self) -> None:
        th = _t()
        self.lbl_title.setStyleSheet(
            f"color:{th.accent};font-size:16px;font-weight:bold;"
        )
        self.lbl_db_info.setStyleSheet(f"color:{th.muted};font-size:12px;")
        self._load_op_logs()
        self._load_sys_logs()

    def refresh(self) -> None:
        self._sync_filter_choices()
        self._load_op_logs()
        self._load_sys_logs()
        self._refresh_stats()

    def show_system_logs(self, level: str = "") -> None:
        """切换到系统与告警日志标签页，并按指定级别筛选。"""
        self.tabs.setCurrentIndex(1)
        idx = self.sys_level.findText(level) if level else 0
        self.sys_level.setCurrentIndex(idx if idx >= 0 else 0)
        self._sys_page = 0
        self.refresh()

    def _sync_filter_choices(self) -> None:
        def _refill(combo: QComboBox, items: list[str]) -> None:
            cur = combo.currentText()
            combo.blockSignals(True)
            combo.clear()
            combo.addItem("全部")
            for x in items:
                combo.addItem(x)
            idx = combo.findText(cur)
            combo.setCurrentIndex(idx if idx >= 0 else 0)
            combo.blockSignals(False)

        _refill(self.op_user, self.db.list_distinct_op_users())
        _refill(self.op_module, self.db.list_distinct_op_modules())
        _refill(self.sys_source, self.db.list_distinct_sys_sources())

    def _refresh_stats(self) -> None:
        st = self.db.get_stats()
        mode_txt = "异步批量写入" if self.db.async_write else "同步写入"
        self.lbl_db_info.setText(
            f"SQLite 数据库：{self.db.db_path}（{mode_txt}）  |  "
            f"操作日志 {st['operation_logs']} 条  |  "
            f"系统日志 {st['system_logs']} 条  |  "
            f"占用 {_format_size(st['db_size_bytes'])}"
        )

    def _start_async_export(
        self,
        btn: QPushButton,
        action_name: str,
        kind_label: str,
        path: str,
        fn: Callable[[], int],
    ) -> None:
        btn.setEnabled(False)
        btn.setText("导出中...")
        worker = _AsyncExportThread(fn, path, parent=self)
        self._export_workers.append(worker)

        def _cleanup() -> None:
            btn.setEnabled(True)
            btn.setText("导出 CSV")
            if worker in self._export_workers:
                self._export_workers.remove(worker)
            worker.deleteLater()

        def _on_ok(cnt: int, out_path: str) -> None:
            _cleanup()
            u = self._get_user()
            if u:
                self.db.add_operation_log(
                    u.username,
                    u.role,
                    "日志管理",
                    action_name,
                    Path(out_path).name,
                    f"导出 {cnt} 条{kind_label}至 {out_path}",
                    "成功",
                )
            QMessageBox.information(
                self, "导出完成", f"已导出 {cnt} 条{kind_label}至：\n{out_path}"
            )
            self.refresh()

        def _on_err(err: str) -> None:
            _cleanup()
            QMessageBox.warning(self, "导出失败", f"导出{kind_label}失败：\n{err}")

        worker.finished_ok.connect(_on_ok)
        worker.failed.connect(_on_err)
        worker.start()

    # ==================== 操作日志查询/导出/清理 ====================
    def _op_filters(self) -> dict[str, str]:
        return {
            "start_ts": self.op_start.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            if self.op_use_time.isChecked()
            else "",
            "end_ts": self.op_end.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            if self.op_use_time.isChecked()
            else "",
            "username": ""
            if self.op_user.currentIndex() <= 0
            else self.op_user.currentText(),
            "module": ""
            if self.op_module.currentIndex() <= 0
            else self.op_module.currentText(),
            "result": ""
            if self.op_result.currentIndex() <= 0
            else self.op_result.currentText(),
            "keyword": self.op_kw.text().strip(),
        }

    def _op_search(self) -> None:
        self._op_page = 0
        self._load_op_logs()
        self._refresh_stats()

    def _op_reset(self) -> None:
        self.op_use_time.setChecked(False)
        self.op_start.setDateTime(QDateTime.currentDateTime().addDays(-7))
        self.op_end.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.op_user.setCurrentIndex(0)
        self.op_module.setCurrentIndex(0)
        self.op_result.setCurrentIndex(0)
        self.op_kw.clear()
        self._op_search()

    def _op_turn(self, delta: int) -> None:
        size = int(self.op_size.currentData() or 100)
        max_page = max(0, (self._op_total - 1) // size)
        self._op_page = max(0, min(max_page, self._op_page + delta))
        self._load_op_logs()

    def _load_op_logs(self) -> None:
        size = int(self.op_size.currentData() or 100)
        f = self._op_filters()
        rows, total = self.db.query_operation_logs(
            **f, limit=size, offset=self._op_page * size
        )
        self._op_total = total
        pages = max(1, (total + size - 1) // size)
        if self._op_page >= pages:
            self._op_page = pages - 1
        self.op_lbl_page.setText(
            f"共 {total} 条记录  |  第 {self._op_page + 1} / {pages} 页"
        )
        self.op_btn_prev.setEnabled(self._op_page > 0)
        self.op_btn_next.setEnabled(self._op_page + 1 < pages)

        self.op_table.setRowCount(len(rows))
        for r_idx, item in enumerate(rows):
            vals = [
                str(item.id),
                item.ts,
                item.username,
                ROLE_LABELS.get(item.role, item.role),
                item.module,
                item.action,
                item.target,
                item.detail,
                item.result,
            ]
            for c_idx, txt in enumerate(vals):
                cell = QTableWidgetItem(txt)
                if c_idx == 8:
                    color = (
                        _t().green
                        if item.result == "成功"
                        else (_t().red if item.result == "失败" else _t().yellow)
                    )
                    cell.setForeground(QColor(color))
                elif c_idx == 4:
                    cell.setForeground(QColor(_t().accent))
                self.op_table.setItem(r_idx, c_idx, cell)

    def _op_export(self) -> None:
        default_name = str(self._export_dir / "ems_operation_logs.csv")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出操作日志为 CSV", default_name, "CSV 文件 (*.csv)"
        )
        if not path:
            return
        filters = self._op_filters()
        self._start_async_export(
            self.op_btn_export,
            "导出操作日志",
            "操作日志",
            path,
            lambda: self.db.export_operation_logs_csv(path, **filters),
        )

    def _op_clear(self) -> None:
        u = self._get_user()
        if not u or not u.is_admin:
            QMessageBox.warning(self, "权限不足", "仅管理员可清空数据库日志。")
            return
        ans = QMessageBox.question(
            self,
            "确认清空",
            "确定要清空 SQLite 数据库中的所有历史操作日志吗？此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        removed = self.db.clear_operation_logs()
        # 保留本次清空操作本身的审计记录
        self.db.add_operation_log(
            u.username,
            u.role,
            "日志管理",
            "清空操作日志",
            "operation_logs",
            f"管理员清空了 {removed} 条历史操作日志",
            "成功",
        )
        self.refresh()

    # ==================== 系统日志查询/导出/清理 ====================
    def _sys_filters(self) -> dict[str, str]:
        return {
            "start_ts": self.sys_start.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            if self.sys_use_time.isChecked()
            else "",
            "end_ts": self.sys_end.dateTime().toString("yyyy-MM-dd HH:mm:ss")
            if self.sys_use_time.isChecked()
            else "",
            "level": ""
            if self.sys_level.currentIndex() <= 0
            else self.sys_level.currentText(),
            "source": ""
            if self.sys_source.currentIndex() <= 0
            else self.sys_source.currentText(),
            "keyword": self.sys_kw.text().strip(),
        }

    def _sys_search(self) -> None:
        self._sys_page = 0
        self._load_sys_logs()
        self._refresh_stats()

    def _sys_reset(self) -> None:
        self.sys_use_time.setChecked(False)
        self.sys_start.setDateTime(QDateTime.currentDateTime().addDays(-7))
        self.sys_end.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.sys_level.setCurrentIndex(0)
        self.sys_source.setCurrentIndex(0)
        self.sys_kw.clear()
        self._sys_search()

    def _sys_turn(self, delta: int) -> None:
        size = int(self.sys_size.currentData() or 100)
        max_page = max(0, (self._sys_total - 1) // size)
        self._sys_page = max(0, min(max_page, self._sys_page + delta))
        self._load_sys_logs()

    def _load_sys_logs(self) -> None:
        size = int(self.sys_size.currentData() or 100)
        f = self._sys_filters()
        rows, total = self.db.query_system_logs(
            **f, limit=size, offset=self._sys_page * size
        )
        self._sys_total = total
        pages = max(1, (total + size - 1) // size)
        if self._sys_page >= pages:
            self._sys_page = pages - 1
        self.sys_lbl_page.setText(
            f"共 {total} 条记录  |  第 {self._sys_page + 1} / {pages} 页"
        )
        self.sys_btn_prev.setEnabled(self._sys_page > 0)
        self.sys_btn_next.setEnabled(self._sys_page + 1 < pages)

        self.sys_table.setRowCount(len(rows))
        level_colors = {
            LEVEL_INFO: _t().text,
            LEVEL_WARN: _t().yellow,
            LEVEL_ALARM: _t().red,
            LEVEL_ERROR: _t().red,
        }
        for r_idx, item in enumerate(rows):
            vals = [str(item.id), item.ts, item.level, item.source, item.message]
            lvl_col = level_colors.get(item.level, _t().text)
            for c_idx, txt in enumerate(vals):
                cell = QTableWidgetItem(txt)
                if c_idx == 2:
                    cell.setForeground(QColor(lvl_col))
                elif c_idx == 4 and item.level in (LEVEL_ALARM, LEVEL_ERROR):
                    cell.setForeground(QColor(_t().red))
                elif c_idx == 3:
                    cell.setForeground(QColor(_t().accent))
                self.sys_table.setItem(r_idx, c_idx, cell)

    def _sys_export(self) -> None:
        default_name = str(self._export_dir / "ems_system_logs.csv")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出系统日志为 CSV", default_name, "CSV 文件 (*.csv)"
        )
        if not path:
            return
        filters = self._sys_filters()
        self._start_async_export(
            self.sys_btn_export,
            "导出系统日志",
            "系统日志",
            path,
            lambda: self.db.export_system_logs_csv(path, **filters),
        )

    def _sys_clear(self) -> None:
        u = self._get_user()
        if not u or not u.is_admin:
            QMessageBox.warning(self, "权限不足", "仅管理员可清空数据库日志。")
            return
        ans = QMessageBox.question(
            self,
            "确认清空",
            "确定要清空 SQLite 数据库中的所有历史系统/告警日志吗？此操作不可撤销。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        removed = self.db.clear_system_logs()
        self.db.add_operation_log(
            u.username,
            u.role,
            "日志管理",
            "清空系统日志",
            "system_logs",
            f"管理员清空了 {removed} 条历史系统日志",
            "成功",
        )
        self.refresh()
