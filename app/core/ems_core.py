# -*- coding: utf-8 -*-
"""台区储能 EMS 控制核心 —— 频率响应 / 计划充放电

策略一（频率响应）：电网频率 f > 50Hz 充电（吸收有功），f < 50Hz 放电
（支撑有功），死区内待机；P-f 下垂控制。
策略二（计划充放电）：按 24 小时计划功率曲线运行，负值充电、正值放电。
两种策略均带 SOC 闭锁、功率限幅、爬坡率与告警。
"""
from __future__ import annotations

import logging
import math
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from .control.power_control import ramp_power
from .control.state_machine import operating_state
from .definitions import (
    MODE_AUTO, MODE_MANUAL, STRATEGY_FREQ, STRATEGY_PLAN,
    ST_STOP, ST_STANDBY, ST_CHARGE, ST_DISCHARGE,
    ST_FAULT, ALARM_OVER_FREQ, ALARM_UNDER_FREQ, ALARM_SOC_HIGH,
    ALARM_SOC_LOW, ALARM_COMM_FAULT, ALARM_PWR_LIMIT, ALARM_INVALID_INPUT,
    STATE_NAME, MODE_NAME, STRATEGY_NAME, ALARM_NAME,
    alarm_text,
)
from .protection.manager import input_alarms
from .protection.soc import soc_alarms
from .simulation.plant import battery_step, sweep_frequency
from .strategy.manager import requested_power
from .strategy.schedule import default_plan, plan_power

__all__ = [
    "MODE_AUTO", "MODE_MANUAL", "STRATEGY_FREQ", "STRATEGY_PLAN",
    "ST_STOP", "ST_STANDBY", "ST_CHARGE", "ST_DISCHARGE",
    "ST_FAULT", "ALARM_OVER_FREQ", "ALARM_UNDER_FREQ", "ALARM_SOC_HIGH",
    "ALARM_SOC_LOW", "ALARM_COMM_FAULT", "ALARM_PWR_LIMIT", "ALARM_INVALID_INPUT",
    "STATE_NAME", "MODE_NAME", "STRATEGY_NAME", "ALARM_NAME",
    "alarm_text",
    "EmsCore",
]


