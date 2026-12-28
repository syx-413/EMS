"""主窗口离屏回归测试。用临时数据库和虚拟串口运行，不需要现场设备。"""
from __future__ import annotations

import csv
import importlib.util
import os
import select
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

# 必须在创建 QApplication 前设置，否则无桌面的环境可能无法加载 Qt 平台插件。
os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPushButton, QTableWidget

from app.alarms.alarm_popup import AlarmPopupDialog
from app.communications.bms_config import BmsConfig
from app.communications.cms_config import CmsConfig
from app.communications.cms_worker import CmsPollResult
from app.communications.pcs_config import PcsConfig
from app.communications.pcs_worker import PcsPollResult
from app.core.ems_core import MODE_AUTO, MODE_MANUAL, STRATEGY_FREQ
from app.storage.db import EmsDatabase, LEVEL_ALARM
from app.ui.auth_ui import LoginDialog
from app.ui.theme import current_theme
from app.ui.hmi import HmiWindow
from app.ui.strategy_page import PLAN_HOUR_CELLS
from app.storage.strategy import STRATEGY_SETTING
from protocols.cms_modbus import CmsData, REQUEST_FRAME
from protocols.libmodbus import append_crc
from protocols.pcs_modbus import PcsData
from test.test_communications import response


# 用真实 Qt 控件验证信号连接、权限、页面数据和关闭流程。
class HmiTests(unittest.TestCase):
    # 所有用例共享 QApplication，关闭单个测试窗口时不结束整个 Qt 应用。
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        assert isinstance(cls.app, QApplication)
        cls.app.setQuitOnLastWindowClosed(False)

    # 把数据库与 CSV 重定向到每个用例的临时目录，屏蔽本机串口枚举。
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        # 同时隔离主窗口使用的数据目录与注入的数据库，避免读写项目下的 data 文件。
        data = patch("app.ui.hmi.DATA_DIR", self.path)
        data.start()
        self.addCleanup(data.stop)
        ports = patch("app.ui.settings_page.available_serial_ports", return_value=[])
        ports.start()
        self.addCleanup(ports.stop)
        self.db = EmsDatabase(self.path / "ems.db")
        self.addCleanup(self.db.close)
        CmsConfig(collecting=False).save(self.db)
        self.admin = self.db.get_user("admin")
        self.window = self.make_window()

    # 默认停下定时器和后台采集，便于用例逐帧注入状态、精确控制刷新时机。
    def make_window(self, auto_cleanup=True):
        window = HmiWindow(db=self.db, current_user=self.admin)
        if auto_cleanup:
            self.addCleanup(self.close_window, window)
        window.timer.stop()
        window.cms_worker.stop_polling()
        window.pcs_worker.stop_polling()
        return window

    # 按退出流程关闭窗口，并在下一用例开始前处理 Qt 的延迟删除事件。
    def close_window(self, window):
        window._exit_authorized = True
        with patch("app.ui.hmi.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard):
            window.close()
        self.app.processEvents()
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    # 从回车登录、保存两路串口配置到表格和告警更新，走完整的真实界面事件链。
    @unittest.skipUnless(hasattr(os, "openpty") and importlib.util.find_spec("serial"),
                         "requires POSIX pseudo terminals and pyserial")
    def test_login_and_two_serial_ports_through_the_live_hmi(self):
        # 返回测试设备端文件描述符和应用可打开的虚拟串口路径。
        def virtual_port():
            master, slave = os.openpty()
            self.addCleanup(os.close, master)
            self.addCleanup(os.close, slave)
            return master, os.ttyname(slave)

        cms, cms_port = virtual_port()
        pcs, pcs_port = virtual_port()
        login = LoginDialog(self.db)
        self.addCleanup(login.deleteLater)
        login.show()
        login.ed_pwd.setText("admin123")
        QTest.keyClick(login.ed_pwd, Qt.Key.Key_Return)
        self.assertEqual(login.result(), QDialog.DialogCode.Accepted)

        # 本用例保留定时器和两个工作线程，才能覆盖从虚拟串口到 Qt 事件队列的实际路径。
        w = HmiWindow(db=self.db, current_user=login.user)
        self.addCleanup(self.close_window, w)
        w.resize(1366, 768)
        w.show()
        w.w["navBtn8"].click()
        panel = w.settings_page
        panel.port_combo.setCurrentText(cms_port)
        panel.timeout_spin.setValue(3.0)
        panel.interval_spin.setValue(60000)
        panel.collecting_check.setChecked(True)
        panel.save_btn.click()
        panel.config_tabs.setCurrentWidget(panel.pcs_box)
        panel.pcs_port_combo.setCurrentText(pcs_port)
        panel.pcs_timeout_spin.setValue(3.0)
        panel.pcs_interval_spin.setValue(60000)
        panel.pcs_collecting_check.setChecked(True)
        panel.pcs_save_btn.click()
        w.w["navBtn1"].click()

        for fd, request, reply in (
            (cms, REQUEST_FRAME, response(3, [5, 0, 62, 750, 0xFFFF] + [0] * 15)),
            (pcs, append_crc(bytes.fromhex("01 04 00 00 00 43")),
             response(4, [2300] + [0] * 65 + [4])),
        ):
            self.assertTrue(select.select([fd], [], [], 2)[0])
            self.assertEqual(os.read(fd, 8), request)
            os.write(fd, reply)

        # 用单调时钟限制总等待时间。qWait 允许处理排队中的信号和界面刷新。
        end = time.monotonic() + 3
        while w.cms_data is None or w.pcs_data is None or w._cms_dirty or w._pcs_dirty:
            self.assertLess(time.monotonic(), end, "serial data did not reach the HMI")
            QTest.qWait(10)
        self.assertEqual(w.w["cms_data1"].item(4, 1).text(), "-1")
        fault = w.pcs_monitor.faults.item(0, 0)
        assert fault is not None and w.alarm_popup is not None
        self.assertEqual(fault.text(), "ACDC5")
        self.assertEqual(w.alarm_popup.unacked_count, 1)
        self.assertIn("R67 BIT2", w.alarm_popup._records[0].message)
        self.assertEqual(w.w["io_comm"].item(0, 1).text(), "在线")
        self.assertEqual(w.w["io_comm"].item(9, 1).text(), "在线")

    def test_notification_cards_sync_and_persist_without_acknowledging(self):
        w = self.window
        w.show()
        w._goto(8)
        page = w.settings_page
        page.section_buttons[2].click()
        self.assertIs(page.sections.currentWidget(), page.preferences_page)
        popup = w.alarm_popup
        self.assertTrue(page.notification_check.isChecked())
        popup.push_alert(LEVEL_ALARM, "EMS", "测试告警一")
        self.assertGreater(w.alarm_notifications.active_count, 0)
        page.notification_check.click()
        self.assertFalse(popup.auto_popup_enabled)
        self.assertEqual(w.alarm_notifications.active_count, 0)
        count = popup.unacked_count
        popup.push_alert(LEVEL_ALARM, "EMS", "测试告警二")
        self.assertEqual(popup.unacked_count, count + 1)
        self.assertEqual(w.alarm_notifications.active_count, 0)
        restored = self.make_window()
        self.assertFalse(restored.settings_page.notification_check.isChecked())
        restored.alarm_popup.chk_auto_popup.click()
        self.assertTrue(restored.settings_page.notification_check.isChecked())
        self.assertEqual(self.db.get_setting("alarm.cards"), "1")

    def test_monitoring_only_controls(self):
        w = self.window
        for key in ("navBtn4", "ioFaultBox", "stSource", "st_csv", "pcsSet", "pcsRunSet"):
            self.assertTrue(w.w[key].isHidden(), key)
        self.assertTrue(w.alarm_popup.btn_reset.isHidden())
        self.assertFalse(hasattr(w.settings_page, "simulate_check"))
        self.assertFalse(hasattr(w.settings_page, "source_page"))

    def test_settings_shortcut_and_alarm_log_navigation(self):
        w = self.window
        p = w.settings_page
        w.resize(1366, 768)
        w.show()
        self.app.processEvents()
        QTest.keyClick(w, Qt.Key.Key_9, Qt.KeyboardModifier.ControlModifier)
        QTest.qWait(160)
        self.assertIs(w.w["stack"].currentWidget(), p)
        self.assertTrue(w.w["navBtn8"].isChecked())
        self.assertEqual((w.width(), w.height()), (1366, 768))
        for index, page in enumerate((p.serial_page, p.point_page, p.preferences_page)):
            p.section_buttons[index].click()
            self.assertIs(p.sections.currentWidget(), page)
        w._on_alarm_view_logs(LEVEL_ALARM)
        self.assertIs(w.w["stack"].currentWidget(), w.log_page)
        self.assertTrue(w.w["navBtn7"].isChecked())

    def test_configuration_controls_only_appear_in_system_settings(self):
        w = self.window
        self.assertIsNone(w.findChild(QPushButton, "themeBtn"))
        actions = {action.text() for action in w.user_menu.actions()}
        self.assertFalse(actions.intersection({"用户管理", "修改密码", "切换用户"}))
        self.assertIn("退出登录", actions)
        self.assertIn("退出系统", actions)
        self.assertIsNone(self.window.findChild(QPushButton, "exitBtn"))
        self.assertIs(self.window.w["clock"].parentWidget(), self.window.w["footer"])
        for name in ("cms_config_btn", "cms_sim", "cms_port", "st_sim"):
            self.assertNotIn(name, w.w)
        for name in ("pageCMS", "pagePCS"):
            buttons = w.w[name].findChildren(QPushButton)
            self.assertNotIn("串口配置", [button.text() for button in buttons])
        panel = w.settings_page
        panel.port_combo.setCurrentText("COM7")
        panel.save_btn.click()
        self.assertIn("COM7", w.w["cms_source"].text())
        panel.port_combo.setCurrentText("COM8")
        w.w["cms_btn"].click()
        self.assertTrue(w.cms_config.collecting)
        self.assertEqual(CmsConfig.load(self.db).port, "COM7")

    def test_bms_presets_survive_restart_without_opening_a_port(self):
        w = self.window
        p = w.settings_page
        w._goto(8)
        p.config_tabs.setCurrentWidget(p.bms_box)
        with patch("app.ui.settings_page.available_serial_ports", return_value=[("COM8", "USB")]):
            p.refresh_ports_btn.click()
            p.ports_table.setCurrentCell(0, 1)
        self.assertEqual(p.bms_port_combo.currentText(), "COM8")
        self.assertEqual(p.port_combo.currentText(), "COM3")
        p.bms_save_btn.click()
        self.assertIn("波特率", p.status_label.text())
        self.assertEqual(self.db.get_setting("bms.port"), "")
        p.bms_baud_combo.setCurrentText("38400")
        p.bms_timeout_spin.setValue(1.2)
        p.bms_interval_spin.setValue(800)
        p.bms_save_btn.click()
        self.assertIn("不启动采集", p.status_label.text())
        replacement = self.make_window()
        self.assertEqual(replacement.bms_config, BmsConfig("COM8", 38400, 1.2, 800))
        self.assertFalse(replacement.pcs_config.collecting)
        self.assertFalse(replacement.cms_config.collecting)
        self.assertIn("未接入", replacement.w["bmsRun"].title())
        self.assertEqual(replacement.w["io_comm"].item(1, 1).text(), "未接入")

    def test_station_configuration_and_point_selection(self):
        from app.ui.point_view import PointEditor
        from app.ui.dashboard import Tile, BindingDialog
        w = self.window
        page = w.settings_page
        w._goto(8)
        page.slave_spin.setValue(2)
        page.save_btn.click()
        page.pcs_slave_spin.setValue(7)
        page.pcs_save_btn.click()
        page.bms_port_combo.setCurrentText("COM8")
        page.bms_baud_combo.setCurrentText("9600")
        page.bms_slave_spin.setValue(12)
        page.bms_save_btn.click()
        self.assertEqual(CmsConfig.load(w.db).slave_id, 2)
        self.assertEqual(PcsConfig.load(w.db).slave_id, 7)
        self.assertEqual(BmsConfig.load(w.db).slave_id, 12)
        page.pcs_defaults_btn.click()
        self.assertEqual(page.pcs_slave_spin.value(), 1)
        view = w.point_views["PCS"]
        editor = PointEditor("PCS", view.points[:1], w)
        editor.insert(view.points[0].fields(), "手动", True)
        editor.table.item(1, 9).setText("9")
        editor.save()
        self.assertTrue(w._save_points(view, editor.result_points, view.columns))
        dialog = BindingDialog(view.canvas, Tile("3x", 1, slave_id=9))
        dialog.apply()
        self.assertEqual(dialog.tile.key, ("3x", 1, 9))
        w._on_pcs_station(w.pcs_worker.revision - 1, 9, [1999] * 67)
        self.assertNotIn(9, w._station_frames["PCS"])
        w._on_pcs_station(w.pcs_worker.revision, 9, [1234] * 67)
        w._display_channel(view, w.pcs_config, [2300] * 67, "测试")
        self.assertEqual(view.table.item(0, 2).text(), "230")
        self.assertEqual(view.table.item(1, 2).text(), "123.4")
        w._on_pcs_station(w.pcs_worker.revision, 9, None)
        w._display_channel(view, w.pcs_config, [2300] * 67, "测试")
        self.assertEqual(view.table.item(1, 2).text(), "—")
        self.assertEqual(self.make_window().point_views["PCS"].points[1].slave_id, 9)

    def test_pcs_baudrate(self):
        w = self.window
        w._goto(8)
        p = w.settings_page
        self.assertEqual(p.pcs_baud_combo.currentText(), "9600")
        p.pcs_baud_combo.setCurrentText("19200")
        p.pcs_save_btn.click()
        self.assertEqual(w.pcs_config.baudrate, 19200)
        self.assertEqual(PcsConfig.load(w.db).baudrate, 19200)
        p.pcs_defaults_btn.click()
        self.assertEqual(p.pcs_baud_combo.currentText(), "9600")
        p.refresh()
        self.assertEqual(p.pcs_baud_combo.currentText(), "19200")

    def test_account_summary_clears_when_switching_to_viewer(self):
        w = self.window
        w._goto(8)
        page = w.settings_page
        page.port_combo.setCurrentText("COM12")
        page.account_btn.click()
        self.assertTrue(page.account_dialog.isVisible())
        self.assertIs(page.sections.currentWidget(), page.serial_page)
        page.account_dialog.reject()
        self.assertEqual(page.port_combo.currentText(), "COM12")
        table = page.users_table
        self.assertEqual(table.rowCount(), len(self.db.list_users()))
        account, state = table.item(0, 0), table.item(0, 3)
        assert account is not None and state is not None
        self.assertIn("当前登录", account.text())
        self.assertEqual(state.text(), "已启用")
        page.set_user(self.db.get_user("viewer"))
        self.assertTrue(table.isHidden())
        self.assertEqual(table.rowCount(), 0)

    def test_trend_fixed_time_window(self):
        w = self.window
        w.show()
        self.app.processEvents()
        chart = w.w["trend_chart"]
        chart.data.clear()
        for timestamp in (1700000000, 1700000000.1, 1700000003, 1700000030):
            with patch("app.ui.trend_chart.time.monotonic", return_value=timestamp):
                chart.push(50, 0)
            for plot in (chart.top, chart.bottom):
                left, right = plot.getViewBox().viewRange()[0]
                self.assertAlmostEqual(right, 0, delta=0.01)
                self.assertAlmostEqual(right - left, 24, delta=0.01)

    def test_frequency_axis_follows_visible_window(self):
        chart = self.window.w["trend_chart"]
        chart.data.clear()
        chart.set_window(40, locked=True)
        view = chart.top.getViewBox()
        normal = view.viewRange()[1]
        power = chart.bottom.getViewBox().viewRange()[1]
        with patch("app.ui.trend_chart.time.monotonic", side_effect=[0, 1, 2, 3, 44, 45]):
            chart.push(50.35, 10)
            self.assertEqual(view.viewRange()[1], normal)
            chart.push(48, 10)
            self.assertLess(view.viewRange()[1][0], 48)
            chart.push(52, 10)
            self.assertGreater(view.viewRange()[1][1], 52)
            chart.push(50, 10)
            chart.push(50, 10)
            self.assertEqual(view.viewRange()[1], normal)
            chart.set_window(40)
            chart.live.click()
            chart.bottom.getViewBox().setXRange(-44, -4, padding=0)
            self.assertLess(view.viewRange()[1][0], 48)
            self.assertGreater(view.viewRange()[1][1], 52)
            chart.push(47, 10)
            self.assertGreater(view.viewRange()[1][0], 47)
            chart.live.click()
            self.assertLess(view.viewRange()[1][0], 47)
            self.assertEqual(chart.bottom.getViewBox().viewRange()[1], power)

    def test_power_axis_follows_visible_window(self):
        chart = self.window.w["trend_chart"]
        chart.data.clear()
        chart.set_window(40, locked=True)
        view = chart.bottom.getViewBox()
        with patch("app.ui.trend_chart.time.monotonic", side_effect=[0, 1, 2, 3, 44, 45]):
            chart.push(50, 10)
            small = view.viewRange()[1]
            self.assertTrue(10 < small[1] < 20)
            chart.push(50, -155)
            low, high = view.viewRange()[1]
            self.assertLess(low, -155)
            self.assertAlmostEqual(low, -high)
            chart.push(50, 234)
            self.assertGreater(view.viewRange()[1][1], 234)
            chart.push(50, 0)
            chart.push(50, 0)
            self.assertEqual(view.viewRange()[1], small)
            chart.set_window(40)
            chart.live.click()
            view.setXRange(-44, -4, padding=0)
            history = view.viewRange()[1]
            self.assertGreater(history[1], 234)
            chart.push(50, -400)
            self.assertEqual(view.viewRange()[1], history)
            chart.live.click()
            self.assertLess(view.viewRange()[1][0], -400)

    def test_trend_clock_across_midnight_and_pause(self):
        chart = self.window.w["trend_chart"]
        chart.set_window(600)
        axis = chart.time_axis
        midnight = time.mktime((2026, 12, 14, 0, 0, 0, 0, 0, -1))
        with patch("app.ui.trend_chart.time.time", return_value=midnight):
            chart.push(50, 0)
        ticks = axis.tickValues(-600, 0, 1000)
        self.assertEqual(axis.tickStrings([-600, 0], 1, 100), ["23:50:00", "00:00:00"])
        chart.live.click()
        with patch("app.ui.trend_chart.time.time", return_value=midnight + 5):
            chart.push(50, 1)
        self.assertEqual(axis.tickStrings([0], 1, 100), ["00:00:00"])
        chart.live.click()
        self.assertEqual(axis.tickStrings([0], 1, 100), ["00:00:05"])
        self.assertEqual(axis.tickValues(-600, 0, 1000), ticks)

    def test_trend_window_saved_and_restored(self):
        w = self.window
        w._goto(8)
        page = w.settings_page
        page.section_buttons[2].click()
        page.trend_seconds.setValue(120)
        page.trend_locked.setChecked(True)
        page.trend_apply.click()
        chart = w.w["trend_chart"]
        self.assertEqual(chart.bottom.getViewBox().viewRange()[0], [-120, 0])
        w.close()
        restored = self.make_window()
        self.assertEqual(restored.w["trend_chart"].window_seconds, 120)
        self.assertTrue(restored.w["trend_chart"].locked)

    def test_trend_pan_hold_and_resume(self):
        w = self.window
        w.show()
        w.timer.stop()
        self.app.processEvents()
        chart = w.w["trend_chart"]
        chart.data.clear()
        with patch("app.ui.trend_chart.time.monotonic", side_effect=[1700000000 + i / 10 for i in range(301)]):
            for i in range(301):
                chart.push(50, i / 10)
        self.app.processEvents()
        self.assertEqual(len(chart.data), 301)
        view = chart.top.getViewBox()
        pos = chart.canvas.mapFromScene(view.sceneBoundingRect().center())
        viewport = chart.canvas.viewport()
        event = QWheelEvent(QPointF(pos), QPointF(viewport.mapToGlobal(pos)), QPoint(), QPoint(0, 120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                            Qt.ScrollPhase.ScrollUpdate, False)
        QApplication.sendEvent(viewport, event)
        self.app.processEvents()
        self.assertTrue(chart.live.isChecked())
        left, right = view.viewRange()[0]
        self.assertAlmostEqual(right - left, 24)
        self.assertAlmostEqual(right, -2.4)
        self.assertAlmostEqual(chart.freq_curve.getData()[0][0], -30)
        self.assertAlmostEqual(chart.bottom.getViewBox().viewRange()[0][0], left, delta=0.05)
        chart.push(49.95, -17)
        self.assertEqual(chart.power_curve.getData()[1][-1], 30)
        chart.live.click()
        left, right = view.viewRange()[0]
        self.assertAlmostEqual(right - left, 24, delta=0.01)
        self.assertEqual(chart.power_curve.getData()[1][-1], -17)
        self.assertEqual(chart.freq_curve.getData()[1][-1], 49.95)
        chart.set_window(24, locked=True)
        QApplication.sendEvent(viewport, event)
        self.assertFalse(chart.live.isEnabled())
        self.assertFalse(chart.live.isChecked())
        self.assertFalse(chart.canvas.isInteractive())
        self.assertEqual(view.viewRange()[0], [-24, 0])

    def test_footer_and_settings_communication_lights(self):
        w = self.window
        w._goto(8)
        page = w.settings_page
        for key in ("pcs", "bms", "cms", "io", "cool", "fire"):
            self.assertIs(w.w[f"led_{key}"].parentWidget(), w.w["footer"])
        w._refresh()
        self.assertEqual(page.comm_labels["bms"].text(), "未接入")
        for key, light in page.comm_lights.items():
            self.assertEqual(light.on, w.w[f"led_{key}"].on)
            self.assertEqual(light.toolTip(), w.w[f"led_{key}"].toolTip())

    def test_display_editing_is_gated_and_saved_per_device(self):
        from app.ui.point_view import PointEditor
        w = self.window
        w.show()
        p = w.settings_page.point_page
        self.assertFalse(p.edit_mode.isChecked())
        self.assertFalse(p.edit.isEnabled())
        self.assertFalse(p.import_button.isEnabled())
        w._goto(8)
        w.settings_page.section_buttons[1].click()
        p.edit_mode.click()
        for i, name in enumerate(("PCS", "BMS", "CMS"), 1):
            w._goto(i)
            self.assertTrue(w.point_views[name].display_button.isVisible())

        def customize():
            editor = QApplication.activeModalWidget()
            assert isinstance(editor, PointEditor)
            editor.column_checks["字长"].click()
            editor._item(0, 0).setCheckState(Qt.CheckState.Unchecked)
            editor._item(1, 2).setText("自定义名称")
            editor.save()

        QTimer.singleShot(0, customize)
        w.point_views["CMS"].display_button.click()
        p.edit_mode.click()
        self.assertTrue(w.point_views["CMS"].display_button.isHidden())
        p.edit_mode.click()
        w.current_user = self.db.get_user("viewer")
        w._apply_permissions()
        self.assertFalse(p.edit_mode.isEnabled())
        self.assertFalse(p.edit_mode.isChecked())
        self.assertTrue(w.point_views["CMS"].display_button.isHidden())
        w._exit_authorized = True
        w.close()
        restored = self.make_window()
        self.assertFalse(restored.settings_page.point_page.edit_mode.isChecked())
        cms = restored.point_views["CMS"]
        self.assertTrue(cms.table.isColumnHidden(5))
        self.assertEqual(cms.displayed[0].name, "自定义名称")
        self.assertEqual(len(cms.displayed), 19)
        self.assertFalse(restored.point_views["PCS"].table.isColumnHidden(5))

    def test_point_editor_import_manual_and_restart(self):
        from app.ui.point_view import PointEditor
        w = self.window
        w.show()
        w._goto(1)
        view = w.point_views["PCS"]
        path = self.path / "test.csv"
        path.write_text("地址,定义(),数据类型,单位,字长,HMI描述(3x/4x),倍率\n1,A相电压,int16,V,1,3x,0.1\n", encoding="utf-8-sig")

        def replace():
            box = QApplication.activeModalWidget()
            assert isinstance(box, QMessageBox)
            next(b for b in box.buttons() if b.text() == "替换草稿").click()

        def edit():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, PointEditor)
            with patch("app.ui.point_view.QFileDialog.getOpenFileName", return_value=(str(path), "")):
                QTimer.singleShot(0, replace)
                dialog.load_csv()
            dialog.insert(["2", "B相", "int16", "V", "1", "3x", "0.1"], "手动", False)
            dialog.insert(["3", "C相", "int16", "V", "1", "3x", "0.1"], "手动", True)
            dialog.table.setCurrentCell(2, 2)
            dialog.move(-1)
            dialog.save()

        QTimer.singleShot(0, edit)
        w._goto(8)
        w.settings_page.section_buttons[1].click()
        w.settings_page.point_page.edit_mode.click()
        w.settings_page.point_page.edit.click()
        w._goto(1)
        w._refresh()
        self.assertTrue(view.original.isVisible())
        self.assertEqual(view.table.rowCount(), 2)
        self.assertEqual(view.table.item(0, 8).text(), "CSV")
        self.assertEqual(view.table.item(1, 1).text(), "C相")
        self.assertEqual(view.table.item(0, 2).text(), "—")
        w.pcs_config = PcsConfig(collecting=True)
        w.pcs_data = PcsData(raw=[2300] + [0] * 66)
        w._refresh()
        self.assertEqual(view.table.item(0, 2).text(), "230")
        w.close()
        restored = self.make_window()
        saved = restored.point_views["PCS"]
        self.assertFalse(saved.toggle.isChecked())
        self.assertEqual(len(saved.points), 3)
        self.assertEqual(len(saved.displayed), 2)
        self.assertFalse(restored.point_views["CMS"].toggle.isChecked())
        restored.current_user = self.db.get_user("viewer")
        restored._apply_permissions()
        self.assertFalse(restored.settings_page.point_page.edit.isEnabled())
        self.assertFalse(restored.settings_page.point_page.import_button.isEnabled())

    def test_point_bits_and_dashboard(self):
        from app.ui.dashboard import BindingDialog
        from app.ui.point_view import BitEditor, PointEditor
        from PySide6.QtTest import QTest
        from PySide6.QtCore import QPoint, Qt
        w = self.window
        w.show()
        w._goto(8)
        page = w.settings_page.point_page
        self.assertFalse(page.design.isEnabled())
        page.edit_mode.click()

        def configure_bit():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, BitEditor)
            for col, text in enumerate(("自定义位", "断开", "接通"), 2):
                cell = dialog.table.item(15, col)
                assert cell is not None
                cell.setText(text)
            check = dialog.table.item(1, 0)
            assert check is not None
            check.setCheckState(Qt.CheckState.Unchecked)
            dialog.apply()

        def edit():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, PointEditor)
            dialog.table.setCurrentCell(19, 2)
            QTimer.singleShot(0, configure_bit)
            dialog.edit_bits()
            dialog.save()

        def bind_lamp():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, BindingDialog)
            dialog.point.setCurrentIndex(19)
            dialog.mode.setCurrentIndex(16)
            dialog.apply()

        def bind_value():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, BindingDialog)
            dialog.point.setCurrentIndex(0)
            dialog.apply()

        QTimer.singleShot(0, edit)
        page.edit.click()
        page.design.click()
        self.app.processEvents()
        original = w.point_views["PCS"]
        self.assertTrue(original.original.isVisible())
        designer = original.designer
        QTimer.singleShot(0, bind_value)
        designer.add()
        QTimer.singleShot(0, bind_lamp)
        designer.add()
        canvas = original.canvas
        for pos in ("center", "corner"):
            rect = canvas.bounds(canvas.tiles[1])
            start = rect.center().toPoint() if pos == "center" else rect.bottomRight().toPoint() - QPoint(4, 4)
            end = start + QPoint(42, 30)
            QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
            QTest.mouseMove(canvas, end)
            QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)
        designer.save()
        w.close()
        restored = self.make_window()
        restored.show()
        restored._goto(1)
        view = restored.point_views["PCS"]
        self.assertFalse(restored.settings_page.point_page.design.isEnabled())
        self.assertTrue(view.original.isVisible())
        self.assertFalse(view.canvas.editing)
        self.assertTrue(view.canvas.isVisible())
        value, lamp = view.canvas.tiles
        self.assertGreater(lamp.x, 255)
        self.assertGreater(lamp.width, 220)
        view.display({("3x", 20): -32767, ("3x", 1): 2300}, "测试")
        self.assertEqual(lamp.reading(view.canvas.sources, view.canvas.registers)[1:], ("接通", True))
        self.assertEqual(value.reading(view.canvas.sources, view.canvas.registers)[1], "230 V")
        restored.settings_page.point_page.edit_mode.click()
        view.toggle.click()
        view.table.setCurrentCell(19, 2)
        self.assertTrue(view.bits_box.isVisible())
        self.assertEqual(view.table.item(19, 2).text(), "0x8001")
        self.assertIn("BIT15  自定义位  ·  接通", view.bit_labels[14].text())
        view.display({("3x", 20): 0}, "测试")
        self.assertIn("断开", view.bit_labels[14].text())
        view.display({}, "测试")
        self.assertIn("—", view.bit_labels[14].text())
        self.assertEqual(lamp.reading(view.canvas.sources, {})[1:], ("—", None))
        self.assertEqual(lamp.reading({}, {})[1], "绑定失效")

    def test_dashboard_binding_search_free_bits_and_dirty_state(self):
        from app.ui.dashboard import BindingDialog, Tile

        w = self.window
        w.show()
        w._goto(8)
        page = w.settings_page.point_page
        page.edit_mode.click()
        w._goto(1)
        view = w.point_views["PCS"]

        dialog = BindingDialog(view.canvas, Tile("3x", 1))
        dialog.search.setText("输入频率")
        self.assertGreaterEqual(dialog.find_point(("3x", 10)), 0)
        self.assertLess(dialog.point.count(), len(view.canvas.sources) + 1)
        dialog.search.clear()
        dialog.point.setCurrentIndex(dialog.find_point(("3x", 1)))
        dialog.mode.setCurrentIndex(3)
        dialog.title.setText("自定位")
        dialog.color.setCurrentIndex(dialog.color.findData("yellow"))
        dialog.apply()
        self.assertEqual(dialog.tile.bit, 2)
        self.assertEqual(dialog.tile.color, "yellow")
        self.assertEqual(dialog.tile.reading(view.canvas.sources, {("3x", 1): 4}), ("自定位", "1", True))
        self.assertEqual(dialog.tile.reading(view.canvas.sources, {("3x", 1): 0}), ("自定位", "0", False))

        designer = view.designer
        view.canvas.tiles = [dialog.tile]
        view.canvas.current = 0
        view.canvas.sync_mask()
        view.canvas.setFocus()
        QTest.keyClick(view.canvas, Qt.Key.Key_Right)
        self.assertEqual(view.canvas.tiles[0].x, 11)
        self.assertTrue(designer.dirty)
        self.assertTrue(designer.save_button.isEnabled())

    def test_layout_multi_select_drag_align_lock_delete(self):
        from PySide6.QtWidgets import QMenu
        from app.ui.dashboard import Tile
        from app.core.layout.schema import WIDTH

        w = self.window
        w.show()
        w._goto(1)
        view = w.point_views["PCS"]
        designer = view.designer
        designer.enter_button.click()
        canvas = view.canvas
        canvas.tiles = [Tile("3x", 1), Tile("3x", 2, x=410, y=190)]
        canvas.sync_mask()
        designer.mark_dirty()
        self.app.processEvents()

        def center(i):
            return canvas.bounds(canvas.tiles[i]).center().toPoint()

        def menu_action(name):
            def choose(menu, pos):
                for action in menu.actions():
                    if action.text() == name:
                        return action
                    if action.menu():
                        for sub in action.menu().actions():
                            if sub.text() == name:
                                return sub
                self.fail(name)

            class TestMenu(QMenu):
                exec = choose

            with patch("app.ui.device_layout.QMenu", TestMenu):
                designer.tile_menu(center(0))

        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, pos=center(0))
        QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ControlModifier, center(1))
        self.assertEqual(len(canvas.selection), 2)
        start = center(0)
        end = start + QPoint(canvas.width(), 0)
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(canvas, end)
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=end)
        first, second = canvas.tiles
        self.assertEqual(second.x + second.width, WIDTH)
        self.assertEqual(second.x - first.x, 400)
        designer.undo()
        self.assertEqual([t.x for t in canvas.tiles], [10, 410])
        self.assertEqual(len(canvas.selection), 2)
        menu_action("顶端对齐")
        self.assertEqual([t.y for t in canvas.tiles], [10, 10])
        designer.undo()
        self.assertEqual([t.y for t in canvas.tiles], [10, 190])
        menu_action("锁定选中控件")
        designer.save()
        QTest.keyClick(canvas, Qt.Key.Key_Right)
        QTest.keyClick(canvas, Qt.Key.Key_Delete)
        self.assertEqual([t.x for t in canvas.tiles], [10, 410])
        self.assertFalse(designer.dirty)
        saved = w.layout_controller.repository.load(["PCS"]).devices["PCS"]
        self.assertEqual([t.locked for t in saved.widgets], [True, True])
        menu_action("解锁选中控件")
        QTest.keyClick(canvas, Qt.Key.Key_Delete)
        self.assertFalse(canvas.tiles)
        designer.undo()
        self.assertEqual(len(canvas.tiles), 2)

    def test_layout_outline_row_edit_and_panel_geometry(self):
        from app.ui.layout_tools import PanelDialog

        w = self.window
        w.resize(1366, 768)
        w.show()
        w._goto(1)
        designer = w.point_views["PCS"].designer
        designer.enter_button.click()
        self.app.processEvents()
        self.assertLessEqual(w.width(), 1366)
        table = designer.tables["pcs_table"]
        viewport = table.viewport()
        pos = QPoint(12, table.rowViewportPosition(1) + 5)
        QTest.mouseClick(viewport, Qt.MouseButton.LeftButton, pos=pos)
        w._refresh()
        self.assertEqual(designer.outlines[viewport].selected, 1)

        def change_title():
            dialog = QApplication.activeModalWidget()
            dialog.title.setText("双击修改")
            dialog.apply()

        QTimer.singleShot(0, change_title)
        QTest.mouseDClick(viewport, Qt.MouseButton.LeftButton, pos=pos)
        self.assertEqual(designer.bindings["pcs_table/1"].title, "双击修改")
        panel = designer.panels["pcsRun"]

        def change_panel():
            dialog = QApplication.activeModalWidget()
            if isinstance(dialog, PanelDialog):
                dialog.fields[2].setValue(310)
            dialog.accept()

        QTimer.singleShot(0, change_panel)
        QTest.mouseDClick(panel, Qt.MouseButton.LeftButton, pos=QPoint(10, 8))
        self.assertIn("pcsRun", designer.rects)
        self.assertIsNone(designer.outlines[viewport].selected)
        self.assertEqual(designer.outlines[panel].selected, 0)
        designer.undo()
        self.assertNotIn("pcsRun", designer.rects)
        self.assertIn("pcs_table/1", designer.bindings)

    def test_layout_floating_layer_copy_and_double_click(self):
        from app.ui.dashboard import Tile

        w = self.window
        w.show()
        w._goto(1)
        view = w.point_views["PCS"]
        designer = view.designer
        designer.enter_button.click()
        canvas = view.canvas
        canvas.tiles = [Tile("3x", 1)]
        canvas.sync_mask()
        designer.mark_dirty()
        designer.save()
        designer.layer_button.click()
        self.assertTrue(canvas.isHidden())
        designer.arrange()
        self.assertTrue(canvas.isHidden())
        self.assertFalse(designer.dirty)
        designer.layer_button.click()
        self.assertTrue(canvas.isVisible())

        def change_title():
            dialog = QApplication.activeModalWidget()
            dialog.title.setText("原始控件")
            dialog.apply()

        QTimer.singleShot(0, change_title)
        QTest.mouseDClick(canvas, Qt.MouseButton.LeftButton,
                          pos=canvas.bounds(canvas.tiles[0]).center().toPoint())
        self.assertEqual(canvas.tiles[0].title, "原始控件")
        designer.copy_tile(canvas.tiles[0])
        self.assertNotEqual(canvas.tiles[0].widget_id, canvas.tiles[1].widget_id)
        self.assertEqual(canvas.current, 1)
        designer.undo()
        self.assertEqual(len(canvas.tiles), 1)
        designer.undo()
        self.assertFalse(designer.dirty)
        designer.layer_button.click()
        designer.finish()
        self.assertTrue(canvas.isVisible())
        self.assertFalse(canvas.editing)

    def test_layout_cancel_exit_and_failed_save_keep_session(self):
        from app.ui.dashboard import Tile

        w = self.window
        w.show()
        w._goto(1)
        view = w.point_views["PCS"]
        view.designer.enter_button.click()
        view.canvas.tiles = [Tile("3x", 1)]
        view.designer.mark_dirty()
        page = w.settings_page.point_page
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Cancel) as ask:
            page.edit_mode.click()
            self.assertTrue(page.edit_mode.isChecked())
            self.assertFalse(w.close())
            w._on_logout()
            with patch("app.ui.hmi.LoginDialog") as login:
                login.return_value.exec.return_value = QDialog.DialogCode.Accepted
                login.return_value.user = self.db.get_user("viewer")
                w._on_switch_user()
            self.assertEqual(ask.call_count, 4)
            self.assertEqual(w.current_user, self.admin)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Save), \
                patch.object(QMessageBox, "warning") as warning, \
                patch.object(self.db, "set_settings", side_effect=sqlite3.Error("写入失败")):
            view.designer.finish()
            warning.assert_called_once()
        self.assertTrue(view.designer.dirty)
        self.assertTrue(view.canvas.editing)
        self.assertTrue(page.edit_mode.isChecked())
        self.assertEqual(len(view.canvas.tiles), 1)

    def test_layout_drag_is_one_step_and_shortcuts_follow_save(self):
        from app.ui.dashboard import Tile

        w = self.window
        w.show()
        w._goto(1)
        view = w.point_views["PCS"]
        view.designer.enter_button.click()
        canvas = view.canvas
        canvas.tiles = [Tile("3x", 1)]
        canvas.sync_mask()
        view.designer.mark_dirty()
        view.designer.save()
        self.app.processEvents()
        start = canvas.bounds(canvas.tiles[0]).center().toPoint()
        QTest.mousePress(canvas, Qt.MouseButton.LeftButton, pos=start)
        for dx in (30, 60, 90):
            QTest.mouseMove(canvas, start + QPoint(dx, 0))
        QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, pos=start + QPoint(90, 0))
        moved = canvas.tiles[0].x
        self.assertGreater(moved, 10)
        QTest.keyClick(canvas, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(canvas.tiles[0].x, 10)
        self.assertFalse(view.designer.dirty)
        QTest.keyClick(canvas, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(canvas.tiles[0].x, moved)
        self.assertTrue(view.designer.dirty)

    def test_finish_edit_prompt_saves_layout(self):
        from app.ui.dashboard import Tile

        w = self.window
        w.show()
        w._goto(8)
        page = w.settings_page.point_page
        page.edit_mode.click()
        w._goto(1)
        view = w.point_views["PCS"]
        view.canvas.tiles = [Tile("3x", 1, title="保存测试")]
        view.canvas.sync_mask()
        view.designer.mark_dirty()

        with patch("app.ui.hmi.QMessageBox.question", return_value=QMessageBox.StandardButton.Save) as question:
            next(button for button in view.designer.buttons if button.text() == "完成编辑").click()
        question.assert_called_once()
        self.assertFalse(page.edit_mode.isChecked())
        self.assertEqual(view.canvas.tiles[0].title, "保存测试")

    def test_custom_table_matches_device_table_in_both_themes(self):
        from app.ui.dashboard import TableCell, Tile

        w = self.window
        w.resize(1366, 768)
        w.show()
        self.addCleanup(w._apply_theme, current_theme().key, False)
        w.w["pcsRun"].show()
        w.pcs_monitor.hide()
        for theme in ("dark_blue", "light"):
            w._apply_theme(theme, persist=False)
            for page, device in enumerate(("PCS", "BMS", "CMS"), 1):
                w._goto(page)
                w._refresh()
                self.app.processEvents()
                canvas = w.point_views[device].canvas
                reference = canvas.table_reference
                rows = [[TableCell(text=reference.item(r, c).text()) for c in range(3)] for r in range(3)]
                reference.setFixedWidth(650)
                self.app.processEvents()
                canvas.resize(1000, 600)
                tile = Tile("3x", 1, width=reference.width(), height=200, kind="table",
                            columns=[reference.horizontalHeaderItem(i).text() for i in range(3)], rows=rows)
                canvas.tiles = [tile]
                canvas.sync_mask()
                image = canvas.grab().toImage()
                table = canvas.table_renderer.table
                self.assertEqual(table.rowHeight(0), reference.rowHeight(0))
                self.assertEqual(table.horizontalHeader().height(), reference.horizontalHeader().height())
                self.assertEqual([table.columnWidth(i) for i in range(3)],
                                 [reference.columnWidth(i) for i in range(3)])
                # 相同表头、内容和宽度下，对照原表的表头、网格及交替行。
                original = reference.grab().toImage()
                height = reference.viewport().y() + 3 * reference.rowHeight(0)
                self.assertEqual(image.copy(tile.x, tile.y, tile.width, height),
                                 original.copy(0, 0, tile.width, height), (theme, device))

    def test_custom_table_control_saves_and_reads(self):
        from app.ui.dashboard import TableCell, TableDialog, Tile

        w = self.window
        w.show()
        w._goto(8)
        page = w.settings_page.point_page
        page.edit_mode.click()
        w._goto(1)
        view = w.point_views["PCS"]
        menu = view.designer.add_button.menu()
        self.assertIsNotNone(menu)
        self.assertIn("自定义表格", [action.text() for action in menu.actions()])

        tile = Tile(
            "3x", 1, x=20, y=20, width=420, height=200, kind="table", title="状态汇总",
            columns=["设备", "运行状态"],
            rows=[[
                TableCell(text="PCS"),
                TableCell(area="3x", address=1, bit=2, static=False, color="yellow"),
            ]],
        )
        self.assertTrue(tile.valid())
        dialog = TableDialog(view.canvas, tile)
        dialog.title.setText("联锁状态")
        dialog.headers.setText("设备,运行状态")
        dialog.apply()
        self.assertEqual(dialog.tile.kind, "table")
        self.assertEqual(dialog.tile.columns, ["设备", "运行状态"])
        self.assertEqual(dialog.tile.rows[0][1].reading(view.canvas.sources, {("3x", 1): 4}),
                         ("1", True, "yellow"))

        view.canvas.tiles = [dialog.tile]
        view.canvas.sync_mask()
        view.designer.mark_dirty()
        view.designer.save()
        view.designer.restore()
        restored = view.canvas.tiles[0]
        self.assertEqual(restored.kind, "table")
        self.assertEqual(restored.title, "联锁状态")
        self.assertEqual(restored.columns, ["设备", "运行状态"])
        self.assertIsInstance(restored.rows[0][1], TableCell)
        self.assertEqual(restored.rows[0][1].bit, 2)
        view.canvas.resize(1000, 600)
        self.assertFalse(view.canvas.grab().isNull())

    def test_bit_preview_edit_rebind_and_reload(self):
        from app.ui.point_view import BitEditor, PointEditor
        w = self.window
        w.show()
        w._goto(3)
        view = w.point_views["CMS"]
        view.designer.enter_button.click()
        view.toggle.click()
        w.cms_config = CmsConfig(collecting=True, simulate=False)
        w.cms_data = CmsData(raw=[0] * 17 + [0, 4, 0])
        w._cms_dirty = True
        w._refresh()
        view.table.setCurrentCell(17, 2)
        self.app.processEvents()

        def change():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, BitEditor)
            table = dialog.table
            table.item(0, 0).setCheckState(Qt.CheckState.Unchecked)
            table.item(1, 2).setText("测试反馈")
            table.item(1, 3).setText("未动作")
            table.item(1, 4).setText("已动作")
            register = table.cellWidget(1, 5)
            register.setCurrentIndex(next(i for i in range(register.count())
                                          if register.itemData(i) == ("4x", 42619)))
            table.cellWidget(1, 6).setCurrentIndex(2)
            dialog.apply()

        QTimer.singleShot(0, change)
        QTest.mouseDClick(view.bit_labels[1], Qt.MouseButton.LeftButton)
        self.assertEqual(view.table.currentRow(), 17)
        self.assertTrue(view.toggle.isChecked())
        self.assertIn("测试反馈  ·  已动作", view.bit_labels[0].text())
        self.assertIn("42619 BIT2", view.bit_labels[0].text())
        self.assertEqual(w.w["cms_warn"].item(1, 2).toolTip(), "未动作")
        self.assertFalse(view.designer.dirty)
        editor = PointEditor("CMS", view.points, w)
        self.assertEqual(editor.point_at(17), view.points[17])
        editor.deleteLater()
        restored = self.make_window().point_views["CMS"]
        self.assertEqual(restored.points[17], view.points[17])
        restored.table.setCurrentCell(17, 2)
        restored.display({("4x", 42619): 0}, "测试")
        self.assertIn("未动作", restored.bit_labels[0].text())
        restored.display({}, "离线")
        self.assertIn("测试反馈  ·  —", restored.bit_labels[0].text())

    def test_bit_edit_shortcuts_and_permissions(self):
        w = self.window
        w.show()
        w._goto(3)
        table = w.w["cms_warn"]
        with patch("app.ui.hmi.BitEditor") as editor:
            editor.return_value.exec.return_value = QDialog.DialogCode.Rejected
            table.cellDoubleClicked.emit(2, 4)
            editor.assert_not_called()
            w.point_views["CMS"].designer.enter_button.click()
            pos = table.visualItemRect(table.item(2, 4)).center()
            QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            QTest.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=pos)
            editor.return_value.table.setCurrentCell.assert_called_once_with(10, 2)
            self.assertEqual(editor.call_args.args[0].address, 42618)
            w.pcs_monitor.words.cellDoubleClicked.emit(4, 1)
            self.assertEqual(editor.call_args.args[0].address, 22)
            self.assertEqual(editor.call_count, 2)

    def test_pcs_3x_preview_and_module_addressing(self):
        w = self.window
        w.show()
        w._goto(1)
        w._refresh()
        panel = w.pcs_monitor
        self.assertTrue(panel.isVisible())
        self.assertFalse(w.pcs_config.collecting)
        self.assertEqual(panel.main.item(0, 2).text(), "—")
        self.assertEqual(panel.modules.item(0, 1).text(), "—")
        panel.display("TEST", PcsData(raw=list(range(1, 68))), "", "")
        self.assertIn("0x000B", panel.grid_state.text())
        self.assertIn("0x000C", panel.grid_state.text())
        for i, start in enumerate((13, 24, 35, 46, 57)):
            self.assertEqual(panel.modules.item(i, 4).text(), f"{(start+3)/10:.1f}")
            self.assertEqual(panel.words.item(5, i+1).text(), f"0x{start+10:04X}")

    def test_pcs_fault_left_right_binding_and_restore(self):
        from app.ui.status_binding import StatusBindingDialog
        w = self.window
        w.show()
        w._goto(1)
        view = w.point_views["PCS"]
        d = view.designer
        table = w.w["pcs_fault"]
        d.enter_button.click()
        self.app.processEvents()

        def configure():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, StatusBindingDialog)
            dialog.title.setText("右侧故障")
            editor = dialog.editors[0]
            editor.source.setCurrentIndex(next(i for i in range(editor.source.count())
                                               if editor.source.itemData(i) == ("3x", 20)))
            editor.bit.setCurrentIndex(15)
            editor.low.setText("复归")
            editor.high.setText("触发")
            editor.high_color.setCurrentIndex(editor.high_color.findData("yellow"))
            dialog.apply()

        QTimer.singleShot(0, configure)
        QTest.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton,
                          pos=table.visualItemRect(table.item(0, 3)).center())
        w._refresh()
        self.assertEqual(table.item(0, 0).text(), "EPO故障")
        self.assertEqual(table.item(0, 2).text(), "右侧故障")
        self.assertEqual(table.item(0, 3).text(), "—")
        for word, expected in ((0, "复归"), (32768, "触发")):
            view.display({("3x", 20): word}, "测试")
            d.render()
            self.assertEqual(table.item(0, 3).text(), expected)
        self.assertEqual(table.item(0, 3).foreground().color().name(), current_theme().yellow.lower())
        d.undo()
        self.assertEqual(table.item(0, 2).text(), "系统火警故障")
        d.redo()
        d.mark_dirty()
        self.assertTrue(d.save())
        d.reset()
        self.assertEqual(table.item(0, 2).text(), "系统火警故障")
        d.restore()
        self.assertEqual(table.item(0, 2).text(), "右侧故障")
        restored = self.make_window()
        self.assertEqual(restored.w["pcs_fault"].item(0, 2).text(), "右侧故障")
        self.assertEqual(restored.w["pcs_fault"].item(0, 3).text(), "—")

    def test_bms_binding_state_and_severity_are_independent(self):
        from app.ui.status_binding import StatusBindingDialog
        w = self.window
        w.show()
        w._goto(2)
        view = w.point_views["BMS"]
        d = view.designer
        d.enter_button.click()
        self.app.processEvents()
        fault = w.w["bms_fault"]
        state = w.w["bms_state"]
        original_alarm = w.core.alarm

        def configure():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, StatusBindingDialog)
            editor = dialog.editors[-1]
            if len(dialog.editors) == 3:
                assert dialog.tabs.currentIndex() == 2
                dialog.title.setText("电压保护")
            else:
                dialog.title.setText("运行反馈")
            assert not any(isinstance(editor.source.itemData(i), tuple) for i in range(editor.source.count()))
            editor.source.setCurrentIndex(editor.source.findData("comm"))
            editor.low.setText("断开")
            editor.high.setText("闭合")
            dialog.apply()

        for table, col in ((state, 0), (fault, 3)):
            QTimer.singleShot(0, configure)
            QTest.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton,
                              pos=table.visualItemRect(table.item(0, col)).center())
        w._refresh()
        self.assertEqual(w.core.alarm, original_alarm)
        self.assertEqual(state.item(0, 0).text(), "运行反馈")
        self.assertEqual(state.item(0, 1).text(), "断开")
        self.assertEqual([fault.item(0, i).text() for i in range(4)], ["电压保护", "●", "●", "断开"])
        d.undo()
        self.assertEqual(fault.item(0, 0).text(), "电压欠压")
        self.assertEqual(state.item(0, 0).text(), "运行反馈")
        d.redo()
        d.save()
        restored = self.make_window()
        self.assertEqual(restored.w["bms_fault"].item(0, 3).text(), "断开")

    def test_original_bit_labels(self):
        from app.ui.point_view import BitEditor, PointEditor
        w = self.window
        w.show()
        w.settings_page.point_page.edit_mode.click()

        def configure():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, BitEditor)
            for col, text in ((2, "自定义反馈"), (4, "已触发")):
                item = dialog.table.item(0, col)
                assert item is not None
                item.setText(text)
            editor = dialog.parentWidget()
            assert isinstance(editor, PointEditor)
            dialog.apply()
            QTimer.singleShot(0, editor.save)

        for device, index, key in (("PCS", 1, ("3x", 22)), ("CMS", 3, ("4x", 42618))):
            w._goto(index)
            view = w.point_views[device]
            # 在位编辑器打开时再安排输入，避免点表构造耗时超过固定延迟。
            def run_editor(dialog):
                QTimer.singleShot(0, configure)
                return QDialog.exec(dialog)

            with patch.object(BitEditor, "exec", run_editor):
                view.designer.edit_bits(key)
            self.assertTrue(view.original.isVisible())
            if device == "PCS":
                w.pcs_config = PcsConfig(port="TEST", collecting=True)
                w.pcs_data = PcsData(raw=[0] * 21 + [1] + [0] * 45)
                w._pcs_dirty = True
                w._refresh()
                self.assertIn("自定义反馈 · 已触发", w.pcs_monitor.words.item(4, 1).toolTip())
            else:
                w.cms_config = CmsConfig(collecting=True, simulate=False)
                w.cms_data = CmsData(raw=[0] * 17 + [1, 0, 0])
                w._cms_dirty = True
                w._refresh()
                self.assertEqual(w.w["cms_warn"].item(0, 1).text(), "自定义反馈")
                self.assertEqual(w.w["cms_warn"].item(0, 2).toolTip(), "已触发")
                self.assertEqual(w.w["cms_warn"].item(0, 2).text(), "已触发")

    def test_original_device_layout(self):
        from app.ui.dashboard import BindingDialog
        from PySide6.QtTest import QTest
        from PySide6.QtCore import QPoint, Qt
        w = self.window
        w.show()
        w._goto(1)
        view = w.point_views["PCS"]
        designer = view.designer
        self.assertTrue(view.original.isVisible())
        self.assertTrue(view.toggle.isHidden())
        w.settings_page.point_page.edit_mode.click()
        self.app.processEvents()

        def change():
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, BindingDialog)
            dialog.point.setCurrentIndex(9)
            dialog.title.setText("测试频率")
            dialog.unit.setText("mHz")
            dialog.scale.setText("100")
            dialog.apply()

        QTimer.singleShot(0, change)
        designer.edit_row("pcs_table", 0)
        w._refresh()
        table = w.w["pcs_table"]
        self.assertEqual(table.item(0, 0).text(), "测试频率")
        self.assertEqual(table.item(0, 1).text(), "—")
        self.assertEqual(table.item(0, 2).text(), "mHz")
        grip = next(g for g, target in designer.handles.items() if target == ("pcsRun", True))
        before = w.w["pcsRun"].height()
        QTest.mousePress(grip, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
        QTest.mouseMove(grip, QPoint(5, -40))
        QTest.mouseRelease(grip, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
        self.assertLess(w.w["pcsRun"].height(), before)
        designer.save()
        designer.reset()
        w._refresh()
        self.assertEqual(table.item(0, 0).text(), "A相交流输入电压")
        with patch("app.ui.hmi.QMessageBox.question", return_value=QMessageBox.StandardButton.Discard):
            w.settings_page.point_page.edit_mode.click()
        w._refresh()
        self.assertEqual(table.item(0, 0).text(), "测试频率")
        self.assertFalse(grip.isVisible())
        w.close()
        restored = self.make_window()
        restored.show()
        restored._goto(1)
        self.app.processEvents()
        restored._refresh()
        self.assertEqual(restored.w["pcs_table"].item(0, 0).text(), "测试频率")
        self.assertIn("pcsRun", restored.point_views["PCS"].designer.rects)

    def test_bms_and_cms_point_sources(self):
        w = self.window
        w.show()
        w._goto(2)
        bms = w.point_views["BMS"]
        bms.toggle.click()
        w._refresh()
        self.assertEqual(bms.table.item(3, 2).text(), "—")
        w._goto(3)
        cms = w.point_views["CMS"]
        cms.toggle.click()
        w.cms_config = CmsConfig(collecting=True, simulate=False)
        w.cms_data = CmsData(raw=[0] * 4 + [0xFFFF] + [0] * 15)
        w._refresh()
        self.assertEqual(cms.table.item(4, 2).text(), "-1")
        w.cms_data = None
        w._refresh()
        self.assertEqual(cms.table.item(4, 2).text(), "—")

    def test_serial_actions(self):
        w = self.window
        w._goto(8)
        p = w.settings_page
        for name, box in (("CMS", p.cms_box), ("BMS", p.bms_box), ("PCS", p.pcs_box)):
            self.assertEqual([b.text() for b in box.findChildren(QPushButton)],
                             ["恢复默认", "测试连接", "断开连接", f"保存 {name} 配置"])
        self.assertFalse(p.bms_test_btn.isEnabled())
        self.assertFalse(p.bms_disconnect_btn.isEnabled())
        p.bms_port_combo.setCurrentText("COM7")
        p.bms_defaults_btn.click()
        self.assertEqual(p.bms_port_combo.currentText(), BmsConfig().port)
        port = w.cms_config.port
        p.port_combo.setCurrentText("COM8")
        p.disconnect_btn.click()
        self.assertFalse(w.cms_config.collecting)
        self.assertEqual(w.cms_config.port, port)
        self.assertFalse(p.collecting_check.isChecked())

    def test_old_simulation_settings_never_open_a_port(self):
        CmsConfig(port="COM9", simulate=True, collecting=True).save(self.db)
        config = CmsConfig.load(self.db)
        self.assertFalse(config.simulate)
        self.assertFalse(config.collecting)
        self.assertEqual(config.port, "COM9")
        CmsConfig(port="COM9", collecting=True).save(self.db)
        self.assertTrue(CmsConfig.load(self.db).collecting)

    def test_settings_roles_and_write_failure_restore_applied_values(self):
        w = self.window
        p = w.settings_page
        with patch.object(self.db, "set_settings", side_effect=sqlite3.OperationalError("写入失败")):
            p.collecting_check.setChecked(True)
            p.save_btn.click()
            self.assertFalse(w.cms_config.collecting)
            self.assertIn("失败", p.status_label.text())
        with patch("app.ui.hmi.UserManageDialog") as dialog:
            p.manage_btn.click()
            dialog.return_value.exec.assert_called_once()
            for role in ("operator", "viewer"):
                w.current_user = self.db.get_user(role)
                w._apply_permissions()
                for button in (p.bms_save_btn, p.pcs_test_btn, p.test_btn, p.manage_btn, p.pcs_save_btn, p.save_btn):
                    self.assertFalse(button.isEnabled())
                self.assertTrue(p.password_btn.isEnabled())
                p.manage_btn.click()
                w._on_bms_settings_applied(BmsConfig("COM8", 9600))
                self.assertEqual(self.db.get_setting("bms.port"), "")
            dialog.return_value.exec.assert_called_once()

    def test_theme_changes_only_apply_after_successful_save(self):
        w = self.window
        p = w.settings_page
        original = p.theme_combo.currentData()
        other = "light" if original == "dark_blue" else "dark_blue"
        p.theme_combo.setCurrentIndex(p.theme_combo.findData(other))
        p.theme_apply_btn.click()
        self.assertEqual(self.db.get_setting("theme"), other)
        self.assertEqual(current_theme().key, other)
        p.theme_combo.setCurrentIndex(p.theme_combo.findData(original))
        p.theme_apply_btn.click()
        self.assertEqual(p.theme_combo.currentData(), original)
        with patch.object(self.db, "set_setting", side_effect=sqlite3.OperationalError("写入失败")):
            p.theme_combo.setCurrentIndex(p.theme_combo.findData(other))
            p.theme_apply_btn.click()
        self.assertEqual(current_theme().key, original)
        self.assertEqual(p.theme_combo.currentData(), original)
        self.assertIn("主题保存失败", p.status_label.text())

    # 核对每小时的标签与功率格配对，并检查小屏下最后一行仍完整可见。
    def test_plan_chart_selects_and_tracks_table(self):
        w = self.window
        w.resize(1366, 768)
        w.show()
        w._goto(6)
        self.app.processEvents()
        chart = w.strategy_page.plan_chart
        table = w.w["st_plan"]
        for hour in (0, 8, 18, 23):
            point = QPoint(int((hour + 0.5) * chart.width() / 24), chart.height() // 2)
            QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=point)
            self.assertEqual((table.currentRow(), table.currentColumn()), PLAN_HOUR_CELLS[hour])
            self.assertEqual(chart.selection, hour)
        self.assertIn("23:00 – 00:00", w.strategy_page.hour_save.text())
        QTest.mouseDClick(chart, Qt.MouseButton.LeftButton, pos=QPoint(1, 10))
        editor = QApplication.focusWidget()
        assert editor is not None
        QTest.keyClicks(editor, "-12.5")
        QTest.keyClick(editor, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(chart.values[0], -12.5)
        table.setCurrentCell(2, 2)
        self.assertEqual(chart.selection, 10)
        w._apply_theme("light", persist=False)
        self.assertEqual(chart.values[0], -12.5)

    def test_frequency_curve_tracks_draft_and_transfers_probe_only(self):
        from app.ui.strategy_dialog import StrategyDialog
        w = self.window
        before = (w.core.freq_hz, w.core.power_kw, w.core.tick, w.core.p_max_kw)

        def edit(dialog):
            dialog.tabs.setCurrentIndex(1)
            dialog.show()
            self.app.processEvents()
            chart = dialog.curve
            self.assertEqual(chart.power_at(50), 0)
            self.assertEqual(chart.power_at(49.95), 0)
            self.assertAlmostEqual(chart.power_at(49.75), 50)
            self.assertAlmostEqual(chart.power_at(50.25), -50)
            dialog.fields["p_max_kw"].setValue(30)
            self.assertEqual(chart.power_at(49.75), 30)
            dialog.fields["deadband_hz"].setValue(.1)
            dialog.fields["droop_k"].setValue(100)
            self.assertAlmostEqual(chart.power_at(50.25), -15)
            QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=chart.plot_rect().topLeft().toPoint())
            self.assertEqual(dialog.probe.value(), 45)
            self.assertIn("+30.00 kW", dialog.probe_result.text())
            QTest.mouseClick(chart, Qt.MouseButton.LeftButton, pos=chart.plot_rect().topRight().toPoint())
            self.assertEqual(dialog.probe.value(), 55)
            self.assertIn("-30.00 kW", dialog.probe_result.text())
            dialog._preview_frequency()
            self.assertEqual(dialog.tabs.currentIndex(), 3)
            self.assertEqual(dialog.source.currentData(), "frequency")
            self.assertEqual(dialog.hz.value(), dialog.probe.value())
            self.assertIn("限幅", dialog.result.text())
            dialog.reject()
            return QDialog.DialogCode.Rejected

        with patch.object(StrategyDialog, "exec", edit):
            w.strategy_page.edit_parameters()
        self.assertEqual(before, (w.core.freq_hz, w.core.power_kw, w.core.tick, w.core.p_max_kw))

    def test_strategy_dialog_preview_and_cancel_are_isolated(self):
        from app.ui.strategy_dialog import StrategyDialog
        w = self.window
        before = (w.core.plan_kw.copy(), w.core.soc_pct, w.core.power_kw, w.core.tick)

        def edit(dialog):
            dialog.start.setCurrentIndex(8)
            dialog.end.setCurrentIndex(10)
            dialog.power.setText("150")
            self.assertFalse(dialog.apply_button.isEnabled())
            dialog._fill()
            self.assertEqual(dialog.plan[8:11], [150] * 3)
            dialog.tabs.setCurrentIndex(3)
            self.assertIn("限幅", dialog.result.text())
            self.assertIn("+100.00 kW", dialog.result.text())
            dialog.source.setCurrentIndex(1)
            dialog.hz.setValue(50.25)
            self.assertIn("-50.00 kW", dialog.result.text())
            dialog.fields["soc_min_pct"].setValue(50)
            dialog.fields["soc_max_pct"].setValue(50)
            self.assertFalse(dialog.apply_button.isEnabled())
            return QDialog.DialogCode.Rejected

        with patch.object(StrategyDialog, "exec", edit):
            w.strategy_page.edit_parameters()
        self.assertEqual(before, (w.core.plan_kw, w.core.soc_pct, w.core.power_kw, w.core.tick))
        self.assertFalse(self.db.get_setting(STRATEGY_SETTING))

    def test_strategy_dialog_apply_save_and_reload(self):
        from app.ui.strategy_dialog import StrategyDialog
        w = self.window

        def edit(dialog):
            dialog.fields["confirm_cycles"].setValue(7)
            dialog.fields["ramp_kw_per_sec"].setValue(12.5)
            dialog.fields["p_max_kw"].setValue(85)
            dialog.start.setCurrentIndex(23)
            dialog.power.setText("-32.5")
            dialog._fill()
            return QDialog.DialogCode.Accepted

        with patch.object(StrategyDialog, "exec", edit):
            w.ui.st_btn_edit.click()
        self.assertEqual(w.ui.st_pmax.value(), 85)
        self.assertEqual(w.strategy_page.plan_chart.values[23], -32.5)
        self.assertFalse(self.db.get_setting(STRATEGY_SETTING))
        with patch.object(w.strategy_page, "confirm_save", return_value=True):
            w.strategy_page.save(23)
            self.assertEqual(self.make_window().core.confirm_cycles, 3)
            w.strategy_page.save(None)
        core = self.make_window().core
        self.assertEqual((core.confirm_cycles, core.ramp_kw_per_sec, core.plan_kw[23]), (7, 12.5, -32.5))

    def test_save_strategy_choice_separately(self):
        w = self.window
        w._goto(6)
        w.w["st_strategy_plan"].click()
        w.w["st_soc_max"].setValue(88)
        w.w["st_plan"].item(0, 1).setText("13")
        def respond(text):
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, QMessageBox)
            next(b for b in dialog.buttons() if b.text() == text).click()

        button = w.w["st_strategy_save"]
        QTimer.singleShot(0, lambda: respond("取消"))
        button.click()
        self.assertFalse(self.db.get_setting("strategy.choice"))
        self.assertIn("*", button.text())
        QTimer.singleShot(0, lambda: respond("确认保存"))
        button.click()
        self.assertNotIn("*", button.text())
        self.assertFalse(self.db.get_setting(STRATEGY_SETTING))
        w.close()
        restored = self.make_window()
        self.assertTrue(restored.w["st_strategy_plan"].isChecked())
        self.assertEqual(restored.core.soc_max_pct, 95)

    def test_save_selected_hour_excludes_other_changes(self):
        w = self.window
        w._goto(6)
        plan = w.w["st_plan"]
        before = w.core.plan_kw.copy()
        w.w["st_soc_max"].setValue(87)
        plan.item(0, 1).setText("14")
        plan.item(7, 5).setText("13")
        plan.setCurrentCell(7, 4)
        with patch.object(w.strategy_page, "confirm_save", return_value=True):
            w.strategy_page.hour_save.click()
        self.assertIn("*", w.w["st_btn_save"].text())
        w.close()
        restored = self.make_window()
        before[23] = 13
        self.assertEqual(restored.core.plan_kw, before)
        self.assertEqual(restored.core.soc_max_pct, 95)

    def test_parameter_wheel_does_not_change_values(self):
        w = self.window
        w.show()
        w._goto(6)
        for name in ("st_soc_max", "st_soc_min", "st_pmax", "st_dead", "st_droop"):
            spin = w.w[name]
            spin.setFocus()
            before = spin.value()
            for delta in (120, -120):
                event = QWheelEvent(QPointF(5, 5), QPointF(), QPoint(), QPoint(0, delta),
                                    Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                                    Qt.ScrollPhase.ScrollUpdate, False)
                QApplication.sendEvent(spin, event)
                self.assertEqual(spin.value(), before)
        QTest.keyClick(w.w["st_soc_max"], Qt.Key.Key_Up)
        self.assertGreater(w.w["st_soc_max"].value(), 95)

    def test_plan_follows_time_and_all_rows_fit_at_1366x768(self):
        w = self.window
        w.resize(1366, 768)
        w.show()
        w._goto(6)
        self.app.processEvents()
        plan = w.w["st_plan"]
        self.assertLessEqual(w.width(), 1366)
        for hour, (row, col) in enumerate(PLAN_HOUR_CELLS):
            self.assertTrue(plan.item(row, col - 1).text().startswith(f"{hour:02d}:00"))
            self.assertEqual((row, col), (hour % 8, 2 * (hour // 8) + 1))
        self.assertLessEqual(plan.rowViewportPosition(7) + plan.rowHeight(7), plan.viewport().height())

    # 非法编辑回退到上次有效值，切换主题和重建窗口仍保留已保存的计划精度。
    def test_plan_rejects_nonfinite_input_and_preserves_decimals_across_theme_and_restart(self):
        w = self.window
        item = w.w["st_plan"].item(*PLAN_HOUR_CELLS[23])
        item.setText("-12.75")
        for text in ("", "abc", "nan", "Inf", "-Infinity", "1e999"):
            item.setText(text)
            self.assertEqual(w.core.plan_kw[23], -12.75)
            self.assertEqual(item.text(), "-12.75")
        w._apply_theme("light", persist=False)
        self.assertEqual(w.w["st_plan"].item(*PLAN_HOUR_CELLS[23]).text(), "-12.75")
        w.w["st_soc_max"].setValue(89.5)
        w.w["st_dead"].setValue(0.053)
        w.w["st_strategy_plan"].click()
        changes = []

        def review(accept=False):
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, QDialog)
            if accept:
                dialog.accept()
            else:
                dialog.reject()
            table = dialog.findChild(QTableWidget)
            assert table is not None
            for i in range(table.rowCount()):
                changes.append(tuple(item.text() for j in range(3) if (item := table.item(i, j)) is not None))

        QTimer.singleShot(0, review)
        w.w["st_btn_save"].click()
        self.assertIn(("SOC上限(%)", "95", "89.5"), changes)
        self.assertIn(("23:00 – 00:00 (kW)", "-20", "-12.75"), changes)
        self.assertFalse(self.db.get_setting(STRATEGY_SETTING))
        self.assertIn("*", w.w["st_btn_save"].text())
        changes.clear()
        QTimer.singleShot(0, lambda: review(True))
        w.w["st_btn_save"].click()
        w.close()
        restored = self.make_window()
        self.assertEqual(restored.core.plan_kw[23], -12.75)
        self.assertEqual(restored.core.soc_max_pct, 89.5)
        self.assertEqual(restored.w["st_dead"].value(), 0.053)
        # 策略参数可以持久化，手动功率和当前运行模式不应在下一次启动时重放。
        self.assertEqual(restored.core.manual_set_kw, 0)
        self.assertEqual(restored.core.mode, MODE_AUTO)
        self.assertEqual(restored.core.strategy, STRATEGY_FREQ)

    # 故意混合有效上限与无效计划，验证整份配置一起回退并记录提示。
    def test_malformed_saved_settings_are_not_partially_applied(self):
        self.db.set_setting(STRATEGY_SETTING, '{"soc_max_pct": 80, "plan_kw": [NaN]}')
        w = self.make_window()
        self.assertEqual(w.core.soc_max_pct, 95)
        self.assertEqual(len(w.core.plan_kw), 24)
        self.assertTrue(any("无效" in line for line in w.core.events))

    def test_status_uses_pcs_station_when_looking_up_alarms(self):
        w = self.window
        config = PcsConfig(port="COM_TEST", collecting=True, slave_id=3)
        w._on_pcs_settings_applied(config)
        raw = [0] * 67
        raw[22] = 1 << 5
        result = PcsPollResult(PcsData(raw=raw), "", 1, 0, config.port, True, w.pcs_worker.revision)
        w._on_pcs_polled(result)
        w._refresh()
        self.assertIn("PCS 告警 1 条", w.w["status"].toolTip())
        w._on_pcs_settings_applied(PcsConfig(port=config.port, collecting=True, slave_id=4))
        w._on_pcs_polled(result)
        w._refresh()
        self.assertNotIn("PCS 告警", w.w["status"].toolTip())
        self.assertIsNone(w.pcs.data)

    # 覆盖等待、连续超时、恢复、部分故障解除与断开，确保串口和模拟面板互斥。
    def test_real_pcs_status_and_recovery_never_show_simulated_faults(self):
        w = self.window
        config = PcsConfig(port="COM_TEST", collecting=True)
        w._on_pcs_settings_applied(config)
        revision = w.pcs_worker.revision

        # 始终使用首次连接的版本号，断开后再调用即可模拟迟到的旧数据。
        def update(data, error=""):
            w._on_pcs_polled(PcsPollResult(data, error, 2, 1, config.port, True, revision))
            w._refresh()

        w._refresh()
        self.assertIn("等待", w.pcs_monitor.connection.text())
        self.assertFalse(w.w["pcs_fault"].isVisibleTo(w.w["pagePCS"]))
        self.assertTrue(w.w["pcsSet"].isHidden())
        update(None, "超时")
        update(None, "超时")
        w.w["navBtn8"].click()
        self.assertIn("PCS · 超时", w.settings_page.status_label.text())
        popup = w.alarm_popup
        assert popup is not None
        self.assertEqual(popup.unacked_count, 1)
        comm = popup._records[0]
        raw = [2300] + [0] * 66
        raw[22] = (1 << 5) | (1 << 6)
        update(PcsData(raw=raw))
        # 通信恢复与操作员确认是两种独立状态。
        self.assertTrue(comm.cleared)
        self.assertFalse(comm.acked)
        voltage = w.pcs_monitor.main.item(0, 2)
        fault_word = w.pcs_monitor.words.item(5, 1)
        assert voltage is not None and fault_word is not None
        self.assertEqual(voltage.text(), "230.0")
        self.assertEqual(fault_word.text(), "0x0060")
        self.assertEqual(w.pcs_monitor.faults.rowCount(), 2)
        raw[22] = 1 << 6
        update(PcsData(raw=raw))
        self.assertTrue(next(r for r in popup._records if "BIT5" in r.message).cleared)
        self.assertFalse(next(r for r in popup._records if "BIT6" in r.message).cleared)
        w._on_pcs_disconnect_requested()
        update(PcsData(raw=raw))
        self.assertIsNone(w.pcs_data)
        self.assertFalse(w.pcs_monitor.isHidden())
        self.assertTrue(w.w["pcsSet"].isHidden())
        self.assertEqual(w.overview.rows["PCS"][1].text(), "—")

    # 旧采集版本的全零帧不可清除故障，新版本的有效帧应只恢复已消失的位。
    def test_cms_isolator_status(self):
        w = self.window
        w.cms_config = CmsConfig(collecting=True, simulate=False)
        for mask, label in ((0, "投入"), (1 << 9, "切除"), (None, "—")):
            w.cms_data = None if mask is None else CmsData(raw=[5] + [0] * 17 + [mask, 0])
            w._cms_dirty = True
            w._refresh()
            self.assertEqual(w.w["cms_alarm"].item(1, 5).text(), label)

    def test_cms_stale_result_and_independent_bit_recovery(self):
        w = self.window
        config = CmsConfig(port="COM_TEST", simulate=False, collecting=True)
        w._on_cms_settings_applied(config)
        revision = w.cms_worker.revision
        raw = [5, 52] + [0] * 15 + [1, 3, 0]

        # 单独控制原始寄存器和版本号，复现停止再启动时的跨版本回调。
        def submit(words, rev):
            w._on_cms_polled(CmsPollResult(CmsData(raw=words), "", 1, 0, config.port, False, rev))

        submit(raw, revision)
        w._refresh()
        for key in ("cms_warn", "cms_alarm"):
            table = w.w[key]
            self.assertTrue(table.isColumnHidden(0) and table.isColumnHidden(3))
            self.assertEqual(table.item(0, 2).text(), "过压")
            self.assertEqual(table.item(0, 5).text(), "正常")
        assert w.alarm_popup is not None
        self.assertEqual(w.alarm_popup.unacked_count, 4)
        w._on_cms_collect()
        w._on_cms_collect()
        submit([0] * 20, revision)
        self.assertIsNone(w.cms_data)
        self.assertFalse(any(r.cleared for r in w.alarm_popup._records))
        submit([5] + [0] * 17 + [2, 0], w.cms_worker.revision)
        active = [r for r in w.alarm_popup._records if not r.cleared]
        self.assertEqual(len(active), 1)
        self.assertIn("BIT1", active[0].message)

    # 通信异常或寄存器不足时保留原告警，换端口后旧读数应立即清空。
    def test_bad_frames_do_not_report_recovery_or_leave_old_readings(self):
        w = self.window
        w._on_pcs_settings_applied(PcsConfig(port="TEST", collecting=True))
        # 用相同版本注入不同质量的帧，隔离配置切换对校验结果的影响。
        def submit(data):
            w._on_pcs_polled(PcsPollResult(data, "", 1, 0, "TEST", True, w.pcs_worker.revision))
            w._refresh()

        submit(PcsData(raw=[2300] + [0] * 20 + [1] + [0] * 45))
        popup = w.alarm_popup
        assert popup is not None
        alarm = popup._records[0]
        for data in (PcsData(raw=[0] * 67, comm_ok=False), PcsData(raw=[0] * 65)):
            submit(data)
            self.assertFalse(alarm.cleared)
            self.assertIn("通信中断", w.pcs_monitor.connection.text())
        words = [0] * 67
        words[22] = 1 << 12
        submit(PcsData(raw=words))
        self.assertTrue(alarm.cleared)
        fault = w.pcs_monitor.faults.item(0, 0)
        assert fault is not None
        self.assertIn("预留", fault.text())
        w._on_pcs_settings_applied(PcsConfig(port="NEW", collecting=True))
        value = w.pcs_monitor.main.item(0, 2)
        assert value is not None
        self.assertEqual(value.text(), "—")
        self.assertIn("NEW", w.pcs_monitor.connection.text())
        self.assertIn("等待", w.pcs_monitor.connection.text())

    # 试连仅占用目标端口，端口名大小写不同也要识别冲突，其他端口可正常采集。
    def test_probe_only_reserves_its_own_port(self):
        w = self.window
        w._on_pcs_test_requested(PcsConfig(port="COM12", collecting=False))
        self.assertIsNotNone(w._probe_config)
        w._on_cms_settings_applied(CmsConfig(port="com12", simulate=False, collecting=True))
        self.assertFalse(w.cms_config.collecting)
        w._on_cms_settings_applied(CmsConfig(port="COM15", simulate=False, collecting=True))
        self.assertTrue(w.cms_config.collecting)
        self.assertEqual(w.cms_config.port, "COM15")

    # 同一串口被占用时应拒绝保存和试连，内存与数据库仍保留上次有效配置。
    def test_conflicting_serial_ports_are_refused_without_writing_settings(self):
        w = self.window
        w._on_pcs_settings_applied(PcsConfig(collecting=True))
        initial = w.cms_config
        w._on_cms_settings_applied(CmsConfig(port="com3", simulate=False, collecting=True))
        self.assertEqual(w.cms_config, initial)
        self.assertEqual(CmsConfig.load(self.db), initial)
        self.assertIn("不能同时", w.settings_page.status_label.text())
        w._on_cms_test_requested(CmsConfig(simulate=False, collecting=False))
        self.assertIsNone(w._probe_config)
        w._on_cms_settings_applied(CmsConfig(port="COM4", collecting=True))
        self.assertTrue(w.cms_config.collecting)

    # 新记录插到首行后仍应确认原选中的告警，无操作权限时禁止清理。
    def test_selected_alarm_keeps_its_identity_when_a_new_alarm_arrives(self):
        popup = AlarmPopupDialog(max_records=3)
        old = popup.push_alert(LEVEL_ALARM, "EMS", "old")
        popup.table.selectRow(0)
        new = popup.push_alert(LEVEL_ALARM, "EMS", "new")
        popup._on_ack_selected()
        self.assertTrue(old.acked)
        self.assertFalse(new.acked)
        popup.set_can_control(False)
        popup._on_clear_handled()
        self.assertEqual(popup.table.rowCount(), 2)
        popup.deleteLater()

    # 故障集中触发和恢复时，每次变化只刷新一次表格，每一位仍需分别写日志。
    def test_pcs_alarm_burst_refreshes_once_per_frame_and_logs_every_bit(self):
        w = self.window
        w.show()
        self.app.processEvents()
        popup = w.alarm_popup
        assert popup is not None
        refreshes = []
        popup.records_changed.connect(lambda: refreshes.append(popup.table.rowCount()))
        # 重复两次相同报文，确认只在状态发生变化时才发出刷新通知。
        for value in (0xFFFF, 0xFFFF, 0, 0):
            w._update_device_alarms("PCS", "TEST", PcsData(raw=[value] * 67), "")
        self.assertEqual(refreshes, [120, 120])
        self.assertEqual(popup.unacked_count, 120)
        self.assertTrue(all(r.cleared for r in popup._records))
        self.assertEqual(w.alarm_notifications.active_count, w.alarm_notifications.max_visible)
        self.assertEqual(self.db.query_system_logs(source="PCS", level=LEVEL_ALARM)[1], 120)
        self.assertEqual(self.db.query_system_logs(source="PCS", keyword="告警恢复")[1], 120)

    # 同时检查控件禁用状态和直接调用处理函数的结果，避免绕过角色限制。
    def test_viewer_cannot_change_devices_or_truncate_csv(self):
        w = self.window
        w.current_user = self.db.get_user("viewer")
        w._apply_permissions()
        for control in ("st_csv", "cms_btn", "pcs_set", "st_btn_save", "st_strategy_save", "st_sweep", "st_sim_slider"):
            self.assertFalse(w.w[control].isEnabled())
        self.assertFalse((self.path / "ems_data.csv").exists())
        w.w["st_plan"].item(0, 1).setText("10.5")
        self.assertEqual(w.core.plan_kw[0], -50.0)
        w.current_user = self.db.get_user("operator")
        w._apply_permissions()
        self.assertTrue(w.w["cms_btn"].isEnabled())
        self.assertFalse(w.settings_page.collecting_check.isEnabled())
        self.assertFalse(w.settings_page.pcs_test_btn.isEnabled())
        w._on_pcs_settings_applied(PcsConfig(port="COM_TEST", collecting=True))
        self.assertEqual(w.pcs_config, PcsConfig())
        w._on_cms_settings_applied(CmsConfig(simulate=False))
        self.assertFalse(w.cms_config.collecting)

    def test_overview_only_samples_valid_serial_frames(self):
        w = self.window
        chart = w.w["trend_chart"]
        w.resize(1366, 768)
        w.show()
        self.app.processEvents()
        diagram = w.w["wiring_diagram"]
        self.assertTrue(diagram.isVisible())
        self.assertTrue(chart.isVisible())
        self.assertEqual(diagram.grid_value(1, "V"), "—")
        w._on_tick()
        self.assertFalse(chart.data)
        w._on_pcs_settings_applied(PcsConfig(port="COM_TEST", collecting=True))
        revision = w.pcs_worker.revision
        raw = [0] * 67
        raw[6], raw[9] = 123, 501
        w._on_pcs_polled(PcsPollResult(PcsData(raw=raw), "", 1, 0, "COM_TEST", True, revision))
        w._on_tick()
        w._on_tick()
        self.assertEqual(len(chart.data), 1)
        self.assertEqual(diagram.grid_value(10, "Hz"), "50.1 Hz")
        self.assertEqual(w.overview.rows["PCS"][1].text(), "50.1 Hz")
        self.assertEqual(w.overview.rows["PCS"][2].text(), "12.3 kW")
        w._on_pcs_polled(PcsPollResult(None, "超时", 1, 1, "COM_TEST", True, revision))
        w._refresh()
        self.assertEqual(w.overview.rows["PCS"][1].text(), "—")
        self.assertTrue(chart.isVisible())
        self.assertFalse(chart.data)
        self.assertEqual(chart.frequency.text(), "频率  — Hz")
        self.assertEqual(diagram.grid_value(10, "Hz"), "—")

    def test_switch_user_flushes_drafts_and_revokes_control(self):
        w = self.window
        w.w["st_soc_max"].setValue(91)
        login = Mock(user=self.db.get_user("viewer"))
        login.exec.return_value = QDialog.DialogCode.Accepted
        with patch("app.ui.hmi.LoginDialog", return_value=login):
            w._on_switch_user()
        self.assertFalse(w.w["ov_btn_start"].isEnabled())
        self.assertFalse(w.w["st_btn_save"].isEnabled())
        rows, _ = self.db.query_operation_logs(keyword="修改控制参数")
        self.assertEqual([row.username for row in rows], ["admin"])

    # 事件队列满后长度保持不变，界面仍须展示最新 80 条中的新增消息。
    def test_live_log_continues_refreshing_after_capacity(self):
        w = self.window
        for n in range(301):
            w.core.log(str(n))
        w._refresh()
        w.core.log("new entry")
        w._refresh()
        self.assertIn("new entry", w.w["log"].toPlainText())
        self.assertEqual(len(w.core.events), 300)
        self.assertEqual(len(w.w["log"].toPlainText().splitlines()), 80)

    # 注销后取消登录和授权仍需重新登录，原账号的待写入操作不能记到新用户。
    def test_cancelled_logout_prompt_never_restores_previous_operator(self):
        w = self.window
        w.current_user = self.db.get_user("operator")
        w.w["st_soc_max"].setValue(92)
        cancelled = Mock(user=None)
        cancelled.exec.return_value = QDialog.DialogCode.Rejected
        accepted = Mock(user=self.db.get_user("viewer"))
        accepted.exec.return_value = QDialog.DialogCode.Accepted
        with patch("app.ui.hmi.LoginDialog", side_effect=[cancelled, accepted]), \
                patch("app.ui.hmi.AdminAuthDialog", return_value=cancelled):
            w._on_logout()
        assert w.current_user is not None
        self.assertEqual(w.current_user.username, "viewer")
        self.assertFalse(w.w["pcs_set"].isEnabled())
        rows, _ = self.db.query_operation_logs(keyword="修改控制参数")
        self.assertEqual(rows[0].username, "operator")

    # 切换用户后立即关窗也要完成导出，审计记录应归属于发起人。
    def test_shutdown_waits_for_export_and_keeps_initiating_user(self):
        w = self.window
        page = w.log_page
        gate = threading.Event()
        path = self.path / "export.csv"

        # 由主线程放行后才写文件，确保账号切换发生在导出完成之前。
        def export():
            if not gate.wait(2):
                raise TimeoutError
            return self.db.export_system_logs_csv(path)

        page._start_async_export(page.sys_btn_export, "导出系统日志", "系统日志", str(path), export)
        w.current_user = self.db.get_user("operator")
        gate.set()
        w.shutdown()
        self.assertFalse(w.cms_worker.isRunning())
        self.assertFalse(w.pcs_worker.isRunning())
        self.assertFalse(w.timer.isActive())
        self.assertTrue(path.exists())
        rows, _ = self.db.query_operation_logs(keyword="导出系统日志")
        self.assertEqual(rows[0].username, "admin")
        self.assertEqual(rows[0].result, "成功")
        self.app.processEvents()
        self.assertFalse(page._export_workers)

    # 模拟磁盘已满，检查状态栏和日志页的提示，重复关停时只弹出一次错误。
    def test_database_failure_is_visible_and_does_not_interfere_with_shutdown(self):
        w = self.window
        self.db.flush()
        with patch.object(self.db, "_writer_error", sqlite3.OperationalError("模拟磁盘已满")), \
                patch("app.ui.hmi.QMessageBox.critical") as warning:
            w._refresh()
            w._goto(7)
            self.assertIn("写入失败", w.w["status"].toolTip())
            self.assertIn("模拟磁盘已满", w.log_page.lbl_db_info.text())
            w.shutdown()
            w.shutdown()
            warning.assert_called_once()
            self.assertIn("模拟磁盘已满", warning.call_args.args[2])

    def test_only_two_themes_and_legacy_fallback(self):
        from app.ui.theme import get_theme, list_themes

        self.assertEqual([t.key for t in list_themes()], ["dark_blue", "light"])
        self.assertEqual(get_theme("glass_dark").key, "dark_blue")

    def test_repeated_theme_switches_and_window_destruction(self):
        for theme in ("light", "dark_blue", "light", "dark_blue"):
            w = self.make_window(auto_cleanup=False)
            try:
                w.show()
                self.app.processEvents()
                w._apply_theme(theme, persist=False)
                self.app.processEvents()
                self.assertEqual(w.settings_page.theme_combo.currentData(), theme)
            finally:
                self.close_window(w)
