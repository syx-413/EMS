"""EMS 控制仿真回归测试，所有输入均在内存中构造。"""

import math
import unittest
from random import Random

from app.core.ems_core import (
    ALARM_COMM_FAULT, ALARM_PWR_LIMIT, ALARM_SOC_HIGH, ALARM_SOC_LOW,
    EmsCore, MODE_AUTO, MODE_MANUAL, ST_CHARGE, ST_DISCHARGE, ST_FAULT,
    ST_STANDBY, ST_STOP, STRATEGY_PLAN,
)


# 直接推进仿真步长，独立检查功率、能量、状态和告警之间的约束。
class CoreTests(unittest.TestCase):
    # 容量乘以 SOC 应等于初始电量，非法效率、范围或非有限输入必须在初始化时拒绝。
    def test_initial_energy_soc_and_efficiency(self):
        self.assertEqual(EmsCore(cap_kwh=320, soc_pct=25).energy_kwh, 80)
        self.assertEqual(EmsCore(cap_kwh=320, energy_kwh=120).soc_pct, 37.5)
        self.assertRaises(ValueError, EmsCore, cap_kwh=0)
        self.assertRaises(ValueError, EmsCore, soc_pct=math.nan)
        self.assertRaises(ValueError, EmsCore, energy_kwh=201)
        self.assertRaises(ValueError, EmsCore, soc_min_pct=95)
        self.assertRaises(ValueError, EmsCore, eff_chg=math.inf)
        self.assertRaises(ValueError, EmsCore, eff_dis=0)

    # 同时改变步长、功率限制、启停与故障条件，逐步校验实际功率和电量守恒。
    def test_energy_balance_with_variable_intervals_and_limits(self):
        # 固定局部随机种子，让边界附近和长短步长组合在失败时可以重现。
        rng = Random(44)
        core = EmsCore(mode=MODE_MANUAL, auto_sweep=False)
        for index in range(10000):
            if index % 9 == 0:
                core.set_soc(rng.choice((10.0, 10.000001, 94.999999, 95.0, rng.uniform(10, 95))))
            core.run = rng.random() > 0.05
            core.comm_fault = rng.random() < 0.05
            core.p_max_kw = rng.uniform(10, 500)
            core.manual_set_kw = rng.uniform(-550, 550)
            dt = 10 ** rng.uniform(-2, 4)
            before = core.energy_kwh
            core.step(dt)
            self.assertTrue(10 <= core.soc_pct <= 95)
            self.assertLessEqual(abs(core.power_kw), core.p_max_kw)
            if not core.run or core.comm_fault:
                self.assertEqual(core.power_kw, 0)
            efficiency = core.eff_chg if core.power_kw < 0 else 1 / core.eff_dis
            # 功率正值为放电。秒换算为小时后，充电乘效率，放电除效率。
            expected = before - core.power_kw * dt * efficiency / 3600
            self.assertAlmostEqual(core.energy_kwh, expected, delta=1e-10)

    # 从充电和放电两种状态分别停机或触发通信故障，当前步即归零并保持原电量。
    def test_stop_and_comm_fault_cut_power_and_freeze_energy(self):
        for reason, state in (("stop", ST_STOP), ("fault", ST_FAULT)):
            for previous in (-90.0, 90.0):
                with self.subTest(reason=reason, previous=previous):
                    core = EmsCore(run=reason != "stop", comm_fault=reason == "fault",
                                   power_kw=previous)
                    energy = core.energy_kwh
                    core.step()
                    self.assertEqual(core.state, state)
                    self.assertEqual(core.power_kw, 0)
                    self.assertEqual(core.target_kw, 0)
                    self.assertEqual(core.energy_kwh, energy)

    # 反向指令下达后，状态应随实际功率依次经历放电、待机、充电。
    def test_ramp_and_state_reflect_actual_direction(self):
        core = EmsCore(mode=MODE_MANUAL, manual_set_kw=100)
        core.step(0.2)
        self.assertEqual(core.power_kw, 10)
        core.manual_set_kw = -100
        core.step()
        self.assertEqual((core.power_kw, core.state), (5, ST_DISCHARGE))
        core.step()
        self.assertEqual((core.power_kw, core.state), (0, ST_STANDBY))
        core.step()
        self.assertEqual((core.power_kw, core.state), (-5, ST_CHARGE))

    # 接近边界时只能使用剩余的能量空间，到达边界后仍应允许反方向运行。
    def test_residual_power_cannot_cross_soc_bounds(self):
        for power, soc, bound, alarm in (
            (100.0, 10.0001, 10.0, ALARM_SOC_LOW),
            (-100.0, 94.9999, 95.0, ALARM_SOC_HIGH),
        ):
            with self.subTest(power=power):
                core = EmsCore(mode=MODE_MANUAL, manual_set_kw=power, power_kw=power)
                core.set_soc(soc)
                before = core.energy_kwh
                core.step(1)
                self.assertAlmostEqual(core.soc_pct, bound)
                self.assertTrue(core.alarm & alarm)
                efficiency = core.eff_chg if power < 0 else 1 / core.eff_dis
                self.assertAlmostEqual(before - core.energy_kwh, core.power_kw * efficiency / 3600)
                core.step()
                self.assertEqual(core.power_kw, 0)
                self.assertEqual(core.target_kw, 0)
                core.manual_set_kw = -power
                core.step()
                self.assertLess(core.power_kw * power, 0)

    # SOC 已经高于上限时应停止充电，只有实际放电才可降低现有电量。
    def test_tightening_soc_limits_does_not_create_energy(self):
        core = EmsCore(mode=MODE_MANUAL, manual_set_kw=-100, power_kw=-100)
        core.set_soc(97)
        core.step()
        self.assertEqual(core.power_kw, 0)
        self.assertEqual(core.soc_pct, 97)
        core.manual_set_kw = 100
        core.step()
        self.assertLess(core.soc_pct, 97)

    # 即使上一个周期功率更高，新限值也要立刻约束当前输出并触发限功率告警。
    def test_reduced_power_limit_applies_to_actual_power(self):
        core = EmsCore(mode=MODE_MANUAL, manual_set_kw=100, power_kw=90, p_max_kw=20)
        core.step()
        self.assertEqual(core.power_kw, 20)
        self.assertTrue(core.alarm & ALARM_PWR_LIMIT)

    # 偏差换向、退出自动模式或通信故障都必须重新累计连续越限次数。
    def test_frequency_requires_consecutive_deviations_on_the_same_side(self):
        # 关闭扫频且不做平滑，保证每一步的频率偏差方向可控。
        core = EmsCore(auto_sweep=False, sim_hz=50.3, filt_alpha=1)
        core.step()
        core.step()
        core.sim_hz = 49.7
        core.step()
        self.assertEqual(core.target_kw, 0)
        core.step()
        core.step()
        self.assertAlmostEqual(core.target_kw, 62.5)
        core.mode = MODE_MANUAL
        core.step()
        core.mode = MODE_AUTO
        core.step()
        self.assertEqual(core.target_kw, 0)
        core.step()
        core.step()
        self.assertAlmostEqual(core.target_kw, 62.5)
        core.comm_fault = True
        core.step()
        core.comm_fault = False
        core.step()
        self.assertEqual(core.target_kw, 0)

    # 计划中的 NaN 和正负无穷应回落到零功率，避免污染后续电量计算。
    def test_nonfinite_command_never_becomes_an_output(self):
        for value in (math.nan, math.inf, -math.inf):
            core = EmsCore(strategy=STRATEGY_PLAN, plan_kw=[value] * 24)
            core.step()
            self.assertEqual((core.power_kw, core.target_kw), (0, 0))
            self.assertTrue(math.isfinite(core.energy_kwh))

    # 同周期两项告警各记录一次，过频恢复后通信故障仍应保持。
    def test_two_simultaneous_alarms_can_recover_independently(self):
        core = EmsCore(auto_sweep=False, sim_hz=51, comm_fault=True)
        core.step()
        self.assertEqual(sum("触发告警" in line for line in core.events), 2)
        core.step()
        self.assertEqual(len(core.events), 2)
        core.sim_hz = 50
        core.step()
        self.assertEqual(core.alarm, ALARM_COMM_FAULT)
        self.assertIn("告警恢复：过频", core.events[-1])
