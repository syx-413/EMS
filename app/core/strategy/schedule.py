"""本机时间对应的小时功率计划。"""
import time
from collections.abc import Sequence


def default_plan() -> list[float]:
    return [
        -50.0, -50.0, -50.0, -50.0, -50.0, -50.0, -50.0, -50.0,  # 00-07 谷时充电
          0.0,   0.0,  20.0,  30.0,  40.0,  40.0,  30.0,  20.0,  # 08-15
         20.0,  40.0,  60.0,  60.0,  50.0,  30.0,   0.0, -20.0,  # 16-23
    ]


def plan_power(plan: Sequence[float], tm: time.struct_time | None = None) -> float:
    # 哪怕程序刚启动 10 秒，若电脑显示 14:30，就直接查 plan[14]，不会从零点重新排。
    hour = (time.localtime() if tm is None else tm).tm_hour
    return float(plan[hour]) if 0 <= hour < len(plan) else 0.0
