"""设备页面共享同一个编辑生命周期。"""
import sqlite3

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QMessageBox

from ..core.layout.repository import LayoutRepository
from ..core.layout.session import EditSession


class LayoutController:
    def __init__(self, window):
        self.window = window
        self.page = window.settings_page.point_page
        self.repository = LayoutRepository(window.db)
        self.session = EditSession(self.repository.load(window.point_views))
        self.page.edit_mode.toggled.connect(self.toggle)

    def _sync_mode(self):
        enabled = self.session.editing
        with QSignalBlocker(self.page.edit_mode):
            self.page.edit_mode.setChecked(enabled)
        self.page.show_editing(enabled)
        for view in self.window.point_views.values():
            view.designer.set_editing(enabled)

    def toggle(self, enabled):
        if enabled:
            if self.window.session.is_admin():
                self.session.begin()
            self._sync_mode()
        elif not self.request_exit():
            with QSignalBlocker(self.page.edit_mode):
                self.page.edit_mode.setChecked(True)

    def save(self, devices):
        if not self.window.session.is_admin() or not self.session.editing:
            return False
        try:
            self.session.commit(devices, self.repository.save)
        except (sqlite3.Error, ValueError) as exc:
            QMessageBox.warning(self.window, "保存失败", str(exc))
            return False
        for device in devices:
            designer = self.window.point_views[device].designer
            designer.update_actions()
            self.window.session.log("点表管理", "保存页面布局", device, f"{len(designer.canvas.tiles)} 个控件")
        return True

    def request_exit(self):
        if not self.session.editing:
            return True
        # 退出编辑时要检查所有设备。用户即便停在 CMS 页，也可能还有一张没保存的 PCS 画面。
        dirty = self.session.pending
        if dirty:
            button = QMessageBox.StandardButton
            answer = QMessageBox.question(
                self.window, "退出编辑模式",
                f"{'、'.join(dirty)} 页面有未保存的布局或绑定修改。是否保存后退出？",
                button.Save | button.Discard | button.Cancel, button.Save)
            if answer == button.Save:
                if not self.save(dirty):
                    return False
            elif answer != button.Discard:
                return False
        self.session.finish()
        self._sync_mode()
        return True
