"""启动、周期调度与设备告警的回归测试。"""
import unittest
from unittest.mock import patch

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QDialog

from app import application
from app.alarms.device_alarms import DeviceAlarms
from app.communications.cms_config import CmsConfig
from app.communications.cms_worker import CmsPollResult
from app.communications.device_state import CmsState
from protocols.cms_modbus import CmsData, POINTS
from app.communications.pcs_config import PcsConfig
from app.core.ems_core import EmsCore
from app.task_manager import TaskManager
from protocols.pcs_modbus import PcsData, REG_COUNT


class RuntimeTests(unittest.TestCase):
    def test_cms_ignores_old_source_but_clears_invalid_current_data(self):
        config = CmsConfig(simulate=False, collecting=True)
        data = CmsData(raw=[0] * len(POINTS))
        state = CmsState(data=data)
        stale = CmsPollResult(None, "模拟超时", 0, 1, config.port, True, 3)
        self.assertFalse(state.accept(stale, config, 3))
        self.assertIs(state.data, data)
        self.assertEqual(state.error, "")
        short = CmsPollResult(CmsData(raw=[0]), "", 1, 1, config.port, False, 3)
        self.assertTrue(state.accept(short, config, 3))
        self.assertIsNone(state.data)
        self.assertIn("无效", state.error)

    def test_cancel_closes_database_without_starting_window(self):
        with (patch.object(application, "QApplication"),
              patch.object(application, "EmsDatabase") as db,
              patch.object(application, "LoginDialog") as login,
              patch.object(application, "HmiWindow") as window):
            db.return_value.get_setting.return_value = "dark_blue"
            login.return_value.exec.return_value = QDialog.DialogCode.Rejected
            application.main()
            window.assert_not_called()
            db.return_value.close.assert_called_once_with()

    def test_ui_refresh_does_not_simulate(self):
        owner = QObject()
        core = EmsCore()
        tasks = TaskManager(owner, core, CmsConfig(), PcsConfig())
        samples = []
        tasks.sample_ready.connect(lambda: samples.append(core.tick))
        self.assertEqual(tasks.timer.interval(), 100)
        tasks.timer.timeout.emit()
        tasks.timer.timeout.emit()
        self.assertEqual(samples, [0, 0])
        self.assertAlmostEqual(core.runtime_sec, 0.0)

    def test_disconnect_preserves_faults_until_valid_frame(self):
        alarms = DeviceAlarms()
        fault = PcsData(raw=[1] * REG_COUNT)
        events = alarms.update("PCS", "A", fault)
        self.assertTrue(events)
        self.assertEqual(len(alarms.update("PCS", "A", None)), 1)
        self.assertEqual(alarms.update("PCS", "A", None), [])
        self.assertEqual(alarms.update("PCS", "B", PcsData(raw=[0] * REG_COUNT)), [])
        restored = alarms.update("PCS", "A", fault)
        self.assertEqual(len(restored), 1)
        self.assertIn("通信中断", restored[0].cleared)
        cleared = alarms.update("PCS", "A", PcsData(raw=[0] * REG_COUNT))
        self.assertEqual([e.cleared for e in cleared], [e.message for e in events])
