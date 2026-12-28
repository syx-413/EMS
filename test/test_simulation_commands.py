"""不创建 Qt 窗口，直接验证本地仿真命令与会话切换。"""
import unittest
from unittest.mock import Mock

from app.core.ems_core import EmsCore, MODE_AUTO, MODE_MANUAL
from app.operator_session import OperatorSession
from app.simulation_commands import SimulationCommands
from app.storage.db import EmsDatabase, ROLE_ADMIN, ROLE_OPERATOR, ROLE_VIEWER, User


class SimulationCommandTests(unittest.TestCase):
    def setUp(self):
        self.db = Mock(spec=EmsDatabase)
        self.core = EmsCore()
        self.session = OperatorSession(self.db, self.core, None)
        self.commands = SimulationCommands(self.session)

    def test_anonymous_disabled_and_read_only_users_cannot_control(self):
        self.core.run = False
        self.core.mode = MODE_AUTO
        self.core.comm_fault = True
        self.core.source_sim = True
        self.core.auto_sweep = True
        before = (self.core.sim_hz, self.core.manual_set_kw)
        for user in (None, User(1, "disabled", "停用", ROLE_ADMIN, enabled=False),
                     User(2, "viewer", "值班员", ROLE_VIEWER)):
            with self.subTest(user=user):
                self.session.user = user
                self.assertFalse(self.session.is_admin())
                self.commands.set_running(True)
                self.assertFalse(self.commands.set_manual_power(19))
                self.assertFalse(self.commands.clear_fault())
                self.commands.set_frequency(49.8)
                self.assertFalse(self.core.run)
                self.assertTrue(self.core.comm_fault)
                self.assertTrue(self.core.auto_sweep)
                self.assertEqual(self.core.mode, MODE_AUTO)
                self.assertEqual((self.core.sim_hz, self.core.manual_set_kw), before)
                self.assertEqual(self.db.add_operation_log.call_args.kwargs["result"], "拒绝")

    def test_manual_mode_and_sweep_follow_active_source(self):
        self.session.user = User(3, "operator", "操作员", ROLE_OPERATOR)
        self.core.mode = MODE_AUTO
        self.assertTrue(self.commands.set_manual_power(-25))
        self.assertEqual((self.core.mode, self.core.manual_set_kw), (MODE_MANUAL, -25))
        record = self.db.add_operation_log.call_args.kwargs
        self.assertEqual((record["username"], record["module"]), ("operator", "PCS"))
        self.core.source_sim = True
        self.commands.set_sweep(True)
        self.commands.set_frequency(50.1)
        self.assertFalse(self.core.auto_sweep)
        self.core.source_sim = False
        self.commands.set_sweep(True)
        self.commands.set_frequency(49.9)
        self.assertFalse(self.core.auto_sweep)
        self.assertEqual(self.core.sim_hz, 50.1)
