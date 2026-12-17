"""先限制策略目标，再限制爬坡后的功率，处理运行中下调上限的情况。"""
from ..protection.power_limit import limit_power
from ..protection.soc import allowed_target


def ramp_power(request: float, actual: float, max_delta: float, maximum: float,
               soc: float, low: float, high: float) -> tuple[float, float, int]:
    target, alarms = limit_power(allowed_target(request, soc, low, high), maximum)
    delta = max(-max_delta, min(max_delta, target - actual))
    power, extra = limit_power(actual + delta, maximum)
    return target, 0.0 if abs(power) < 0.01 else power, alarms | extra
