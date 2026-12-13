# -*- coding: utf-8 -*-
"""日志管理页面（操作日志 + SQLite 系统/告警日志查询与导出）。"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Callable, Optional

from PySide6.QtCore import QDateTime, Qt, QThread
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

from ..storage.db import (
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
    """在渲染时获取当前主题，让切换主题后的新单元格使用新配色。"""
    return current_theme()


def _format_size(num_bytes: int) -> str:
    """按 1024 进位将数据库字节数显示为 B、KB 或 MB。"""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


class _AsyncExportThread(QThread):
    """在后台完成导出。UI 收到 QThread.finished 后才释放线程。"""

    def __init__(self, fn: Callable[[], int], parent=None):
        """保存无参数的导出任务，约定其返回值为导出的记录数。"""
        super().__init__(parent)
        self._fn = fn
        self.count = 0
        self.error = ""

    def run(self) -> None:
        """在线程内记录行数或错误信息，留给界面线程展示。"""
        try:
            self.count = self._fn()
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class LogManagePage(QWidget):
    """第 8 页：SQLite 日志查询、筛选、导出与清理界面。"""

    def __init__(
        self,
        db: EmsDatabase,
        get_user: Callable[[], Optional[User]],
        default_export_dir: Path,
        parent=None,
    ):
        """注入数据库、当前用户查询函数和导出目录，分别维护两类日志的页码。"""
        super().__init__(parent)
        self.db = db
        self._get_user = get_user
        self._export_dir = default_export_dir

        # 数据库偏移量按从 0 开始的页码计算，展示给用户时再加 1。
        self._op_page = 0
        self._op_total = 0
        self._sys_page = 0
        self._sys_total = 0
        # 保留每个工作线程的引用，关窗时还需等它们全部结束才能关闭数据库。
        self._export_workers: list[_AsyncExportThread] = []
        self._closing = False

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
        """构建操作审计的筛选栏、明细表格和翻页控件。"""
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
        """构建系统与告警日志共用的查询页，支持按级别、来源和时间筛选。"""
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
        """按当前角色显示清空按钮，执行清空时仍须复核管理员权限。"""
        is_admin = role == "admin"
        self.op_btn_clear.setVisible(is_admin)
        self.sys_btn_clear.setVisible(is_admin)

    def apply_theme(self) -> None:
        """更新标题颜色并重建两张表中单独设置过前景色的单元格。"""
        th = _t()
        self.lbl_title.setStyleSheet(
            f"color:{th.accent};font-size:16px;font-weight:bold;"
        )
        self.lbl_db_info.setStyleSheet(f"color:{th.muted};font-size:12px;")
        self._load_op_logs()
        self._load_sys_logs()

    def refresh(self) -> None:
        """同步筛选选项、两页查询结果和数据库状态。"""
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
        """从已入库的记录提取筛选项，尽量保留已有选择。"""
        def _refill(combo: QComboBox, items: list[str]) -> None:
            """填充时暂时屏蔽信号，原选项消失后回到“全部”。"""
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
        """显示数据库占用和条数，写入有误时优先提示记录可能不完整。"""
        st = self.db.get_stats()
        if self.db.write_error:
            self.lbl_db_info.setStyleSheet(f"color:{_t().red};font-size:12px;")
            self.lbl_db_info.setText(f"部分日志写入失败，当前仅展示已保存的记录。{self.db.write_error}")
            return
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
        """在后台执行导出与审计，任务结束后由界面线程恢复按钮。"""
        if self._closing:
            return
        btn.setEnabled(False)
        btn.setText("导出中...")
        # 切换账号可能发生在文件写入期间。此处固定发起人，后台任务不可再读取登录控件。
        user = self._get_user()

        def export() -> int:
            """以发起人的身份记录成功或失败，保留异常供线程入口统一处理。"""
            try:
                count = fn()
            except Exception as exc:
                if user:
                    self.db.add_operation_log(
                        user.username, user.role, "日志管理", action_name, Path(path).name,
                        f"导出{kind_label}失败：{exc}", "失败",
                    )
                raise
            if user:
                self.db.add_operation_log(
                    user.username, user.role, "日志管理", action_name, Path(path).name,
                    f"导出 {count} 条{kind_label}至 {path}", "成功",
                )
            return count

        worker = _AsyncExportThread(export, parent=self)
        self._export_workers.append(worker)

        def completed() -> None:
            """收到线程结束信号后释放对象，关窗或切换用户时不显示结果。"""
            self._export_workers.remove(worker)
            worker.deleteLater()
            if self._closing:
                return
            btn.setEnabled(True)
            btn.setText("导出 CSV")
            # 即使新用户有导出权限，也不向其展示前一位用户的文件路径。
            if user != self._get_user():
                return
            if worker.error:
                QMessageBox.warning(self, "导出失败", f"导出{kind_label}失败：\n{worker.error}")
            else:
                QMessageBox.information(
                    self, "导出完成", f"已导出 {worker.count} 条{kind_label}至：\n{path}"
                )
            if not self._closing:
                self.refresh()

        worker.finished.connect(completed)
        worker.start()

    def finish_exports(self) -> None:
        """关闭窗口前等候导出和对应审计日志完成，不再打开完成弹窗。"""
        self._closing = True
        for worker in tuple(self._export_workers):
            worker.wait()

    # ==================== 操作日志查询/导出/清理 ====================
    def _op_filters(self) -> dict[str, str]:
        """将操作页控件转为查询与导出共用的条件，空字符串表示不限。"""
        return {
            # 时间字符串须与数据库中的时间戳格式一致，便于按先后顺序比较。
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
        """从第一页应用新条件，同时更新数据库统计。"""
        self._op_page = 0
        self._load_op_logs()
        self._refresh_stats()

    def _op_reset(self) -> None:
        """清除操作筛选并关闭时间限制，保留可再次勾选的默认日期。"""
        self.op_use_time.setChecked(False)
        self.op_start.setDateTime(QDateTime.currentDateTime().addDays(-7))
        self.op_end.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.op_user.setCurrentIndex(0)
        self.op_module.setCurrentIndex(0)
        self.op_result.setCurrentIndex(0)
        self.op_kw.clear()
        self._op_search()

    def _op_turn(self, delta: int) -> None:
        """按页偏移并限制在上次查询得到的有效页码内。"""
        size = int(self.op_size.currentData() or 100)
        max_page = max(0, (self._op_total - 1) // size)
        self._op_page = max(0, min(max_page, self._op_page + delta))
        self._load_op_logs()

    def _load_op_logs(self) -> None:
        """读取并渲染一页操作记录，按模块和执行结果着色。"""
        size = int(self.op_size.currentData() or 100)
        f = self._op_filters()
        rows, total = self.db.query_operation_logs(
            **f, limit=size, offset=self._op_page * size
        )
        self._op_total = total
        pages = max(1, (total + size - 1) // size)
        # 清空记录或改变分页大小后，旧页码可能越界，需按新的末页偏移量重新查一次。
        if self._op_page >= pages:
            self._op_page = pages - 1
            rows, _ = self.db.query_operation_logs(**f, limit=size, offset=self._op_page * size)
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
            # 调整表头时同步修改 vals 和下面的列索引，否则会给错误的列着色。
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
        """导出符合条件的全部操作记录，翻页参数只用于界面查询。"""
        default_name = str(self._export_dir / "ems_operation_logs.csv")
        path, _ = QFileDialog.getSaveFileName(
            self, "导出操作日志为 CSV", default_name, "CSV 文件 (*.csv)"
        )
        if not path:
            return
        # 先在主线程取值，后台任务只使用普通字典，不跨线程访问 Qt 控件。
        filters = self._op_filters()
        self._start_async_export(
            self.op_btn_export,
            "导出操作日志",
            "操作日志",
            path,
            lambda: self.db.export_operation_logs_csv(path, **filters),
        )

    def _op_clear(self) -> None:
        """管理员确认后清空整张操作日志表，当前筛选条件不限制删除范围。"""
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
        try:
            removed = self.db.clear_operation_logs()
        except sqlite3.Error as exc:
            QMessageBox.warning(self, "清空操作日志失败", str(exc))
            return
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
        """提取系统日志筛选条件，只有勾选时间范围时才传递起止时间。"""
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
        """更改系统查询条件后回到第一页并刷新统计。"""
        self._sys_page = 0
        self._load_sys_logs()
        self._refresh_stats()

    def _sys_reset(self) -> None:
        """取消时间、级别、来源和关键字限制，重新加载系统日志。"""
        self.sys_use_time.setChecked(False)
        self.sys_start.setDateTime(QDateTime.currentDateTime().addDays(-7))
        self.sys_end.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        self.sys_level.setCurrentIndex(0)
        self.sys_source.setCurrentIndex(0)
        self.sys_kw.clear()
        self._sys_search()

    def _sys_turn(self, delta: int) -> None:
        """约束系统日志的目标页码，空结果也保留第 1 页。"""
        size = int(self.sys_size.currentData() or 100)
        max_page = max(0, (self._sys_total - 1) // size)
        self._sys_page = max(0, min(max_page, self._sys_page + delta))
        self._load_sys_logs()

    def _load_sys_logs(self) -> None:
        """显示当前页并突出告警与错误信息，未知级别沿用正文颜色。"""
        size = int(self.sys_size.currentData() or 100)
        f = self._sys_filters()
        rows, total = self.db.query_system_logs(
            **f, limit=size, offset=self._sys_page * size
        )
        self._sys_total = total
        pages = max(1, (total + size - 1) // size)
        # 记录总数可能已减少，沿用原偏移量会把仍有记录的末页显示为空。
        if self._sys_page >= pages:
            self._sys_page = pages - 1
            rows, _ = self.db.query_system_logs(**f, limit=size, offset=self._sys_page * size)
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
        """在界面线程读取筛选条件，后台导出所有匹配的系统与告警记录。"""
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
        """复核管理员身份并确认全表清空，随后在操作日志中留下记录。"""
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
        try:
            removed = self.db.clear_system_logs()
        except sqlite3.Error as exc:
            QMessageBox.warning(self, "清空系统日志失败", str(exc))
            return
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
