# -*- coding: utf-8 -*-
"""台区储能 EMS 系统入口（Python + Qt / PySide6）。"""

from app.ui.hmi import main

# 只有直接启动脚本时才创建 QApplication。测试导入模块时不弹登录窗口，也不打开运行数据库。
if __name__ == "__main__":
    main()
