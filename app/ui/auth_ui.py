# -*- coding: utf-8 -*-
"""用户登录、密码修改与用户管理界面"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..storage.db import (
    ALL_ROLES,
    LEVEL_INFO,
    LEVEL_WARN,
    ROLE_LABELS,
    EmsDatabase,
    User,
)
from .theme import current_theme, install_glass_backdrop


def _t():
    """打开对话框时读取当前主题，避免沿用模块导入时的旧颜色。"""
    return current_theme()


class LoginDialog(QDialog):
    """系统登录 / 切换用户对话框。"""

    def __init__(
        self,
        db: EmsDatabase,
        switch_mode: bool = False,
        parent=None,
    ):
        """首次登录与切换账号共用表单，switch_mode 决定提示语和操作日志类型。"""
        super().__init__(parent)
        self.db = db
        self.switch_mode = switch_mode
        self.user: Optional[User] = None

        self.setWindowTitle(
            "切换用户 — 储能柜EMS" if switch_mode else "用户登录 — 储能柜EMS"
        )
        self.setMinimumSize(440, 320)
        self.setModal(True)
        self._glass_bg = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        # 顶部横幅
        banner = QFrame(self)
        banner.setObjectName("loginBanner")
        bl = QVBoxLayout(banner)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.setSpacing(2)
        title = QLabel("台区储能 EMS 监控系统")
        title.setStyleSheet(
            f"color:{_t().accent};font-size:18px;font-weight:bold;background:transparent;"
        )
        sub = QLabel(
            "请选择操作员账号并验证密码"
            if not switch_mode
            else "选择目标账号并输入密码以切换操作员"
        )
        sub.setStyleSheet(f"color:{_t().muted};font-size:12px;background:transparent;")
        bl.addWidget(title)
        bl.addWidget(sub)
        root.addWidget(banner)

        # 表单
        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.cb_user = QComboBox(self)
        users = [u for u in self.db.list_users() if u.enabled]
        if not users:
            users = self.db.list_users()
        for u in users:
            suffix = "" if u.enabled else " [已禁用]"
            self.cb_user.addItem(
                f"{u.username}  —  {u.display_name}（{u.role_label}）{suffix}",
                u.username,
            )
        idx_admin = self.cb_user.findData("admin")
        if idx_admin >= 0:
            self.cb_user.setCurrentIndex(idx_admin)

        self.ed_pwd = QLineEdit(self)
        self.ed_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pwd.setPlaceholderText("请输入密码")

        self.chk_show = QCheckBox("显示密码", self)
        self.chk_show.toggled.connect(
            lambda checked: self.ed_pwd.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )

        form.addRow("用户名：", self.cb_user)
        form.addRow("密  码：", self.ed_pwd)
        form.addRow("", self.chk_show)
        root.addLayout(form)

        # 错误提示
        self.lbl_err = QLabel("", self)
        self.lbl_err.setStyleSheet(f"color:{_t().red};font-size:12px;")
        self.lbl_err.setWordWrap(True)
        root.addWidget(self.lbl_err)

        hint = QLabel(
            "首次登录后，请通过右上角的用户菜单修改初始密码。",
            self,
        )
        hint.setStyleSheet(f"color:{_t().muted};font-size:11px;")
        hint.setWordWrap(True)
        root.addWidget(hint)

        root.addStretch(1)

        # 按钮
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_cancel = QPushButton("取消" if switch_mode else "退出", self)
        self.btn_login = QPushButton("登 录", self)
        self.btn_login.setObjectName("btnPrimary")
        self.btn_login.setDefault(True)
        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_login)
        root.addLayout(btns)

        self.btn_cancel.clicked.connect(self.reject)
        self.btn_login.clicked.connect(self._on_submit)
        self.cb_user.currentIndexChanged.connect(self._on_user_changed)
        self.ed_pwd.returnPressed.connect(self._on_submit)

        self.ed_pwd.setFocus()

    def _on_user_changed(self) -> None:
        """切换候选账号后清空密码和错误，防止沿用上一位用户的输入。"""
        self.lbl_err.clear()
        self.ed_pwd.clear()
        self.ed_pwd.setFocus()

    def _on_submit(self) -> None:
        """认证成功后才设置 user 并接受对话框。失败时保留表单供用户重试。"""
        # 下拉框显示名称和角色，认证使用 currentData 中的用户名，不能依赖显示文本。
        uname = str(self.cb_user.currentData() or "").strip()
        pwd = self.ed_pwd.text()
        # 审计日志可记录用户名和验证结果，禁止把密码、盐或哈希拼进日志详情。
        user, err = self.db.authenticate(uname, pwd)
        if user is None:
            self.lbl_err.setText(err)
            self.db.add_operation_log(
                username=uname or "未知",
                role="-",
                module="认证",
                action="切换用户" if self.switch_mode else "用户登录",
                target=uname,
                detail=err,
                result="失败",
            )
            self.db.add_system_log(
                f"登录失败（账号：{uname or '空'}，原因：{err}）",
                level=LEVEL_WARN,
                source="AUTH",
            )
            self.ed_pwd.selectAll()
            self.ed_pwd.setFocus()
            return

        self.user = user
        self.db.add_operation_log(
            username=user.username,
            role=user.role,
            module="认证",
            action="切换用户" if self.switch_mode else "用户登录",
            target=user.username,
            detail=f"{user.display_name}（{user.role_label}）登录成功",
            result="成功",
        )
        self.db.add_system_log(
            f"用户 {user.username}（{user.role_label}）登录系统",
            level=LEVEL_INFO,
            source="AUTH",
        )
        self.accept()


class ChangePasswordDialog(QDialog):
    """当前用户修改密码对话框。"""

    def __init__(self, db: EmsDatabase, user: User, parent=None):
        """绑定当前登录账号，分别收集旧密码、新密码及二次确认。"""
        super().__init__(parent)
        self.db = db
        self.user = user

        self.setWindowTitle(f"修改密码 — {user.username}")
        self.setMinimumSize(400, 255)
        self.setModal(True)
        self._glass_bg = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        self.ed_old = QLineEdit(self)
        self.ed_old.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_new = QLineEdit(self)
        self.ed_new.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_new.setPlaceholderText("至少 6 位字符")
        self.ed_confirm = QLineEdit(self)
        self.ed_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        chk_show = QCheckBox("显示密码", self)
        chk_show.toggled.connect(
            lambda checked: [
                ed.setEchoMode(
                    QLineEdit.EchoMode.Normal
                    if checked
                    else QLineEdit.EchoMode.Password
                )
                for ed in (self.ed_old, self.ed_new, self.ed_confirm)
            ]
        )

        form.addRow("原密码：", self.ed_old)
        form.addRow("新密码：", self.ed_new)
        form.addRow("确认新密码：", self.ed_confirm)
        form.addRow("", chk_show)
        root.addLayout(form)

        self.lbl_err = QLabel("", self)
        self.lbl_err.setStyleSheet(f"color:{_t().red};font-size:12px;")
        self.lbl_err.setWordWrap(True)
        root.addWidget(self.lbl_err)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("取消", self)
        btn_ok = QPushButton("确认修改", self)
        btn_ok.setObjectName("btnPrimary")
        btn_ok.setDefault(True)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self._on_save)
        self.ed_confirm.returnPressed.connect(self._on_save)

    def _on_save(self) -> None:
        """核对两次输入后交给数据库验证原密码，只记录改密结果。"""
        old_p = self.ed_old.text()
        new_p = self.ed_new.text()
        cfm_p = self.ed_confirm.text()
        if new_p != cfm_p:
            self.lbl_err.setText("两次输入的新密码不一致")
            return
        ok, err = self.db.change_password(self.user.username, old_p, new_p)
        if not ok:
            self.lbl_err.setText(err)
            self.db.add_operation_log(
                self.user.username,
                self.user.role,
                "认证",
                "修改密码",
                self.user.username,
                err,
                "失败",
            )
            return
        self.db.add_operation_log(
            self.user.username,
            self.user.role,
            "认证",
            "修改密码",
            self.user.username,
            "用户修改个人登录密码",
            "成功",
        )
        QMessageBox.information(self, "修改密码", "密码修改成功，下次登录生效。")
        self.accept()


class _UserEditDialog(QDialog):
    """新增 / 编辑用户表单对话框（内置校验，校验失败不关闭弹窗不丢失输入）。"""

    def __init__(
        self,
        db: EmsDatabase,
        operator_username: str,
        user: Optional[User] = None,
        parent=None,
    ):
        """新建账号时收集初始密码，编辑已有账号时固定用户名并保留其凭据。"""
        super().__init__(parent)
        self.db = db
        self.operator_username = operator_username
        self.target_user = user
        self.editing = user is not None
        self.saved_values: dict = {}

        self.setWindowTitle("编辑用户" if self.editing else "新增用户")
        self.setMinimumSize(420, 330 if not self.editing else 255)
        self.setModal(True)
        self._glass_bg = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        form.setLabelAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )

        self.ed_username = QLineEdit(self)
        self.ed_username.setPlaceholderText("英文字母/数字，如 ops01")
        self.ed_display = QLineEdit(self)
        self.ed_display.setPlaceholderText("中文显示名（留空则同用户名）")
        self.cb_role = QComboBox(self)
        for r in ALL_ROLES:
            self.cb_role.addItem(ROLE_LABELS[r], r)
        self.chk_enabled = QCheckBox("启用账号", self)
        self.chk_enabled.setChecked(True)

        form.addRow("用户名：", self.ed_username)
        form.addRow("显示名：", self.ed_display)
        form.addRow("角  色：", self.cb_role)

        self.ed_pwd = None
        self.ed_pwd_confirm = None
        if not self.editing:
            self.ed_pwd = QLineEdit(self)
            self.ed_pwd.setEchoMode(QLineEdit.EchoMode.Password)
            self.ed_pwd.setPlaceholderText("初始密码（至少 6 位）")
            self.ed_pwd_confirm = QLineEdit(self)
            self.ed_pwd_confirm.setEchoMode(QLineEdit.EchoMode.Password)
            self.ed_pwd_confirm.setPlaceholderText("再次输入初始密码")
            chk_show = QCheckBox("显示密码", self)
            chk_show.toggled.connect(
                lambda checked: [
                    ed.setEchoMode(
                        QLineEdit.EchoMode.Normal
                        if checked
                        else QLineEdit.EchoMode.Password
                    )
                    for ed in (self.ed_pwd, self.ed_pwd_confirm)
                    if ed is not None
                ]
            )
            form.addRow("初始密码：", self.ed_pwd)
            form.addRow("确认密码：", self.ed_pwd_confirm)
            form.addRow("", chk_show)

        form.addRow("状  态：", self.chk_enabled)
        root.addLayout(form)

        if user is not None:
            self.ed_username.setText(user.username)
            self.ed_username.setEnabled(False)
            self.ed_display.setText(user.display_name)
            idx = self.cb_role.findData(user.role)
            if idx >= 0:
                self.cb_role.setCurrentIndex(idx)
            self.chk_enabled.setChecked(user.enabled)
            if user.username == operator_username:
                self.chk_enabled.setEnabled(False)
                self.chk_enabled.setToolTip("当前已登录账号不可自我禁用")

        self.lbl_err = QLabel("", self)
        self.lbl_err.setStyleSheet(f"color:{_t().red};font-size:12px;")
        self.lbl_err.setWordWrap(True)
        root.addWidget(self.lbl_err)

        root.addStretch(1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("取消", self)
        btn_ok = QPushButton("保存", self)
        btn_ok.setObjectName("btnPrimary")
        btn_ok.setDefault(True)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self._on_save)
        if self.ed_pwd_confirm is not None:
            self.ed_pwd_confirm.returnPressed.connect(self._on_save)
        else:
            self.ed_display.returnPressed.connect(self._on_save)

    def _on_save(self) -> None:
        """仅在用户信息写入成功后填充 saved_values，供上层记录本次变更。"""
        uname = self.ed_username.text().strip()
        dname = self.ed_display.text().strip()
        role = self.cb_role.currentData()
        enabled = self.chk_enabled.isChecked()

        if not self.editing:
            pwd = self.ed_pwd.text() if self.ed_pwd is not None else ""
            cfm = self.ed_pwd_confirm.text() if self.ed_pwd_confirm is not None else ""
            if pwd != cfm:
                self.lbl_err.setText("两次输入的初始密码不一致")
                assert self.ed_pwd_confirm is not None
                self.ed_pwd_confirm.selectAll()
                self.ed_pwd_confirm.setFocus()
                return
            ok, err = self.db.create_user(uname, dname, role, pwd, enabled)
        else:
            assert self.target_user is not None
            ok, err = self.db.update_user(
                self.target_user.username,
                dname,
                role,
                enabled,
                operator_username=self.operator_username,
            )

        if not ok:
            self.lbl_err.setText(err)
            return

        # 该字典会被用户管理页写入操作日志，故意排除密码字段。
        self.saved_values = {
            "username": uname,
            "display_name": dname or uname,
            "role": role,
            "enabled": enabled,
        }
        self.accept()


class _ResetPasswordDialog(QDialog):
    """管理员重置用户密码对话框（内置确认与校验）。"""

    def __init__(self, db: EmsDatabase, username: str, parent=None):
        """绑定要重置密码的目标账号，管理员身份由用户管理入口核验。"""
        super().__init__(parent)
        self.db = db
        self.username = username

        self.setWindowTitle(f"重置密码 — {username}")
        self.setMinimumSize(400, 225)
        self.setModal(True)
        self._glass_bg = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(8)
        self.ed_pwd = QLineEdit(self)
        self.ed_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pwd.setPlaceholderText("输入新密码（至少 6 位）")
        self.ed_cfm = QLineEdit(self)
        self.ed_cfm.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_cfm.setPlaceholderText("再次输入新密码")
        chk_show = QCheckBox("显示密码", self)
        chk_show.toggled.connect(
            lambda checked: [
                ed.setEchoMode(
                    QLineEdit.EchoMode.Normal
                    if checked
                    else QLineEdit.EchoMode.Password
                )
                for ed in (self.ed_pwd, self.ed_cfm)
                if ed is not None
            ]
        )
        form.addRow("新密码：", self.ed_pwd)
        form.addRow("确认密码：", self.ed_cfm)
        form.addRow("", chk_show)
        root.addLayout(form)

        self.lbl_err = QLabel("", self)
        self.lbl_err.setStyleSheet(f"color:{_t().red};font-size:12px;")
        self.lbl_err.setWordWrap(True)
        root.addWidget(self.lbl_err)

        root.addStretch(1)

        btns = QHBoxLayout()
        btns.addStretch(1)
        b_cancel = QPushButton("取消", self)
        b_ok = QPushButton("确认重置", self)
        b_ok.setObjectName("btnPrimary")
        b_ok.setDefault(True)
        btns.addWidget(b_cancel)
        btns.addWidget(b_ok)
        root.addLayout(btns)

        b_cancel.clicked.connect(self.reject)
        b_ok.clicked.connect(self._on_submit)
        self.ed_cfm.returnPressed.connect(self._on_submit)
        self.ed_pwd.setFocus()

    def _on_submit(self) -> None:
        """两次新密码一致后请求重置，校验失败时保留表单并在原处显示错误。"""
        pwd = self.ed_pwd.text()
        if pwd != self.ed_cfm.text():
            self.lbl_err.setText("两次输入的新密码不一致")
            self.ed_cfm.selectAll()
            self.ed_cfm.setFocus()
            return
        ok, err = self.db.reset_password(self.username, pwd)
        if not ok:
            self.lbl_err.setText(err)
            return
        self.accept()


class UserManageDialog(QDialog):
    """管理员用户管理对话框。"""

    def __init__(self, db: EmsDatabase, current_user: User, parent=None):
        """绑定发起操作的管理员身份，新增、修改、重置和删除都以该身份记录审计日志。"""
        super().__init__(parent)
        self.db = db
        self.current_user = current_user
        self._users: list[User] = []

        self.setWindowTitle("用户管理 — 储能柜EMS")
        self.setMinimumSize(780, 440)
        self.resize(860, 480)
        self.setModal(True)
        self._glass_bg = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        lbl = QLabel(f"系统账号列表（当前管理员：{current_user.username}）", self)
        lbl.setStyleSheet(f"color:{_t().accent};font-weight:bold;font-size:14px;")
        top.addWidget(lbl)
        top.addStretch(1)

        btn_add = QPushButton("新增用户", self)
        btn_add.setObjectName("btnPrimary")
        btn_edit = QPushButton("编辑", self)
        btn_reset = QPushButton("重置密码", self)
        btn_del = QPushButton("删除用户", self)
        btn_del.setObjectName("btnDanger")
        for b in (btn_add, btn_edit, btn_reset, btn_del):
            top.addWidget(b)
        root.addLayout(top)

        self.table = QTableWidget(0, 6, self)
        self.table.setHorizontalHeaderLabels(
            ["用户名", "显示名称", "角色权限", "状态", "创建时间", "最近登录"]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        hdr = self.table.horizontalHeader()
        col_widths = [110, 140, 120, 72, 165, 165]
        for i, wd in enumerate(col_widths):
            self.table.setColumnWidth(i, wd)
            hdr.setSectionResizeMode(i, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        note = QLabel(
            "权限说明：管理员（全部功能+用户管理+日志清理）｜ 操作员（设备控制+策略参数+日志导出）｜ 值班员（只读监控+日志查询）",
            self,
        )
        note.setStyleSheet(f"color:{_t().muted};font-size:11px;")
        note.setWordWrap(True)
        bottom.addWidget(note, 1)
        btn_close = QPushButton("关闭", self)
        bottom.addWidget(btn_close)
        root.addLayout(bottom)

        btn_add.clicked.connect(self._on_add)
        btn_edit.clicked.connect(self._on_edit)
        btn_reset.clicked.connect(self._on_reset_pwd)
        btn_del.clicked.connect(self._on_delete)
        btn_close.clicked.connect(self.accept)
        self.table.doubleClicked.connect(self._on_edit)

        self._reload()

    def _reload(self, select_username: str = "") -> None:
        """重新读取账号列表，优先按用户名恢复选中项，避免增删后行号指向其他账号。"""
        if not select_username and 0 <= self.table.currentRow() < len(self._users):
            select_username = self._users[self.table.currentRow()].username
        self._users = self.db.list_users()
        self.table.setRowCount(len(self._users))
        target_row = 0
        for row, u in enumerate(self._users):
            if u.username == select_username:
                target_row = row
            vals = [
                u.username,
                u.display_name,
                u.role_label,
                "启用" if u.enabled else "禁用",
                u.created_at,
                u.last_login_at or "-",
            ]
            for col, text in enumerate(vals):
                it = QTableWidgetItem(text)
                if col == 3:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    it.setForeground(QColor(_t().green if u.enabled else _t().red))
                elif col == 2:
                    it.setForeground(
                        QColor(
                            _t().yellow
                            if u.is_admin
                            else (_t().accent if u.can_control else _t().muted)
                        )
                    )
                self.table.setItem(row, col, it)
        if self._users:
            self.table.selectRow(target_row)

    def _selected_user(self) -> Optional[User]:
        """按当前表格行取用户对象，没有有效选中项时提示并返回 None。"""
        # 这里依赖表格顺序与 _users 一致。若启用表头排序，需改为按用户名查找。
        row = self.table.currentRow()
        if 0 <= row < len(self._users):
            return self._users[row]
        QMessageBox.information(self, "提示", "请先在列表中选择一个用户。")
        return None

    def _on_add(self) -> None:
        """创建成功后记录账号和角色，并选中新建账号。"""
        dlg = _UserEditDialog(
            self.db, self.current_user.username, user=None, parent=self
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        v = dlg.saved_values
        self.db.add_operation_log(
            self.current_user.username,
            self.current_user.role,
            "用户管理",
            "新增用户",
            v["username"],
            f"显示名={v['display_name']}，角色={ROLE_LABELS.get(v['role'], v['role'])}，状态={'启用' if v['enabled'] else '禁用'}",
            "成功",
        )
        self._reload(select_username=v["username"])

    def _on_edit(self) -> None:
        """用选中用户填充编辑表单，保存后重新加载账号列表。"""
        target = self._selected_user()
        if target is None:
            return
        dlg = _UserEditDialog(
            self.db, self.current_user.username, user=target, parent=self
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        v = dlg.saved_values
        self.db.add_operation_log(
            self.current_user.username,
            self.current_user.role,
            "用户管理",
            "修改用户",
            target.username,
            f"显示名:{target.display_name}->{v['display_name']}；"
            f"角色:{target.role_label}->{ROLE_LABELS.get(v['role'], v['role'])}；"
            f"状态:{'启用' if target.enabled else '禁用'}->{'启用' if v['enabled'] else '禁用'}",
            "成功",
        )
        self._reload(select_username=target.username)

    def _on_reset_pwd(self) -> None:
        """要求管理员确认目标账号的新密码，审计记录仅包含操作者和目标账号。"""
        target = self._selected_user()
        if target is None:
            return
        dlg = _ResetPasswordDialog(self.db, target.username, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.db.add_operation_log(
            self.current_user.username,
            self.current_user.role,
            "用户管理",
            "重置密码",
            target.username,
            f"管理员重置用户 {target.username} 的登录密码",
            "成功",
        )
        QMessageBox.information(
            self, "重置密码", f"已重置用户 {target.username} 的密码。"
        )

    def _on_delete(self) -> None:
        """确认后按用户名删除，数据库再次检查当前登录账号和最后一个启用的管理员。"""
        target = self._selected_user()
        if target is None:
            return
        ans = QMessageBox.question(
            self,
            "确认删除",
            f"确定要永久删除用户 '{target.username}'（{target.display_name}）吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        ok, err = self.db.delete_user(
            target.username, operator_username=self.current_user.username
        )
        if not ok:
            QMessageBox.warning(self, "删除失败", err)
            return
        self.db.add_operation_log(
            self.current_user.username,
            self.current_user.role,
            "用户管理",
            "删除用户",
            target.username,
            f"删除账号 {target.username}（{target.role_label}）",
            "成功",
        )
        self._reload()


class AdminAuthDialog(QDialog):
    """非管理员退出系统时的管理员密码二次验证对话框。"""

    def __init__(
        self,
        db: EmsDatabase,
        current_user: Optional[User],
        action_desc: str = "退出储能柜 EMS 监控系统",
        parent=None,
    ):
        """列出可用管理员，请求为当前用户的退出操作单独授权。"""
        super().__init__(parent)
        self.db = db
        self.current_user = current_user
        self.action_desc = action_desc
        self.authorized_by: Optional[User] = None

        self.setWindowTitle("管理员授权验证 — 储能柜EMS")
        self.setMinimumSize(400, 235)
        self.setModal(True)
        self._glass_bg = install_glass_backdrop(self)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(10)

        banner = QFrame(self)
        banner.setObjectName("loginBanner")
        bl = QVBoxLayout(banner)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(2)
        title = QLabel("需要管理员密码授权", banner)
        title.setStyleSheet(
            f"color:{_t().yellow};font-size:15px;font-weight:bold;background:transparent;"
        )
        cur_txt = (
            f"{current_user.display_name}（{current_user.role_label}）"
            if current_user
            else "当前用户"
        )
        sub = QLabel(
            f"{cur_txt}无直接退出权限，请输入管理员密码以{action_desc}。", banner
        )
        sub.setStyleSheet(f"color:{_t().muted};font-size:12px;background:transparent;")
        sub.setWordWrap(True)
        bl.addWidget(title)
        bl.addWidget(sub)
        root.addWidget(banner)

        form = QFormLayout()
        form.setSpacing(8)
        self.cb_admin = QComboBox(self)
        admins = [u for u in self.db.list_users() if u.is_admin and u.enabled]
        for u in admins:
            self.cb_admin.addItem(f"{u.username}  —  {u.display_name}", u.username)
        self.ed_pwd = QLineEdit(self)
        self.ed_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.ed_pwd.setPlaceholderText("请输入管理员密码")

        form.addRow("管理员账号：", self.cb_admin)
        form.addRow("退出密码：", self.ed_pwd)
        root.addLayout(form)

        self.lbl_err = QLabel("", self)
        self.lbl_err.setStyleSheet(f"color:{_t().red};font-size:12px;")
        self.lbl_err.setWordWrap(True)
        root.addWidget(self.lbl_err)

        btns = QHBoxLayout()
        btns.addStretch(1)
        btn_cancel = QPushButton("取消", self)
        btn_ok = QPushButton("验证并退出", self)
        btn_ok.setObjectName("btnDanger")
        btn_ok.setDefault(True)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_ok)
        root.addLayout(btns)

        btn_cancel.clicked.connect(self.reject)
        btn_ok.clicked.connect(self._on_verify)
        self.cb_admin.currentIndexChanged.connect(
            lambda _: (self.lbl_err.clear(), self.ed_pwd.setFocus())
        )
        self.ed_pwd.returnPressed.connect(self._on_verify)
        self.ed_pwd.setFocus()

    def _on_verify(self) -> None:
        """验证成功后保存授权人，当前登录用户和管理员的最后登录时间均保持不变。"""
        admin_name = str(self.cb_admin.currentData() or "").strip()
        pwd = self.ed_pwd.text()
        admin_user, err = self.db.verify_admin_password(pwd, username=admin_name)
        uname = self.current_user.username if self.current_user else "未知"
        urole = self.current_user.role if self.current_user else "-"
        if admin_user is None:
            self.lbl_err.setText(err)
            self.db.add_operation_log(
                uname,
                urole,
                "认证",
                "退出密码验证",
                admin_name or "任意管理员",
                f"验证失败：{err}",
                "失败",
            )
            self.db.add_system_log(
                f"用户 {uname} 尝试退出系统但管理员密码验证失败（{err}）",
                level=LEVEL_WARN,
                source="AUTH",
            )
            self.ed_pwd.selectAll()
            self.ed_pwd.setFocus()
            return

        # 退出操作的发起者和授权者可能不同，审计记录分别保存两者的账号。
        self.authorized_by = admin_user
        self.db.add_operation_log(
            uname,
            urole,
            "认证",
            "退出密码验证",
            admin_user.username,
            f"经管理员 {admin_user.username} 授权退出系统",
            "成功",
        )
        self.db.add_system_log(
            f"用户 {uname} 经管理员 {admin_user.username} 密码授权退出系统",
            level=LEVEL_INFO,
            source="AUTH",
        )
        self.accept()
