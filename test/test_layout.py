"""布局模型、历史和真实 SQLite 事务，不依赖 Qt。"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.core.layout.binding import BindingSpec, PresentationSpec
from app.core.layout.repository import LayoutRepository
from app.core.layout.schema import DeviceLayoutConfig, TableCell, Tile, WorkspaceLayout
from app.core.layout.session import EditSession
from app.core.point_table import defaults
from app.storage.db import EmsDatabase


class LayoutTests(unittest.TestCase):
    def setUp(self):
        self.session = EditSession(WorkspaceLayout({d: DeviceLayoutConfig() for d in ("PCS", "CMS")}))
        self.session.begin()

    def test_legacy_round_trip(self):
        config = DeviceLayoutConfig.decode(
            '{"panels":{"pcsRun":[0,0,1,1]},"rows":{"pcs_table/0":{"area":"3x","address":2}}}',
            '[{"area":"3x","address":1}]')
        self.assertEqual(config, DeviceLayoutConfig.decode(*config.encode()))
        with self.assertRaises(ValueError):
            DeviceLayoutConfig.decode('{"version":999}', '[]')
        with self.assertRaises(ValueError):
            DeviceLayoutConfig.decode('{}', '[{"area":"3x","address":-1}]')

    def test_history_save_branch_and_device_isolation(self):
        s = self.session
        tile = Tile("3x", 1)
        s.add_widget("PCS", tile)
        tile.x = 99
        self.assertEqual(s.snapshot("PCS").widgets[0].x, 10)
        s.add_widget("CMS", Tile("4x", 1))
        s.commit(["PCS"], lambda batch: self.assertEqual(list(batch.devices), ["PCS"]))
        s.reset_device("PCS")
        s.undo("PCS")
        self.assertEqual(s.pending, ["CMS"])
        s.redo("PCS")
        self.assertTrue(s.dirty("PCS"))
        s.undo("PCS")
        s.set_row_binding("PCS", "pcs_table/0", tile)
        self.assertFalse(s.history("PCS")[1])
        s.discard("PCS")
        self.assertFalse(s.dirty("PCS"))
        self.assertEqual(s.history("PCS"), (False, False))

    def test_alignment_modes_and_mixed_lock(self):
        s = self.session
        a = Tile("3x", 1, x=20, y=40)
        b = Tile("3x", 2, x=500, y=300, width=160, height=60)
        ids = {a.widget_id, b.widget_id}
        s.add_widget("PCS", a)
        s.add_widget("PCS", b)
        for mode, expected in (("left", (20, 20)), ("center_x", (230, 260)), ("right", (440, 500)),
                               ("top", (40, 40)), ("center_y", (155, 170)), ("bottom", (270, 300))):
            with self.subTest(mode=mode):
                s.align("PCS", ids, mode)
                tiles = s.snapshot("PCS").widgets
                attr = "x" if mode in ("left", "right", "center_x") else "y"
                self.assertEqual(tuple(getattr(t, attr) for t in tiles), expected)
                s.undo("PCS")
        s.set_locked("PCS", {a.widget_id}, True)
        before = s.snapshot("PCS")
        s.align("PCS", ids, "top")
        s.remove_widgets("PCS", ids)
        self.assertEqual(s.snapshot("PCS"), before)
        with self.assertRaises(ValueError):
            DeviceLayoutConfig.decode("{}", '[{"area":"3x","address":1,"locked":1}]')

    def test_status_binding_round_trip_invalid_point_and_bit(self):
        from app.core.layout.status import StatusChannel, StatusRow
        row = StatusRow.default("bms_fault/1")
        row.channels[1] = StatusChannel("4x", 77, 15, "关", "开")
        config = DeviceLayoutConfig(statuses={"bms_fault/1": row})
        self.assertEqual(DeviceLayoutConfig.decode(*config.encode()), config)
        self.assertEqual(len(list(config.invalid_bindings({}))), 1)
        ch = row.channels[1]
        key = ("4x", 77)
        self.assertEqual(ch.read("bms_fault/1", {}, {key: 1}, {})[0], "绑定失效")
        sources = {key: (defaults("BMS")[0], [])}
        self.assertEqual(ch.read("bms_fault/1", sources, {key: 1}, {})[0], "绑定失效")
        sources[key] = (defaults("PCS")[0], [])
        self.assertEqual(ch.read("bms_fault/1", sources, {key: -32768}, {})[0], "开")
        self.assertEqual(ch.read("bms_fault/1", sources, {}, {})[0], "—")
        ch.bit = 16
        with self.assertRaises(ValueError):
            config.encode()

    def test_history_limit_and_noop(self):
        s = self.session
        for n in range(35):
            s.set_row_binding("PCS", "pcs_table/0", Tile("3x", n))
        s.apply("PCS", s.snapshot("PCS"))
        for _ in range(35):
            s.undo("PCS")
        self.assertEqual(s.snapshot("PCS").row_bindings["pcs_table/0"].address, 4)

    def test_invalid_binding_is_distinct_from_missing_sample(self):
        point = defaults("PCS")[0]
        sources = {point.key: (point, [])}
        value = BindingSpec(*point.key).evaluate(sources, {}, PresentationSpec())
        self.assertTrue(value.valid)
        self.assertEqual(value.text, "—")
        table = Tile("3x", 1, kind="table", columns=["状态"],
                     rows=[[TableCell(static=False, address=999)], [TableCell()]])
        config = DeviceLayoutConfig(row_bindings={"pcs_table/0": Tile("3x", 777)},
                                    widgets=[table, Tile("3x", 888), Tile("3x", 0, static=True)])
        self.assertEqual(len(list(config.invalid_bindings(sources))), 3)

    def test_failure_on_second_device_rolls_back_and_keeps_history(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ems.db"
            db = EmsDatabase(path)
            try:
                repo = LayoutRepository(db)
                s = self.session
                for device in ("PCS", "CMS"):
                    s.add_widget(device, Tile("3x", 1))
                with sqlite3.connect(path) as conn:
                    conn.execute("""CREATE TRIGGER fail_dashboard BEFORE INSERT ON settings
                                  WHEN NEW.key = 'points.CMS.dashboard'
                                  BEGIN SELECT RAISE(ABORT, 'fail'); END""")
                conn.close()
                with self.assertRaises(sqlite3.IntegrityError):
                    s.commit(s.pending, repo.save)
                self.assertEqual(s.pending, ["PCS", "CMS"])
                self.assertTrue(s.history("PCS")[0])
                for device in s.pending:
                    for suffix in ("layout", "dashboard"):
                        self.assertEqual(db.get_setting(f"points.{device}.{suffix}"), "")
            finally:
                db.close()
