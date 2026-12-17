"""CMS Modbus RTU 后台采集。"""
from __future__ import annotations

from dataclasses import dataclass

from .cms_config import CmsConfig
from .polling import PollingThread, ProbeResult as CmsProbeResult
from protocols.cms_modbus import CmsData, CmsModbusClient


@dataclass(frozen=True)
class CmsPollResult:
    """同一次采集的读数、错误和统计。data 为空时不得复用上一次的测量值。"""
    data: CmsData | None
    error: str
    ok_count: int
    fail_count: int
    port: str
    simulate: bool
    revision: int = 0


class CmsPollingThread(PollingThread[CmsConfig, CmsModbusClient]):
    """CMS 模拟源和真实串口共用一种结果格式，界面按来源和配置版本接收。"""
    def __init__(self, config: CmsConfig | None = None, parent=None, *, stations=()):
        """仿真初值为 50% SOC、0 kW，随后由界面每个仿真周期更新。"""
        super().__init__(config or CmsConfig(), parent, stations=stations)
        self._hints = (50.0, 0.0)

    def _make_client(self, config: CmsConfig) -> CmsModbusClient:
        """读取 CMS 可配置的波特率与超时，其他串口参数使用协议默认值。"""
        return CmsModbusClient(
            port=config.port, simulate=config.simulate,
            timeout=config.timeout_s, baudrate=config.baudrate, slave_id=config.slave_id,
        )

    def set_hints(self, soc_pct: float, power_kw: float) -> None:
        """成对替换模拟源参考值，避免一次采样混用不同周期的 SOC 和功率。"""
        # 只需最近一个周期的模拟数据，避免长轮询时堆积数百条命令。
        self._hints = (float(soc_pct), float(power_kw))

    def _poll(self) -> CmsPollResult:
        """读取 20 个保持寄存器或生成等价模拟帧，将来源和统计随帧发送。"""
        client = self._client
        # 真实串口分支忽略模拟参考值。结果发出后不要再修改其中的 raw 列表。
        data = client.read_all(*self._hints)
        return CmsPollResult(
            data, client.last_error, client.ok_count, client.fail_count,
            client.port, client.simulate, self._active_revision,
        )
