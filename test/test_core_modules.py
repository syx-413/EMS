"""控制、策略、保护和仿真之间的边界行为。"""
import math
import time
import unittest

from app.core.control.power_control import ramp_power
from app.core.control.state_machine import operating_state
from app.core.ems_core import (
    ALARM_COMM_FAULT, ALARM_INVALID_INPUT, ALARM_OVER_FREQ, ALARM_PWR_LIMIT,
    EmsCore, MODE_MANUAL, ST_STOP, STRATEGY_PLAN,
)
from app.core.protection.manager import input_alarms
from app.core.simulation.plant import battery_step
from app.core.strategy.frequency import frequency_request
from app.core.strategy.schedule import default_plan, plan_power


class ModuleTests(unittest.TestCase):
    def test_frequency_reversal_and_deadband_clear_confirmation(self):
        self.assertEqual(frequency_request(-0.25, .05, 250, 3, 2, 1), (0, 1, -1))
        self.assertEqual(frequency_request(-0.25, .05, 250, 3, 2, -1), (50, 3, -1))
        self.assertEqual(frequency_request(.05, .05, 250, 3, 3, 1), (0, 0, 0))

    def test_schedule_is_independent_per_instance(self):
        plan = default_plan()
        plan[23] = 33
        at_23 = time.gmtime(23 * 3600)
        self.assertEqual(plan_power(plan, at_23), 33)
        self.assertEqual(EmsCore().plan_power(at_23), -20)
        self.assertEqual(plan_power([], at_23), 0)

    def test_manual_does_not_read_schedule(self):
        core = EmsCore(mode=MODE_MANUAL, strategy=STRATEGY_PLAN, manual_set_kw=12, dev_count=2)
        core.plan_kw = [math.nan] * 24
        core.step()
        self.assertEqual((core.target_kw, core.dev_count, core.alarm), (12, 0, 0))

    def test_input_alarms_and_stop_priority(self):
        self.assertEqual(input_alarms(math.nan, 50, True), ALARM_COMM_FAULT | ALARM_INVALID_INPUT)
        self.assertEqual(operating_state(False, True, 80), ST_STOP)
        core = EmsCore(auto_sweep=False)
        core.step()
        core.sim_hz = 50.6
        core.step()
        self.assertLess(core.freq_hz, 50.5)
        self.assertTrue(core.alarm & ALARM_OVER_FREQ)

    def test_ramp_respects_lowered_limit_and_battery_room(self):
        target, power, alarms = ramp_power(-20, 90, 5, 40, 10, 10, 95)
        self.assertEqual((target, power, alarms), (-20, 40, ALARM_PWR_LIMIT))
        self.assertEqual(battery_step(power, .1, 10, 200, 10, 95, .95, .95), (0, 10))
