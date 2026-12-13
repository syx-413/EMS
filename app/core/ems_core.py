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

MODE_AUTO = 0
MODE_MANUAL = 1

STRATEGY_FREQ = 0
STRATEGY_PLAN = 1

ST_STOP = 0
ST_STANDBY = 1
ST_CHARGE = 2
ST_DISCHARGE = 3
ST_FAULT = 4

# 每个独立告警占用一个二进制位。新增告警时同步维护 ALARM_NAME 和相应显示逻辑。
ALARM_OVER_FREQ = 0x0001
ALARM_UNDER_FREQ = 0x0002
ALARM_SOC_HIGH = 0x0004
ALARM_SOC_LOW = 0x0008
ALARM_COMM_FAULT = 0x0010
ALARM_PWR_LIMIT = 0x0020
ALARM_INVALID_INPUT = 0x0040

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
    (ALARM_INVALID_INPUT, "输入数据无效"),
]


def alarm_text(mask: int) -> str:
    """按 ALARM_NAME 中的顺序展开告警掩码，多个告警可同时存在。"""
    if mask == 0:
        return "告警：无"
    return "告警：" + " ".join(name for bit, name in ALARM_NAME if mask & bit)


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
    plan_kw: list[float] = field(default_factory=lambda: [
        -50.0, -50.0, -50.0, -50.0, -50.0, -50.0, -50.0, -50.0,  # 00-07 谷时充电
          0.0,   0.0,  20.0,  30.0,  40.0,  40.0,  30.0,  20.0,  # 08-15
         20.0,  40.0,  60.0,  60.0,  50.0,  30.0,   0.0, -20.0,  # 16-23
    ])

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
        if tm is None:
            # 日计划使用本机时钟。仿真累计秒数只影响扫频和积分，不决定当前时段。
            tm = time.localtime()
        hour = tm.tm_hour
        if 0 <= hour < len(self.plan_kw):
            return float(self.plan_kw[hour])
        return 0.0

    def _requested_power(self) -> float:
        """根据运行状态和策略计算期望功率，正值放电、负值充电，单位为 kW。"""
        if not self.run or self.comm_fault or self.mode == MODE_MANUAL or self.strategy == STRATEGY_PLAN:
            self.dev_count = self._dev_direction = 0
            if not self.run or self.comm_fault:
                return 0.0
            return self.manual_set_kw if self.mode == MODE_MANUAL else self.plan_power()

        # 只有连续、同方向且在死区外的频偏才能累计确认次数。
        dev = self.freq_hz - self.nominal_hz
        if abs(dev) <= self.deadband_hz:
            self.dev_count = self._dev_direction = 0
            return 0.0
        direction = 1 if dev > 0 else -1
        if direction != self._dev_direction:
            self.dev_count = 0
            self._dev_direction = direction
        self.dev_count += 1
        if self.dev_count < self.confirm_cycles:
            return 0.0
        # 下垂只作用于超出死区的偏差。高频时取负功率吸收能量，低频时取正功率。
        return -direction * (abs(dev) - self.deadband_hz) * self.droop_k

    def _apply_power(self, target: float, dt: float) -> None:
        """正常调功按斜率变化，停机、故障及功率和 SOC 限制优先。"""
        if not math.isfinite(target):
            self.alarm |= ALARM_INVALID_INPUT
        # 停机、通信故障和非法输入优先于爬坡，避免残余功率继续改变电量。
        if not self.run or self.comm_fault or self.alarm & ALARM_INVALID_INPUT:
            self.target_kw = self.power_kw = 0.0
            self.state = ST_STOP if not self.run else ST_FAULT
            self.dev_count = self._dev_direction = 0
            return

        if (target < 0 and self.soc_pct >= self.soc_max_pct) or (
            target > 0 and self.soc_pct <= self.soc_min_pct
        ):
            target = 0.0
        if abs(target) > self.p_max_kw:
            self.alarm |= ALARM_PWR_LIMIT
            target = math.copysign(self.p_max_kw, target)

        self.target_kw = target
        max_delta = self.ramp_kw_per_sec * dt
        delta = max(-max_delta, min(max_delta, target - self.power_kw))
        power = self.power_kw + delta
        # 运行中下调功率上限后，上一周期的功率可能仍超限，爬坡后要再次检查。
        if abs(power) > self.p_max_kw:
            self.alarm |= ALARM_PWR_LIMIT
            power = math.copysign(self.p_max_kw, power)
        if abs(power) < 0.01:
            power = 0.0

        # 用本周期实际可充/可放电量限制爬坡后的功率。若已在区间外，只允许向内恢复。
        # 1 kW 持续 dt 秒对应 dt/3600 kWh。除以容量再乘 100 得到 SOC 变化的百分点。
        pct_per_kw = 100.0 * dt / (3600.0 * self.cap_kwh)
        if power < 0:
            room = max(0.0, self.soc_max_pct - self.soc_pct)
            # 充电时只有乘以充电效率后的能量进入电池。
            per_kw = pct_per_kw * self.eff_chg
            power = max(power, -room / per_kw)
            self.soc_pct += min(room, -power * per_kw)
        elif power > 0:
            room = max(0.0, self.soc_pct - self.soc_min_pct)
            # 放电时电池要额外承担损耗，电量扣减按输出能量除以放电效率计算。
            per_kw = pct_per_kw / self.eff_dis
            power = min(power, room / per_kw)
            self.soc_pct -= min(room, power * per_kw)

        self.power_kw = power
        # 0.5 kW 只用于区分显示状态。能量积分已按实际功率计算。
        if abs(power) < 0.5:
            self.state = ST_STANDBY
        else:
            self.state = ST_CHARGE if power < 0 else ST_DISCHARGE

    def step(self, dt: float = 0.1) -> None:
        """推进一个仿真周期。dt 以秒计，非法步长回退到 0.1 秒。"""
        if not math.isfinite(dt) or dt <= 0:
            dt = 0.1

        self.alarm = 0
        if self.source_sim:
            if self.auto_sweep:
                self.sim_hz = self.nominal_hz + 0.35 * math.sin(
                    2.0 * math.pi * self.runtime_sec / 24.0
                )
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
            if f > self.nominal_hz + 0.5:
                self.alarm |= ALARM_OVER_FREQ
            if f < self.nominal_hz - 0.5:
                self.alarm |= ALARM_UNDER_FREQ
        else:
            self.alarm |= ALARM_INVALID_INPUT
        if self.comm_fault:
            self.alarm |= ALARM_COMM_FAULT

        self._apply_power(self._requested_power(), dt)
        self.energy_kwh = self.cap_kwh * self.soc_pct / 100.0
        if self.soc_pct >= self.soc_max_pct:
            self.alarm |= ALARM_SOC_HIGH
        if self.soc_pct <= self.soc_min_pct:
            self.alarm |= ALARM_SOC_LOW

        # 一条记录对应一个告警，部分恢复不会清除仍然存在的告警。
        # 异或只留下本周期发生变化的位，再根据当前值区分触发和恢复。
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
        self.tick += 1
        self.runtime_sec += dt
