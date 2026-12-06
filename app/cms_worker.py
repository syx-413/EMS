# -*- coding: utf-8 -*-
"""CMS Modbus RTU 后台采集线程。

串口读取存在超时阻塞，不能放在 Qt 主线程的 100 ms 刷新定时器里。本模块把
采集和串口读写全部放到工作线程，界面只接收快照并通过命令队列更新配置。
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass
from typing import Optional

from PySide6.QtCore import QThread, Signal

from .cms_config import CmsConfig
from protocols.cms_modbus import CmsData, CmsModbusClient


@dataclass(frozen=True)
class _ConfigCommand:
    config: CmsConfig


@dataclass(frozen=True)
class _HintsCommand:
    soc_pct: float
    power_kw: float


@dataclass(frozen=True)
class _ProbeCommand:
    config: CmsConfig


@dataclass(frozen=True)
class CmsPollResult:
    """一次后台采集的不可变结果，供 Qt 主线程安全消费。"""

    data: Optional[CmsData]
    error: str
    ok_count: int
    fail_count: int
    port: str
    simulate: bool


@dataclass(frozen=True)
class CmsProbeResult:
    """一次性连接测试结果。"""

    ok: bool
    error: str
    port: str
    simulate: bool
    elapsed_ms: int


class CmsPollingThread(QThread):
    """周期性读取 CMS；配置变更通过线程安全队列投递。"""

    polled = Signal(object)
    probe_result = Signal(object)

    def __init__(self, config: CmsConfig | None = None, parent=None):
        super().__init__(parent)
        self._config = config or CmsConfig()
        self._client = CmsModbusClient(
            port=self._config.port,
            simulate=self._config.simulate,
            timeout=self._config.timeout_s,
            baudrate=self._config.baudrate,
        )
        self._interval_ms = max(100, self._config.interval_ms)
        self._commands: queue.Queue[
            _ConfigCommand | _HintsCommand | _ProbeCommand | None
        ] = queue.Queue()
        self._stop_event = threading.Event()
        self._collecting = self._config.collecting
        self._soc_hint = 50.0
        self._power_hint = 0.0

    def configure(self, config: CmsConfig) -> None:
        """从界面线程提交完整 CMS 配置。"""
        self._commands.put(_ConfigCommand(config))

    def set_hints(self, soc_pct: float, power_kw: float) -> None:
        """提交模拟数据所需的 EMS 当前 SOC 与功率。"""
        self._commands.put(_HintsCommand(float(soc_pct), float(power_kw)))

    def probe(self, config: CmsConfig) -> None:
        """在后台线程测试配置，不改变当前运行中的采集客户端。"""
        self._commands.put(_ProbeCommand(config))

    def stop_polling(self, timeout_ms: int = 2000) -> None:
        """请求线程退出并等待当前串口读取结束。"""
        self._stop_event.set()
        self._commands.put(None)
        self.wait(timeout_ms)

    def _apply_config(self, config: CmsConfig) -> None:
        reconnect = (
            config.port != self._config.port
            or config.baudrate != self._config.baudrate
            or config.timeout_s != self._config.timeout_s
            or config.simulate != self._config.simulate
        )
        if reconnect:
            self._client.close()
        self._client.port = config.port
        self._client.baudrate = config.baudrate
        self._client.timeout = config.timeout_s
        self._client.simulate = config.simulate
        self._interval_ms = max(100, config.interval_ms)
        self._collecting = config.collecting
        if not config.collecting:
            self._client.close()
        self._config = config

    def _apply_commands(self) -> None:
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return

            if command is None:
                continue
            if isinstance(command, _HintsCommand):
                self._soc_hint = command.soc_pct
                self._power_hint = command.power_kw
                continue
            if isinstance(command, _ProbeCommand):
                self._run_probe(command.config)
                continue
            self._apply_config(command.config)

    def _run_probe(self, config: CmsConfig) -> None:
        started = time.monotonic()
        self._client.close()
        probe_client = CmsModbusClient(
            port=config.port,
            simulate=config.simulate,
            timeout=config.timeout_s,
            baudrate=config.baudrate,
        )
        data = None
        error = ""
        try:
            data = probe_client.read_all(self._soc_hint, self._power_hint)
            error = probe_client.last_error
        except Exception as exc:
            error = f"测试异常: {exc}"
        finally:
            probe_client.close()
        self.probe_result.emit(
            CmsProbeResult(
                ok=data is not None,
                error=error,
                port=config.port,
                simulate=config.simulate,
                elapsed_ms=int((time.monotonic() - started) * 1000),
            )
        )

    def run(self) -> None:
        while not self._stop_event.is_set():
            self._apply_commands()
            if self._collecting:
                data = self._client.read_all(
                    soc_hint=self._soc_hint,
                    power_hint=self._power_hint,
                )
                self.polled.emit(
                    CmsPollResult(
                        data=data,
                        error=self._client.last_error,
                        ok_count=self._client.ok_count,
                        fail_count=self._client.fail_count,
                        port=self._client.port,
                        simulate=self._client.simulate,
                    )
                )
            self._stop_event.wait(self._interval_ms / 1000.0)
        self._client.close()
