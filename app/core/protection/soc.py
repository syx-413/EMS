"""SOC 边界限制单向功率，仍允许向区间内恢复。"""
from ..definitions import ALARM_SOC_HIGH, ALARM_SOC_LOW


def soc_alarms(soc: float, low: float, high: float) -> int:
    return (ALARM_SOC_HIGH if soc >= high else 0) | (ALARM_SOC_LOW if soc <= low else 0)


def allowed_target(target: float, soc: float, low: float, high: float) -> float:
    # 例如 SOC 已到上限，继续充电的负功率请求要拦下，放电请求仍可让电量回落。
    if (target < 0 and soc >= high) or (target > 0 and soc <= low):
        return 0.0
    return target
