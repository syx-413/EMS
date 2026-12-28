"""每周期按原始采样值和模拟通信状态重新计算输入告警。"""
import math

from ..definitions import ALARM_COMM_FAULT, ALARM_INVALID_INPUT, ALARM_OVER_FREQ, ALARM_UNDER_FREQ


def input_alarms(raw: float, nominal: float, comm_fault: bool) -> int:
    alarms = ALARM_COMM_FAULT if comm_fault else 0
    if not math.isfinite(raw):
        return alarms | ALARM_INVALID_INPUT
    # 这里检查单次原始采样。调频策略还有滤波、死区和连续确认，所以告警和出力可能不同步。
    if raw > nominal + 0.5:
        alarms |= ALARM_OVER_FREQ
    if raw < nominal - 0.5:
        alarms |= ALARM_UNDER_FREQ
    return alarms
