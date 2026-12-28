"""管理 CMS、PCS 采集线程与 Qt 主线程上的界面刷新。"""
from PySide6.QtCore import QObject, QTimer, Signal

from .communications.cms_config import CmsConfig
from .communications.cms_worker import CmsPollingThread
from .communications.pcs_config import PcsConfig
from .communications.pcs_worker import PcsPollingThread
from .core.ems_core import EmsCore


# 这里有三项工作，两条后台线程。CMS 和 PCS 可以各自等串口，
# 100 ms 定时器则在 Qt 主线程回调。把阻塞读放进 tick，按钮也会跟着等。
class TaskManager(QObject):
    PERIOD_MS = 100
    sample_ready = Signal()

    def __init__(self, parent: QObject, core: EmsCore, cms: CmsConfig, pcs: PcsConfig,
                 *, cms_stations=(), pcs_stations=()):
        super().__init__(parent)
        self.core = core
        self.cms_worker = CmsPollingThread(cms, self, stations=cms_stations)
        self.pcs_worker = PcsPollingThread(pcs, self, stations=pcs_stations)
        self.timer = QTimer(self)
        self.timer.setInterval(self.PERIOD_MS)
        self.timer.timeout.connect(self.tick)

    def start_all(self):
        """在窗口连接完所有信号后启动。"""
        self.cms_worker.start()
        self.pcs_worker.start()
        self.timer.start()

    def tick(self):
        """定时刷新界面，设备采样由串口线程负责。"""
        self.sample_ready.emit()

    def stop_all(self):
        """数据库关闭前停止采集并等待工作线程退出。"""
        self.timer.stop()
        self.cms_worker.stop_polling()
        self.pcs_worker.stop_polling()
