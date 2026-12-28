"""应用启动、登录和退出清理。"""
import logging
import sqlite3

from PySide6.QtWidgets import QApplication, QDialog

from .paths import DB_PATH
from .storage.db import EmsDatabase
from .ui.auth_ui import LoginDialog
from .ui.hmi import HmiWindow
from .ui.theme import build_qss, set_current_theme


def main():
    """建立应用 共享数据库。登录成功后打开全屏主窗口，取消登录也会执行数据库清理。"""
    app = QApplication([])
    app.setApplicationName("储能柜EMS")

    db = EmsDatabase(DB_PATH) # 加载sqlite

    try:
        saved_theme = db.get_setting("theme", "dark_blue") # 加载主题
        th = set_current_theme(saved_theme)
        app.setStyleSheet(build_qss(th))

        # 这里有两次 exec()。第一次只等登录结果，按“取消”就直接走到关库。
        # 只有登录成功才会创建主窗口，串口采集和仿真计时也从那时开始。
        login = LoginDialog(db, switch_mode=False)
        if login.exec() != QDialog.DialogCode.Accepted or login.user is None:
            return
        w = HmiWindow(db=db, current_user=login.user) # 登录成功
        app.aboutToQuit.connect(w.shutdown)
        w.showFullScreen()                            #全屏
        try:
            # 从这里开始，哪段代码先跑取决于下一个事件。
            # 点按钮看 SimulationControls，等定时器看 TaskManager.tick，收帧看 _on_*_polled。
            app.exec()
        finally:
            # 正常退出时 aboutToQuit 可能已经做过清理，shutdown 用 _closing 防止重复记账。
            w.shutdown()
    finally:
        try:
            db.close()
        except sqlite3.Error:
            logging.getLogger(__name__).exception("关闭 EMS 数据库时检测到写入错误") # 错误处理


if __name__ == "__main__":
    main()
