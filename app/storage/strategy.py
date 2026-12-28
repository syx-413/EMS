"""仿真策略快照，保持原有 SQLite 设置格式。"""
import json
import math

from ..core.ems_core import EmsCore
from .db import EmsDatabase, LEVEL_WARN

STRATEGY_SETTING = "strategy.parameters"
EXTRA_LIMITS = {"confirm_cycles": (1, 100), "ramp_kw_per_sec": (0.1, 1000.0)}


def restore_strategy(db: EmsDatabase, core: EmsCore, limits: dict) -> None:
    """整组校验后再恢复。开停机、手动模式及其功率不会随配置恢复。"""
    raw = db.get_setting(STRATEGY_SETTING)
    if not raw:
        return
    try:
        snapshot = json.loads(raw)
        params = {key: snapshot[key] for key in limits}
        for key, (low, high) in EXTRA_LIMITS.items():
            value = snapshot.get(key, getattr(core, key))
            if type(value) not in (int, float) or not low <= value <= high:
                raise ValueError
            if key == "confirm_cycles" and type(value) is not int:
                raise ValueError
            params[key] = value
        plan = snapshot["plan_kw"]
        if not isinstance(plan, list) or len(plan) != 24:
            raise ValueError
        # 布尔值也是 Python 整数的子类。这里要求真正的有限数值，防止损坏的 JSON 被部分应用。
        if not all(type(x) in (int, float) and math.isfinite(x) for x in (*params.values(), *plan)):
            raise ValueError
        for key, (low, high) in limits.items():
            if not low <= params[key] <= high:
                raise ValueError
        if params["soc_min_pct"] >= params["soc_max_pct"]:
            raise ValueError
    except (ValueError, KeyError, TypeError, OverflowError):
        core.log("保存的策略参数或计划无效，已使用默认值", level=LEVEL_WARN)
        return
    # 到这里才动正在运行的参数。即使第 24 个时段损坏，前 23 个时段也不会被部分替换。
    for key, value in params.items():
        setattr(core, key, value)
    core.plan_kw = plan


def save_strategy(db: EmsDatabase, controls: dict, plan: list[float]) -> None:
    snapshot = {**controls, "plan_kw": plan}
    db.set_setting(STRATEGY_SETTING, json.dumps(snapshot, allow_nan=False))
