"""按设备和端口检测告警变化，不依赖 Qt 窗口。"""
from dataclasses import dataclass

from ..storage.db import LEVEL_ALARM, LEVEL_INFO, LEVEL_WARN
from protocols.cms_modbus import ALARM_BITS, WARN_BITS, CmsData
from protocols.pcs_modbus import PcsData, REGISTERS_BY_ADDRESS


@dataclass(frozen=True)
class AlarmChange:
    message: str
    level: str
    cleared: str | None = None


class DeviceAlarms:
    def __init__(self):
        self.active: dict[tuple[str, str], dict[str, str]] = {}
        self._offline: set[tuple[str, str]] = set()

    def update(self, source: str, port: str, data: CmsData | PcsData | None,
               error: str = "") -> list[AlarmChange]:
        endpoint = (source, port)
        comm = f"{source} 通信中断 [{port}]"
        # 断线不能证明原有故障已恢复。
        if data is None:
            if endpoint in self._offline:
                return []
            self._offline.add(endpoint)
            return [AlarmChange(f"{comm}（{error or '无响应'}）", LEVEL_ALARM)]

        changes = []
        if endpoint in self._offline:
            self._offline.remove(endpoint)
            changes.append(AlarmChange(f"{source} 通信已恢复 [{port}]", LEVEL_INFO, comm))
        # 断线前 BIT5、BIT6 同时报警，重连后只剩 BIT6。
        # 此时要报告通信恢复和 BIT5 恢复，BIT6 仍在报警，也不用再报一遍。
        previous = self.active.get(endpoint, {})
        current = self._decode(port, data)
        for message, level in current.items():
            if message not in previous:
                changes.append(AlarmChange(message, level))
        for message in previous:
            if message not in current:
                changes.append(AlarmChange(f"告警恢复：{message}", LEVEL_INFO, message))
        self.active[endpoint] = current
        return changes

    @staticmethod
    def _decode(port: str, data: CmsData | PcsData) -> dict[str, str]:
        current = {}
        if isinstance(data, CmsData):
            if data.value(0) in (3, 4):
                level = LEVEL_ALARM if data.value(0) == 4 else LEVEL_WARN
                current[f"CMS 运行状态为{data.run_state} [{port}]"] = level
            for bits, names, kind, level in (
                (data.warn_bits, WARN_BITS, "预警", LEVEL_WARN),
                (data.alarm_bits, ALARM_BITS, "报警", LEVEL_ALARM),
            ):
                for bit, name in enumerate(names):
                    if bits & (1 << bit):
                        current[f"CMS {kind} BIT{bit}：{name} [{port}]"] = level
            if data.fault_code:
                current[f"CMS 故障码 {data.fault_code}：{data.fault_text} [{port}]"] = LEVEL_ALARM
        else:
            # 同一名称可能出现在多个单元甚至同一字的不同位上，地址和位号都要参与匹配。
            for (address, bit), name in data.active_faults().items():
                device = REGISTERS_BY_ADDRESS[address].device
                current[f"PCS {device} R{address} BIT{bit}：{name} [{port}]"] = LEVEL_ALARM

        return current
