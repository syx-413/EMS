# -*- coding: utf-8 -*-
"""台区储能 EMS 控制核心 —— 频率响应 / 计划充放电

策略一（频率响应）：电网频率 f > 50Hz 充电（吸收有功），f < 50Hz 放电
（支撑有功），死区内待机；P-f 下垂控制。
策略二（计划充放电）：按 24 小时计划功率曲线运行，负值充电、正值放电。
两种策略均带 SOC 闭锁、功率限幅、爬坡率与告警。
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

MODE_AUTO = 0
MODE_MANUAL = 1

STRATEGY_FREQ = 0
STRATEGY_PLAN = 1

ST_STOP = 0
ST_STANDBY = 1
ST_CHARGE = 2
ST_DISCHARGE = 3
ST_FAULT = 4

ALARM_OVER_FREQ = 0x0001
ALARM_UNDER_FREQ = 0x0002
ALARM_SOC_HIGH = 0x0004
ALARM_SOC_LOW = 0x0008
ALARM_COMM_FAULT = 0x0010
ALARM_PWR_LIMIT = 0x0020

STATE_NAME = {
    ST_STOP: "停机",
    ST_STANDBY: "待机",
    ST_CHARGE: "充电",
    ST_DISCHARGE: "放电",
    ST_FAULT: "故障",
}
MODE_NAME = {MODE_AUTO: "自动", MODE_MANUAL: "手动"}
STRATEGY_NAME = {STRATEGY_FREQ: "频率响应", STRATEGY_PLAN: "计划充放电"}

ALARM_NAME = [
    (ALARM_OVER_FREQ, "过频"),
    (ALARM_UNDER_FREQ, "低频"),
    (ALARM_SOC_HIGH, "SOC高"),
    (ALARM_SOC_LOW, "SOC低"),
    (ALARM_COMM_FAULT, "通信故障"),
    (ALARM_PWR_LIMIT, "功率限幅"),
]


def alarm_text(mask: int) -> str:
    if mask == 0:
        return "告警：无"
    return "告警：" + " ".join(name for bit, name in ALARM_NAME if mask & bit)


@dataclass
class EmsCore:
    """100 kW / 200 kWh 台区储能 EMS 控制器。"""

    # 控制参数
    nominal_hz: float = 50.0
    deadband_hz: float = 0.05
    droop_k: float = 250.0          # kW/Hz，0.4Hz 偏差达到 100kW
    p_max_kw: float = 100.0
    ramp_kw_per_sec: float = 50.0
    soc_max_pct: float = 95.0
    soc_min_pct: float = 10.0
    cap_kwh: float = 200.0
    eff_chg: float = 0.95
    eff_dis: float = 0.95
    filt_alpha: float = 0.30
    confirm_cycles: int = 3

    # 运行设定
    run: bool = True
    mode: int = MODE_AUTO
    strategy: int = STRATEGY_FREQ      # STRATEGY_FREQ 频率响应 / STRATEGY_PLAN 计划充放电
    manual_set_kw: float = 0.0
    source_sim: bool = True
    sim_hz: float = 50.0
    auto_sweep: bool = True
    comm_fault: bool = False
    # 24 小时计划功率(kW)，索引 0~23 对应 00:00~23:00；负值充电，正值放电
    plan_kw: list[float] = field(default_factory=lambda: [
        -50.0, -50.0, -50.0, -50.0, -50.0, -50.0, -50.0, -50.0,  # 00-07 谷时充电
          0.0,   0.0,  20.0,  30.0,  40.0,  40.0,  30.0,  20.0,  # 08-15
         20.0,  40.0,  60.0,  60.0,  50.0,  30.0,   0.0, -20.0,  # 16-23
    ])

    # 实时数据
    raw_freq_hz: float = 50.0
    freq_hz: float = 50.0
    power_kw: float = 0.0
    target_kw: float = 0.0
    soc_pct: float = 50.0
    energy_kwh: float = 100.0
    state: int = ST_STANDBY
    alarm: int = 0
    tick: int = 0
    runtime_sec: float = 0.0
    dev_count: int = 0

    # 事件日志（供界面订阅与 SQLite 持久化回调）
    events: list[str] = field(default_factory=list)
    log_callback: Optional[Callable[[str, str, str], None]] = field(default=None, repr=False)
    _prev_alarm: int = field(default=0, repr=False)

    def log(self, msg: str, level: str = "INFO", source: str = "EMS") -> None:
        t = time.strftime("%H:%M:%S")
        prefix = f"[{level}] " if level in ("WARN", "ALARM", "ERROR") else ""
        line = f"[{t}] {prefix}{msg}"
        self.events.append(line)
        if len(self.events) > 300:
            self.events.pop(0)
        if self.log_callback is not None:
            try:
                self.log_callback(msg, level, source)
            except Exception:
                pass

    def set_soc(self, pct: float) -> None:
        self.soc_pct = pct
        self.energy_kwh = self.cap_kwh * pct / 100.0
        self.log(f"SOC 已复位至 {pct:.0f}%")

    def read_hardware_frequency(self) -> float:
        """硬件频率采集接口占位。接入真实装置时替换为 DAQ/串口/以太网读数。"""
        return 50.0

    def plan_power(self, tm: time.struct_time | None = None) -> float:
        """返回当前时段的计划功率(kW)：负值充电，正值放电。"""
        if tm is None:
            tm = time.localtime()
        hour = tm.tm_hour
        if 0 <= hour < len(self.plan_kw):
            return float(self.plan_kw[hour])
        return 0.0

    def step(self, dt: float = 0.1) -> None:
        if dt <= 0:
            dt = 0.1

        # 1) 频率采集
        if self.source_sim:
            if self.auto_sweep:
                self.sim_hz = self.nominal_hz + 0.35 * math.sin(
                    2.0 * math.pi * self.runtime_sec / 24.0
                )
            f = self.sim_hz
        else:
            f = self.read_hardware_frequency()
        self.raw_freq_hz = f

        # 2) 一阶低通滤波
        if self.tick == 0:
            self.freq_hz = f
        else:
            self.freq_hz = self.filt_alpha * f + (1.0 - self.filt_alpha) * self.freq_hz

        # 3) 告警判定
        self.alarm = 0
        if self.raw_freq_hz > self.nominal_hz + 0.5:
            self.alarm |= ALARM_OVER_FREQ
        if self.raw_freq_hz < self.nominal_hz - 0.5:
            self.alarm |= ALARM_UNDER_FREQ
        if self.comm_fault:
            self.alarm |= ALARM_COMM_FAULT
        if self.soc_pct >= self.soc_max_pct - 0.01:
            self.alarm |= ALARM_SOC_HIGH
        if self.soc_pct <= self.soc_min_pct + 0.01:
            self.alarm |= ALARM_SOC_LOW

        dev = self.freq_hz - self.nominal_hz
        target = 0.0

        # 4) 目标功率计算
        if not self.run:
            self.state = ST_STOP
        elif self.comm_fault:
            self.state = ST_FAULT
        else:
            if self.mode == MODE_MANUAL:
                # 手动模式优先，直接跟随人工设定值
                target = self.manual_set_kw
            elif self.strategy == STRATEGY_PLAN:
                # 计划充放电：按当前小时查计划表
                target = self.plan_power()
            else:
                # 频率响应：偏差确认后按 P-f 下垂计算
                if abs(dev) > self.deadband_hz:
                    self.dev_count += 1
                else:
                    self.dev_count = 0
                if self.dev_count < self.confirm_cycles:
                    target = 0.0
                elif dev > 0:
                    # 频率高于 50Hz：充电（功率为负）
                    target = -(dev - self.deadband_hz) * self.droop_k
                else:
                    # 频率低于 50Hz：放电（功率为正）
                    target = (-dev - self.deadband_hz) * self.droop_k

            # SOC 闭锁
            if target < 0.0 and self.soc_pct >= self.soc_max_pct:
                target = 0.0
                self.alarm |= ALARM_SOC_HIGH
            if target > 0.0 and self.soc_pct <= self.soc_min_pct:
                target = 0.0
                self.alarm |= ALARM_SOC_LOW

            # 功率限幅
            if abs(target) > self.p_max_kw:
                target = math.copysign(self.p_max_kw, target)
                self.alarm |= ALARM_PWR_LIMIT

            # 状态判定
            if abs(target) < 0.5:
                self.state = ST_STANDBY
            elif target < 0.0:
                self.state = ST_CHARGE
            else:
                self.state = ST_DISCHARGE

        # 5) 爬坡率限制
        self.target_kw = target
        delta = target - self.power_kw
        max_delta = self.ramp_kw_per_sec * dt
        delta = max(-max_delta, min(max_delta, delta))
        self.power_kw += delta
        if abs(self.power_kw) < 0.01:
            self.power_kw = 0.0

        # 6) 能量 / SOC 更新
        if self.power_kw < 0.0:
            self.energy_kwh += (-self.power_kw) * self.eff_chg * dt / 3600.0
        elif self.power_kw > 0.0:
            self.energy_kwh -= (self.power_kw / self.eff_dis) * dt / 3600.0
        self.energy_kwh = max(0.0, min(self.cap_kwh, self.energy_kwh))
        self.soc_pct = 100.0 * self.energy_kwh / self.cap_kwh

        # 7) 告警边沿变化记录（避免 100ms 周期重复写库）
        if self.alarm != self._prev_alarm:
            added = self.alarm & ~self._prev_alarm
            cleared = self._prev_alarm & ~self.alarm
            if added:
                names = "、".join(name for bit, name in ALARM_NAME if added & bit)
                self.log(
                    f"触发告警：{names}（f={self.freq_hz:.3f}Hz, P={self.power_kw:.1f}kW, SOC={self.soc_pct:.1f}%）",
                    level="ALARM",
                    source="EMS",
                )
            if cleared:
                names = "、".join(name for bit, name in ALARM_NAME if cleared & bit)
                self.log(f"告警恢复：{names}", level="INFO", source="EMS")
            self._prev_alarm = self.alarm

        # 8) 计时
        self.tick += 1
        self.runtime_sec += dt
