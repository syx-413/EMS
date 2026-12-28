"""目标与爬坡后功率共用同一上限。"""
import math

from ..definitions import ALARM_PWR_LIMIT


def limit_power(power: float, maximum: float) -> tuple[float, int]:
    if abs(power) > maximum:
        # 限制的是幅值。充电请求 -80 kW 限到 50 kW 后应为 -50 kW，方向不能反转。
        return math.copysign(maximum, power), ALARM_PWR_LIMIT
    return power, 0
