# -*- coding: utf-8 -*-
"""CMS 通信配置模型与串口枚举工具。"""

from __future__ import annotations

from dataclasses import dataclass

from .db import EmsDatabase
from protocols.cms_modbus import BAUDRATE

DEFAULT_CMS_PORT = "COM3"
DEFAULT_CMS_TIMEOUT_S = 0.5
DEFAULT_CMS_INTERVAL_MS = 500

SETTING_PORT = "cms.port"
SETTING_BAUDRATE = "cms.baudrate"
SETTING_TIMEOUT = "cms.timeout_s"
SETTING_INTERVAL = "cms.interval_ms"
SETTING_SIMULATE = "cms.simulate"
SETTING_COLLECTING = "cms.collecting"


def _read_bool(db: EmsDatabase, key: str, default: bool) -> bool:
    return db.get_setting(key, "1" if default else "0") == "1"


def _read_int(db: EmsDatabase, key: str, default: int) -> int:
    try:
        return int(db.get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def _read_float(db: EmsDatabase, key: str, default: float) -> float:
    try:
        return float(db.get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class CmsConfig:
    """CMS 串口采集配置。"""

    port: str = DEFAULT_CMS_PORT
    baudrate: int = BAUDRATE
    timeout_s: float = DEFAULT_CMS_TIMEOUT_S
    interval_ms: int = DEFAULT_CMS_INTERVAL_MS
    simulate: bool = True
    collecting: bool = True

    @classmethod
    def load(cls, db: EmsDatabase) -> CmsConfig:
        return cls(
            port=db.get_setting(SETTING_PORT, DEFAULT_CMS_PORT).strip()
            or DEFAULT_CMS_PORT,
            baudrate=_read_int(db, SETTING_BAUDRATE, BAUDRATE),
            timeout_s=_read_float(db, SETTING_TIMEOUT, DEFAULT_CMS_TIMEOUT_S),
            interval_ms=_read_int(db, SETTING_INTERVAL, DEFAULT_CMS_INTERVAL_MS),
            simulate=_read_bool(db, SETTING_SIMULATE, True),
            collecting=_read_bool(db, SETTING_COLLECTING, True),
        )

    def save(self, db: EmsDatabase) -> None:
        db.set_setting(SETTING_PORT, self.port)
        db.set_setting(SETTING_BAUDRATE, str(self.baudrate))
        db.set_setting(SETTING_TIMEOUT, str(self.timeout_s))
        db.set_setting(SETTING_INTERVAL, str(self.interval_ms))
        db.set_setting(SETTING_SIMULATE, "1" if self.simulate else "0")
        db.set_setting(SETTING_COLLECTING, "1" if self.collecting else "0")

    def validation_error(self) -> str:
        if not self.port.strip():
            return "串口名称不能为空。"
        if self.baudrate <= 0:
            return "波特率必须大于 0。"
        if not 0.1 <= self.timeout_s <= 10.0:
            return "串口超时必须在 0.1 ~ 10 秒之间。"
        if not 100 <= self.interval_ms <= 60000:
            return "轮询周期必须在 100 ~ 60000 毫秒之间。"
        return ""


def available_serial_ports() -> list[tuple[str, str]]:
    """返回 (设备名, 描述)；未安装 pyserial 时返回空列表。"""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [(info.device, info.description or "") for info in list_ports.comports()]
