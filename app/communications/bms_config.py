"""BMS 串口预设。协议接入之前只保存参数，不启动采集。"""
from __future__ import annotations

from dataclasses import dataclass

from ..core.station import saved_station, valid_station
from ..storage.db import EmsDatabase


@dataclass(frozen=True)
class BmsConfig:
    # 端口和速率由现场填写，不能从其他设备的协议推断。
    port: str = "COM3"
    baudrate: int = 0
    timeout_s: float = 0.5
    interval_ms: int = 500
    slave_id: int = 1

    def validation_error(self) -> str:
        if not valid_station(self.slave_id):
            return "从站地址必须为 1–247 的整数。"
        if not self.port.strip():
            return "请填写 BMS 串口名称。"
        if not 300 <= self.baudrate <= 4_000_000:
            return "BMS 波特率必须在 300 至 4000000 之间。"
        if not 0.1 <= self.timeout_s <= 10 or not 100 <= self.interval_ms <= 60000:
            return "BMS 超时或轮询周期超出范围。"
        return ""

    @classmethod
    def load(cls, db: EmsDatabase) -> BmsConfig:
        try:
            config = cls(
                port=db.get_setting("bms.port").strip(),
                slave_id=saved_station(db.get_setting("bms.slave_id", "1")),
                baudrate=int(db.get_setting("bms.baudrate", "0")),
                timeout_s=float(db.get_setting("bms.timeout_s", "0.5")),
                interval_ms=int(db.get_setting("bms.interval_ms", "500")),
            )
        except ValueError:
            return cls()
        return cls() if config.validation_error() else config

    def save(self, db: EmsDatabase) -> None:
        db.set_settings({
            "bms.port": self.port,
            "bms.slave_id": str(self.slave_id),
            "bms.baudrate": str(self.baudrate),
            "bms.timeout_s": str(self.timeout_s),
            "bms.interval_ms": str(self.interval_ms),
        })
