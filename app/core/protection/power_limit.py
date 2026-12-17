"""目标与爬坡后功率共用同一上限。"""
import math

from ..definitions import ALARM_PWR_LIMIT


def limit_power(power: float, maximum: float) -> tuple[float, int]:
    if abs(power) > maximum:
        return math.copysign(maximum, power), ALARM_PWR_LIMIT
    return power, 0
