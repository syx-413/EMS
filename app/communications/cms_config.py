# -*- coding: utf-8 -*-
"""CMS 通信配置模型与串口枚举工具。"""

from __future__ import annotations

from dataclasses import dataclass

from ..core.station import saved_station, valid_station
from ..storage.db import EmsDatabase
from protocols.cms_modbus import BAUDRATE

DEFAULT_CMS_PORT = "COM3"
DEFAULT_CMS_TIMEOUT_S = 0.5
DEFAULT_CMS_INTERVAL_MS = 500

# 键名对应已有 SQLite 设置。修改名称时要兼容已部署数据库里的旧键。
SETTING_PORT = "cms.port"
SETTING_SLAVE = "cms.slave_id"
SETTING_BAUDRATE = "cms.baudrate"
SETTING_TIMEOUT = "cms.timeout_s"
SETTING_INTERVAL = "cms.interval_ms"
SETTING_SIMULATE = "cms.simulate"
SETTING_COLLECTING = "cms.collecting"


def _read_bool(db: EmsDatabase, key: str, default: bool) -> bool:
    """只把数据库里的 0 和 1 识别为开关，缺失或无法识别时使用给定默认值。"""
    return {"0": False, "1": True}.get(db.get_setting(key), default)


def _read_int(db: EmsDatabase, key: str, default: int) -> int:
    """读取整数参数，兼容旧库缺少设置或保存了非数字文本的情况。"""
    try:
        return int(db.get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def _read_float(db: EmsDatabase, key: str, default: float) -> float:
    """将超时参数转成秒。数值范围及非有限值由 validation_error 检查。"""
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
    # 模拟源与采集开关相互独立。仅真实源且开启采集时才轮询串口。
    simulate: bool = False
    collecting: bool = False
    slave_id: int = 1

    @classmethod
    def load(cls, db: EmsDatabase) -> CmsConfig:
        """恢复上次的采集源。参数越界时保留端口和来源，暂停采集并使用默认参数。"""
        config = cls(
            port=db.get_setting(SETTING_PORT, DEFAULT_CMS_PORT).strip()
            or DEFAULT_CMS_PORT,
            slave_id=saved_station(db.get_setting(SETTING_SLAVE, "1")),
            baudrate=_read_int(db, SETTING_BAUDRATE, BAUDRATE),
            timeout_s=_read_float(db, SETTING_TIMEOUT, DEFAULT_CMS_TIMEOUT_S),
            interval_ms=_read_int(db, SETTING_INTERVAL, DEFAULT_CMS_INTERVAL_MS),
            # 旧模拟配置不得自动转为实机轮询。
            collecting=(not _read_bool(db, SETTING_SIMULATE, True)
                        and _read_bool(db, SETTING_COLLECTING, False)),
        )
        if config.validation_error():
            return cls(port=config.port, simulate=config.simulate, collecting=False)
        return config

    def save(self, db: EmsDatabase) -> None:
        """在同一个事务中保存通信参数和启停状态，避免重启时混用两次配置。"""
        db.set_settings({
            SETTING_PORT: self.port,
            SETTING_SLAVE: str(self.slave_id),
            SETTING_BAUDRATE: str(self.baudrate),
            SETTING_TIMEOUT: str(self.timeout_s),
            SETTING_INTERVAL: str(self.interval_ms),
            SETTING_SIMULATE: "1" if self.simulate else "0",
            SETTING_COLLECTING: "1" if self.collecting else "0",
        })

    def validation_error(self) -> str:
        """返回首个参数错误，空字符串表示参数有效。端口占用需另行检查。"""
        if not valid_station(self.slave_id):
            return "从站地址必须为 1–247 的整数。"
        if not self.port.strip():
            return "串口名称不能为空。"
        if not 300 <= self.baudrate <= 4_000_000:
            return "波特率必须在 300 ~ 4000000 之间。"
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
    # 枚举结果仅供选择。Linux 虚拟串口可能未列出，界面同时允许手动输入设备路径。
    return [(info.device, info.description or "") for info in list_ports.comports()]