@dataclass
class EmsCore:
    """100 kW / 200 kWh 台区储能 EMS 控制器。"""

    # 控制参数
    nominal_hz: float = 50.0
    deadband_hz: float = 0.05
    droop_k: float = 250.0          # kW/Hz，死区外再偏离 0.4 Hz 时达到 100 kW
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
    # 这里表示仿真故障注入。串口掉线由界面按设备单独跟踪。
    comm_fault: bool = False
    # 24 小时计划功率(kW)，索引 0~23 对应 00:00~23:00；负值充电，正值放电
    plan_kw: list[float] = field(default_factory=default_plan)

    # 实时数据
    raw_freq_hz: float = 50.0
    freq_hz: float = 50.0
    # power_kw 是本周期实际仿真功率，target_kw 是裁剪后的目标。换向时两者可能异号。
    power_kw: float = 0.0
    target_kw: float = 0.0
    soc_pct: float = 50.0
    energy_kwh: float = math.nan  # 未指定初始电量时，从容量和初始 SOC 计算
    state: int = ST_STANDBY
    alarm: int = 0
    tick: int = 0
    runtime_sec: float = 0.0
    dev_count: int = 0
    _dev_direction: int = field(default=0, init=False, repr=False)

    # 事件日志（供界面订阅与 SQLite 持久化回调）
    events: list[str] = field(default_factory=list)
    event_seq: int = field(default=0, init=False)
    log_callback: Optional[Callable[[str, str, str], None]] = field(default=None, repr=False)
    _prev_alarm: int = field(default=0, repr=False)

    def __post_init__(self) -> None:
        """检查容量、效率和 SOC 边界，统一初始电量与荷电状态。"""
        if not math.isfinite(self.cap_kwh) or self.cap_kwh <= 0:
            raise ValueError("电池容量必须是大于 0 的有限数值")
        if not (0 < self.eff_chg <= 1 and 0 < self.eff_dis <= 1):
            raise ValueError("充放电效率必须大于 0 且不超过 1")
        if not 0 <= self.soc_min_pct < self.soc_max_pct <= 100:
            raise ValueError("SOC 上下限必须在 0 到 100 之间，且上限大于下限")
        # 显式传入电量时以 kWh 为准。省略电量时才从初始 SOC 反推。
        if math.isnan(self.energy_kwh):
            self.energy_kwh = self.cap_kwh * self.soc_pct / 100.0
        else:
            self.soc_pct = 100.0 * self.energy_kwh / self.cap_kwh
        if not 0 <= self.soc_pct <= 100:
            raise ValueError("初始 SOC 必须在 0 到 100 之间")

    def log(self, msg: str, level: str = "INFO", source: str = "EMS") -> None:
        """保留最近 300 条界面事件，并把未格式化的消息交给持久化回调。"""
        t = time.strftime("%H:%M:%S")
        prefix = f"[{level}] " if level in ("WARN", "ALARM", "ERROR") else ""
        line = f"[{t}] {prefix}{msg}"
        self.events.append(line)
        # 缓存满后长度固定，界面依靠递增序号识别新消息。
        self.event_seq += 1
        if len(self.events) > 300:
            self.events.pop(0)
        if self.log_callback is not None:
            try:
                self.log_callback(msg, level, source)
            except Exception:
                logging.getLogger(__name__).exception("EMS 日志回调失败")

    def set_soc(self, pct: float) -> None:
        """同时更新 SOC 和电量。复位允许处于运行上下限之外，但不能超出 0–100%。"""
        if not 0 <= pct <= 100:
            raise ValueError("SOC 必须在 0 到 100 之间")
        self.soc_pct = pct
        self.energy_kwh = self.cap_kwh * pct / 100.0
        self.log(f"SOC 已复位至 {pct:.0f}%")

    def read_hardware_frequency(self) -> float:
        """硬件频率采集接口占位。接入真实装置时替换为 DAQ/串口/以太网读数。"""
        # 注意：关闭模拟源后仍返回占位值，当前没有接入电网频率采集。
        return 50.0

    def plan_power(self, tm: time.struct_time | None = None) -> float:
        """返回当前时段的计划功率(kW)：负值充电，正值放电。"""
        return plan_power(self.plan_kw, tm)

    # 调试“设了 50 kW，怎么只出了几千瓦”时先分清三个数。
    # 策略想要多少看这里的 power，保护允许的目标看 target_kw，本周期实际输出看 power_kw。
    def _requested_power(self) -> float:
        power, self.dev_count, self._dev_direction = requested_power(
            enabled=self.run and not self.comm_fault, mode=self.mode, strategy=self.strategy,
            manual_kw=self.manual_set_kw, plan=self.plan_power,
            deviation=self.freq_hz - self.nominal_hz, deadband=self.deadband_hz,
            droop=self.droop_k, required=self.confirm_cycles,
            count=self.dev_count, direction=self._dev_direction,
        )
        return power

    def _apply_power(self, target: float, dt: float) -> None:
        if not math.isfinite(target):
            self.alarm |= ALARM_INVALID_INPUT
        fault = self.comm_fault or bool(self.alarm & ALARM_INVALID_INPUT)
        if not self.run or fault:
            # 停机或故障要当周期归零。若仍按正常斜率慢慢降，停机后电量还会继续变化。
            self.target_kw = self.power_kw = 0.0
            self.dev_count = self._dev_direction = 0
        else:
            self.target_kw, power, alarms = ramp_power(
                target, self.power_kw, self.ramp_kw_per_sec * dt, self.p_max_kw,
                self.soc_pct, self.soc_min_pct, self.soc_max_pct,
            )
            self.alarm |= alarms
            self.power_kw, self.soc_pct = battery_step(
                power, dt, self.soc_pct, self.cap_kwh, self.soc_min_pct,
                self.soc_max_pct, self.eff_chg, self.eff_dis,
            )
        self.state = operating_state(self.run, fault, self.power_kw)

    def step(self, dt: float = 0.1) -> None:
        """推进一个仿真周期。dt 以秒计，非法步长回退到 0.1 秒。"""
        if not math.isfinite(dt) or dt <= 0:
            dt = 0.1

        self.alarm = 0
        if self.source_sim:
            if self.auto_sweep:
                self.sim_hz = sweep_frequency(self.nominal_hz, self.runtime_sec)
            f = self.sim_hz
        else:
            f = self.read_hardware_frequency()
        # 过频和低频告警检查原始采样值，策略使用滤波值。非法采样不得进入滤波历史。
        if math.isfinite(f):
            self.raw_freq_hz = f
            if self.tick == 0:
                self.freq_hz = f
            else:
                self.freq_hz = self.filt_alpha * f + (1.0 - self.filt_alpha) * self.freq_hz
        self.alarm |= input_alarms(f, self.nominal_hz, self.comm_fault)

        # 单步调试可以在这行按 F11。先看手动、计划、调频谁给出请求，
        # 再看爬坡和电池剩余容量如何决定实际功率。
        self._apply_power(self._requested_power(), dt)
        self.energy_kwh = self.cap_kwh * self.soc_pct / 100.0
        self.alarm |= soc_alarms(self.soc_pct, self.soc_min_pct, self.soc_max_pct)
        self._log_alarm_changes()
        self.tick += 1
        self.runtime_sec += dt

    def _log_alarm_changes(self) -> None:
        # 异或只留下本周期发生变化的位，再根据当前值区分触发和恢复。
        # 例如上次 0011、本次 0110，异或得到 0101。BIT0 恢复，BIT2 触发，BIT1 持续存在。
        changed = self.alarm ^ self._prev_alarm
        for bit, name in ALARM_NAME:
            if not changed & bit:
                continue
            if self.alarm & bit:
                self.log(
                    f"触发告警：{name}（f={self.freq_hz:.3f}Hz, P={self.power_kw:.1f}kW, SOC={self.soc_pct:.1f}%）",
                    level="ALARM",
                )
            else:
                self.log(f"告警恢复：{name}")
        self._prev_alarm = self.alarm
