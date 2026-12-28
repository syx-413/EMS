"""手动优先，计划和频率策略互斥。"""
from collections.abc import Callable

from ..definitions import MODE_MANUAL, STRATEGY_PLAN
from .frequency import frequency_request


def requested_power(*, enabled: bool, mode: int, strategy: int, manual_kw: float,
                    plan: Callable[[], float], deviation: float, deadband: float,
                    droop: float, required: int, count: int, direction: int) -> tuple[float, int, int]:
    """仅计划模式读取时钟。退出频率策略时清除连续确认历史。"""
    if not enabled:
        return 0.0, 0, 0
    # 计划里写着 14 点放电，手动设定却要求充电，听谁的？先命中的分支决定本次请求。
    # 返回值后两个零同时清掉调频计数，切回自动时从新采样开始确认。
    if mode == MODE_MANUAL:
        return manual_kw, 0, 0
    if strategy == STRATEGY_PLAN:
        return plan(), 0, 0
    return frequency_request(deviation, deadband, droop, required, count, direction)
