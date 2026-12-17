# -*- coding: utf-8 -*-
"""PCS 串口配置及 CMS 与 PCS 端口冲突检查。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass

from .cms_config import CmsConfig
from ..core.station import saved_station, valid_station
from ..storage.db import EmsDatabase
from protocols.pcs_modbus import BAUDRATE, SLAVE_ID


DEFAULT_PCS_PORT = "COM3"
DEFAULT_PCS_TIMEOUT_S = 0.5
DEFAULT_PCS_INTERVAL_MS = 500

SETTING_SLAVE = "pcs.slave_id"
SETTING_BAUDRATE = "pcs.baudrate"
SETTING_PORT = "pcs.port"
SETTING_TIMEOUT = "pcs.timeout_s"
SETTING_INTERVAL = "pcs.interval_ms"
SETTING_COLLECTING = "pcs.collecting"


def _read_int(db: EmsDatabase, key: str, default: int) -> int:
    """读取整数配置，格式错误时回退到默认值。"""
    try:
        return int(db.get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def _read_float(db: EmsDatabase, key: str, default: float) -> float:
    """从数据库读取以秒计的响应超时，数值范围由配置校验统一检查。"""
    try:
        return float(db.get_setting(key, str(default)))
    except (TypeError, ValueError):
        return default


def _read_bool(db: EmsDatabase, key: str, default: bool) -> bool:
    """缺少设置时使用默认开关，已保存的值仅在等于字符串 1 时启用。"""
    return db.get_setting(key, "1" if default else "0") == "1"


@dataclass(frozen=True)
class PcsConfig:
    """PCS 配置快照。串口格式由协议确定。"""

    port: str = DEFAULT_PCS_PORT
    baudrate: int = BAUDRATE
    timeout_s: float = DEFAULT_PCS_TIMEOUT_S
    interval_ms: int = DEFAULT_PCS_INTERVAL_MS
    slave_id: int = SLAVE_ID
    # 首次启动默认停采。只有启用后，PCS 页面才切换到串口只读监测。
    collecting: bool = False

    @classmethod
    def load(cls, db: EmsDatabase) -> PcsConfig:
        """恢复端口和轮询参数。无效配置不启动 PCS 采集。"""
        config = cls(
            port=db.get_setting(SETTING_PORT, DEFAULT_PCS_PORT).strip() or DEFAULT_PCS_PORT,
            slave_id=saved_station(db.get_setting(SETTING_SLAVE, "1")),
            baudrate=_read_int(db, SETTING_BAUDRATE, BAUDRATE),
            timeout_s=_read_float(db, SETTING_TIMEOUT, DEFAULT_PCS_TIMEOUT_S),
            interval_ms=_read_int(db, SETTING_INTERVAL, DEFAULT_PCS_INTERVAL_MS),
            collecting=_read_bool(db, SETTING_COLLECTING, False),
        )
        if config.validation_error():
            return cls(port=config.port, collecting=False)
        return config

    def save(self, db: EmsDatabase) -> None:
        """只持久化可编辑字段，保存动作本身不打开串口。"""
        db.set_settings({
            SETTING_PORT: self.port,
            SETTING_SLAVE: str(self.slave_id),
            SETTING_BAUDRATE: str(self.baudrate),
            SETTING_TIMEOUT: str(self.timeout_s),
            SETTING_INTERVAL: str(self.interval_ms),
            SETTING_COLLECTING: "1" if self.collecting else "0",
        })

    def validation_error(self) -> str:
        """检查串口名、时间范围和协议固定参数，空字符串表示通过。"""
        if not valid_station(self.slave_id):
            return "从站地址必须为 1–247 的整数。"
        if not self.port.strip():
            return "PCS 串口名称不能为空。"
        if not 0.1 <= self.timeout_s <= 10.0:
            return "PCS 串口超时必须在 0.1–10 秒之间。"
        if not 100 <= self.interval_ms <= 60000:
            return "PCS 轮询周期必须在 100–60000 毫秒之间。"
        if not 300 <= self.baudrate <= 4_000_000:
            return "PCS 波特率必须在 300 至 4000000 之间。"
        return ""


def port_conflict(cms: CmsConfig, pcs: PcsConfig) -> bool:
    """两个独立的 Modbus 主站不能同时独占同一物理串口。"""
    # 测试连接也会短时占用端口，调用方应将受测设备视作已开启采集。
    if cms.simulate or not cms.collecting or not pcs.collecting:
        return False

    def canonical(port: str) -> str:
        """统一 COM 名称的大小写，解析设备路径的符号链接以识别同一串口。"""
        port = port.strip()
        if re.fullmatch(r"COM[0-9]+", port, re.IGNORECASE):
            return port.upper()
        return os.path.normcase(os.path.realpath(port))

    return canonical(cms.port) == canonical(pcs.port)
