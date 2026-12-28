"""仿真扫频和电池电量积分。"""
import math


def sweep_frequency(nominal: float, seconds: float) -> float:
    return nominal + 0.35 * math.sin(2.0 * math.pi * seconds / 24.0)


def battery_step(power: float, dt: float, soc_pct: float, cap_kwh: float,
                 soc_min_pct: float, soc_max_pct: float, eff_chg: float,
                 eff_dis: float) -> tuple[float, float]:
    """返回本步可实现的功率与积分后的 SOC。"""
    # 用本周期实际可充/可放电量限制爬坡后的功率。若已在区间外，只允许向内恢复。
    # 1 kW 持续 dt 秒对应 dt/3600 kWh。除以容量再乘 100 得到 SOC 变化的百分点。
    pct_per_kw = 100.0 * dt / (3600.0 * cap_kwh)
    if power < 0:
        # 最后一点充电空间也要算。若这一步只能再充 0.01 个百分点，
        # 就反推这一步能接收的功率，避免画面仍显示大功率充电而 SOC 已经不动。
        room = max(0.0, soc_max_pct - soc_pct)
        # 充电时只有乘以充电效率后的能量进入电池。
        per_kw = pct_per_kw * eff_chg
        power = max(power, -room / per_kw)
        soc_pct += min(room, -power * per_kw)
    elif power > 0:
        room = max(0.0, soc_pct - soc_min_pct)
        # 放电时电池要额外承担损耗，电量扣减按输出能量除以放电效率计算。
        per_kw = pct_per_kw / eff_dis
        power = min(power, room / per_kw)
        soc_pct -= min(room, power * per_kw)

    return power, soc_pct
