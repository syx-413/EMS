# -*- coding: utf-8 -*-
"""入口 Python + Qt / PySide6。"""

#
# 开机登录    app/application.py → HmiWindow.__init__ → TaskManager.start_all
# 一个周期    TaskManager.tick → EmsCore.step → 记录采样 → 刷新画面
# 点击启动    SimulationControls → SimulationCommands.set_running → 下一周期计算功率
#
#             app/task_manager.py               启动任务
#             app/communications/polling.py     两条采集线程各自的 while 循环。
from app.application import main

if __name__ == "__main__":
    main()
