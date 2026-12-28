"""CMS / PCS 共用的串口轮询调度。串口由工作线程独占。"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from typing import Generic, TypeVar

from PySide6.QtCore import QThread, Signal

from ..core.station import valid_station
from .cms_config import CmsConfig
from .pcs_config import PcsConfig
from protocols.cms_modbus import CmsModbusClient
from protocols.pcs_modbus import PcsModbusClient

Config = TypeVar("Config", CmsConfig, PcsConfig)
Client = TypeVar("Client", CmsModbusClient, PcsModbusClient)


@dataclass(frozen=True)
class ProbeResult:
    """单次连接测试结果。耗时从工作线程开始执行测试时算起，单位为毫秒。"""
    ok: bool
    error: str
    port: str
    simulate: bool
    elapsed_ms: int


@dataclass(frozen=True)
class _Configure(Generic[Config]):
    """正式切换配置的请求，携带发起时的版本号以便跳过过期请求。"""
    config: Config
    revision: int
    stations: tuple[int, ...]


@dataclass(frozen=True)
class _Probe(Generic[Config]):
    """临时读一次指定配置，测试结束后保留原有采集配置。"""
    config: Config


class PollingThread(QThread, Generic[Config, Client]):
    """配置和测试命令可唤醒等待中的线程。旧配置的在途结果由版本号隔离。"""

    polled = Signal(object)
    station_polled = Signal(int, int, object)
    probe_result = Signal(object)

    def __init__(self, config: Config, parent=None, *, stations=()):
        """创建命令队列和初始客户端。客户端到第一次读取时才打开串口。"""
        super().__init__(parent)
        self._config: Config = config
        self._client: Client = self._make_client(config)
        self._probe_client: Client | None = None
        self._commands: queue.Queue[_Configure[Config] | _Probe[Config] | None] = queue.Queue()
        self._stop_event = threading.Event()
        # revision 表示界面最新请求，_active_revision 表示工作线程已应用的配置。两者在换端口时可能短暂不同。
        self.revision = 0
        self._active_revision = 0
        self._stations = self._extra_stations(config, stations)
        self._next_station = 0

    @staticmethod
    def _extra_stations(config, stations):
        if isinstance(config, CmsConfig) and config.simulate:
            return ()
        return tuple(sorted({s for s in stations if valid_station(s) and s != config.slave_id}))

    def _poll_extra(self):
        # 每次默认站采集后轮转一个附加站，避免多个离线站连续超时阻塞主设备。
        if not self._stations or self._stop_event.is_set() or self._active_revision != self.revision:
            return
        # 例如默认站 1，附加站 3、5。三轮的读取顺序是 (1, 3)、(1, 5)、(1, 3)。
        station = self._stations[self._next_station]
        self._next_station = (self._next_station + 1) % len(self._stations)
        raw = self._client.read_station(station)
        if not self._stop_event.is_set() and self._active_revision == self.revision:
            self.station_polled.emit(self._active_revision, station, raw)

    def _make_client(self, config: Config) -> Client:
        """子类按设备类型创建独立客户端，轮询和连接测试各自维护计数。"""
        raise NotImplementedError

    def _poll(self) -> object:
        """在工作线程中读取一帧并生成结果快照。由 run 统一决定是否发给界面。"""
        raise NotImplementedError

    def configure(self, config: Config, *, stations=()) -> None:
        """提交新配置，立即使旧版本结果失效，即使新旧配置使用相同端口。"""
        self.revision += 1
        # 旧配置的串口可能还在等应答。后台线程会在读取返回后释放它。
        self._client.cancel_read()
        self._commands.put(_Configure(config, self.revision, self._extra_stations(config, stations)))

    def probe(self, config: Config) -> None:
        """将临时测试排到工作线程中，避免与正常轮询同时操作串口。"""
        self._commands.put(_Probe(config))

    def stop_polling(self, timeout_ms: int | None = None) -> bool:
        """请求退出并等待线程结束，指定超时后返回 False 表示线程尚未退出。"""
        # 从拥有线程对象的界面线程调用。队列标记唤醒停采中的线程，cancel_read 打断正在等响应的线程。
        self._stop_event.set()
        self._commands.put(None)
        self._client.cancel_read()
        probe = self._probe_client
        if probe is not None:
            probe.cancel_read()
        # 注意：超时返回时不能销毁仍在运行的 QThread 或其父窗口。
        return self.wait() if timeout_ms is None else self.wait(timeout_ms)

    def _run_probe(self, config: Config) -> None:
        """用临时客户端测试一次。无论成功或异常，都在当前线程释放临时串口。"""
        started = time.monotonic()
        simulate = isinstance(config, CmsConfig) and config.simulate
        # 同一串口必须先释放，再用测试参数打开。正式采集恢复时由原客户端重新连接。
        if not simulate and self._config.port == config.port:
            self._client.close()
        client = self._make_client(config)
        self._probe_client = client
        try:
            if self._stop_event.is_set():
                return
            ok = client.read_all() is not None
            error = client.last_error
        except Exception as exc:
            ok, error = False, str(exc)
        finally:
            client.close()
            self._probe_client = None
        if not self._stop_event.is_set():
            self.probe_result.emit(ProbeResult(
                ok, error, config.port, simulate, int((time.monotonic() - started) * 1000)
            ))

    def run(self) -> None:
        """从命令队列接收配置、测试和退出请求，到达轮询时间后读取设备。"""
        next_poll = 0.0
        try:
            while not self._stop_event.is_set():
                # 停采时无限期等待命令，不做空轮询。启用后按单调时钟计算剩余等待时间。
                timeout = max(0.0, next_poll - time.monotonic()) if self._config.collecting else None
                try:
                    # 熟悉 FreeRTOS 的话，可以把这里看成带超时的队列接收。
                    # 等到命令就处理配置或测试，等到轮询时间还没命令，才进入下面的采集分支。
                    command = self._commands.get(timeout=timeout)
                except queue.Empty:
                    if self._active_revision != self.revision or self._stop_event.is_set():
                        continue
                    result = self._poll()
                    # 读帧期间可能收到停止或重配请求。信号送达界面后还要再次核对版本。
                    if not self._stop_event.is_set() and self._active_revision == self.revision:
                        self.polled.emit(result)
                        self._poll_extra()
                    # 轮询间隔从本次读取结束算起，避免设备响应慢时连续补发过期请求。
                    next_poll = time.monotonic() + max(100, self._config.interval_ms) / 1000
                    continue

                if command is None or self._stop_event.is_set():
                    return
                if isinstance(command, _Probe):
                    self._run_probe(command.config)
                # 快速连续保存时只应用最新配置，跳过旧请求，避免短暂占用过时的端口。
                elif command.revision == self.revision:
                    self._client.close()
                    self._config = command.config
                    self._stations = command.stations
                    self._next_station = 0
                    self._active_revision = command.revision
                    self._client = self._make_client(command.config)
                    next_poll = 0.0
        finally:
            self._client.close()
