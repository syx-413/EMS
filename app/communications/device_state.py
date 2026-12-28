"""主站轮询状态。过期结果不更新任何字段，无效帧清空测量值。"""
from dataclasses import dataclass
from typing import Generic, TypeVar

from protocols.cms_modbus import CmsData, POINTS
from protocols.pcs_modbus import PcsData, REG_COUNT
from .cms_config import CmsConfig
from .cms_worker import CmsPollResult
from .pcs_config import PcsConfig
from .pcs_worker import PcsPollResult

Data = TypeVar("Data", CmsData, PcsData)


def endpoint(config: CmsConfig | PcsConfig) -> str:
    # 告警产生和状态栏查询都用这个名字。COM3 上的站 2 和站 3 不能共用一份告警。
    port = "模拟" if isinstance(config, CmsConfig) and config.simulate else config.port
    return port if config.slave_id == 1 else f"{port} · 站 {config.slave_id}"


@dataclass
class DeviceState(Generic[Data]):
    data: Data | None = None
    error: str = ""
    stats: str = "成功 0 / 失败 0"

    def _apply(self, source: str, data: Data | None, expected: int,
               result: CmsPollResult | PcsPollResult) -> None:
        self.error = result.error
        if data is not None and (not data.comm_ok or len(data.raw) != expected):
            data = None
            self.error = result.error or f"{source} 响应数据无效"
        self.data = data
        self.stats = f"成功 {result.ok_count} / 失败 {result.fail_count}"


# accept 返回 True 只表示“这条消息属于当前任务”。读超时同样要接收，
# 否则屏幕会一直留着上一次的好数据。有没有可用读数要看 data。
class CmsState(DeviceState[CmsData]):
    def accept(self, result: CmsPollResult, config: CmsConfig, revision: int) -> bool:
        if (not config.collecting or result.port != config.port
                or result.revision != revision or result.simulate != config.simulate):
            return False
        self._apply("CMS", result.data, len(POINTS), result)
        return True


# 假设 COM3 刚停采又重启，旧响应可能还排在 Qt 事件队列里。
# 端口名相同，revision 却不同，靠它识别上一轮采集的消息。
class PcsState(DeviceState[PcsData]):
    def accept(self, result: PcsPollResult, config: PcsConfig, revision: int) -> bool:
        if (not config.collecting or not result.collecting
                or result.port != config.port or result.revision != revision):
            return False
        self._apply("PCS", result.data, REG_COUNT, result)
        return True
