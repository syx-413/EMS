"""现有五态仿真模型。停机优先于故障显示。"""
from ..definitions import ST_CHARGE, ST_DISCHARGE, ST_FAULT, ST_STANDBY, ST_STOP


def operating_state(run: bool, fault: bool, power: float) -> int:
    if not run:
        return ST_STOP
    if fault:
        return ST_FAULT
    # 比如 0.2 kW 会显示“待机”。排查微小的 SOC 变化时仍要看 power_kw。
    if abs(power) < 0.5:
        return ST_STANDBY
    return ST_CHARGE if power < 0 else ST_DISCHARGE
