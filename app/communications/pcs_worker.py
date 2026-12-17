"""PCS Modbus RTU 输入寄存器后台采集。"""
from __future__ import annotations

from dataclasses import dataclass

from .pcs_config import PcsConfig
from .polling import PollingThread
from protocols.pcs_modbus import PcsData, PcsModbusClient


@dataclass(frozen=True)
class PcsPollResult:
    """PCS 单次轮询快照。用 revision 区分同一端口停止后重启产生的不同采集任务。"""
    data: PcsData | None
    error: str
    ok_count: int
    fail_count: int
    port: str
    collecting: bool
    revision: int = 0


class PcsPollingThread(PollingThread[PcsConfig, PcsModbusClient]):
    """只读 PCS 输入寄存器。关闭采集后，模拟画面由界面层自行提供。"""
    def __init__(self, config: PcsConfig | None = None, parent=None, *, stations=()):
        """默认配置不开启采集，线程启动后等待配置或连接测试命令。"""
        super().__init__(config or PcsConfig(), parent, stations=stations)

    def _make_client(self, config: PcsConfig) -> PcsModbusClient:
        """使用协议约定的串口参数构造客户端，重配时重新累计成功和失败次数。"""
        return PcsModbusClient(
            port=config.port, timeout=config.timeout_s, baudrate=config.baudrate, slave_id=config.slave_id,
        )

    def _poll(self) -> PcsPollResult:
        """将同一帧的数据和通信状态一起提交，失败时通过 error 给出原因。"""
        client = self._client
        data = client.read_all()
        # 只有正式采集会到达此处。临时测试独立发送 ProbeResult，不能覆盖监测页。
        return PcsPollResult(
            data, client.last_error, client.ok_count, client.fail_count,
            client.port, True, self._active_revision,
        )
