"""共享当前登录身份，统一操作授权与审计。切换用户时保留同一个会话对象。"""
from dataclasses import dataclass

from .core.ems_core import EmsCore
from .storage.db import EmsDatabase, LEVEL_WARN, User


@dataclass
# 切换账号只更换 user。按钮和命令都保留对同一个会话的引用，
# 这样先前排队的操作在真正执行时，会按此刻的身份重新判断权限。
class OperatorSession:
    db: EmsDatabase
    core: EmsCore
    user: User | None

    def log(
        self,
        module: str,
        action: str,
        target: str = "",
        detail: str = "",
        result: str = "成功",
    ) -> None:
        """以调用时的账号和角色记录操作，未登录时使用系统身份。"""
        uname = self.user.username if self.user else "system"
        role = self.user.role if self.user else "system"
        self.db.add_operation_log(
            username=uname,
            role=role,
            module=module,
            action=action,
            target=target,
            detail=detail,
            result=result,
        )

    def can_control(self) -> bool:
        """只有已启用的管理员和操作员可修改仿真、计划或 CMS 采集状态。"""
        return self.user is not None and self.user.enabled and self.user.can_control

    def is_admin(self) -> bool:
        """核对当前账号已登录、仍启用且具有管理员角色。"""
        return self.user is not None and self.user.enabled and self.user.is_admin

    def require_control(self, module: str, action: str, target: str = "") -> bool:
        """在操作入口再次检查控制权限，拒绝时记录审计和警告，调用方负责还原控件。"""
        if self.can_control():
            return True
        self.log(module, action, target, "只读角色无权执行控制操作", result="拒绝")
        self.core.log(f"权限拒绝：{action}（当前账号为只读权限）", level=LEVEL_WARN, source="AUTH")
        return False
