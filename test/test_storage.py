"""存储层回归测试。故障注入和清空操作仅针对临时数据库。"""

import csv
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.storage.db import EmsDatabase


# 在隔离的 SQLite 文件上验证日志队列、事务和 CSV 导出行为。
class StorageTests(unittest.TestCase):
    # 使用较小的批量阈值，让少量数据也能跨越多个写入批次。
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "ems.db"
        self.db = EmsDatabase(self.path, batch_size=7)
        self.addCleanup(self.db.close)

    # 写满多个批次后立刻连续关闭两次，另开连接核对两类日志的数量与顺序。
    def test_immediate_close_persists_both_queues_across_batches(self):
        for n in range(1000):
            self.db.add_system_log(str(n))
            self.db.add_operation_log("test", "operator", "test", str(n))
        self.db.close()
        self.db.close()
        conn = sqlite3.connect(self.path)
        self.addCleanup(conn.close)
        for column, table in (("message", "system_logs"), ("action", "operation_logs")):
            rows = conn.execute(f"SELECT {column} FROM {table} ORDER BY id").fetchall()
            self.assertEqual(rows, [(str(n),) for n in range(1000)])

    # 关闭与提交并发时，已被接口接受的日志必须全部落库。
    def test_concurrent_close_does_not_skip_accepted_log_entries(self):
        accepted = []
        started = threading.Event()

        # 仅在提交成功后记入预期集合，关闭后被明确拒绝的记录不计入。
        def write_logs():
            for n in range(2000):
                try:
                    self.db.add_system_log(str(n))
                except sqlite3.ProgrammingError:
                    break
                accepted.append(str(n))
                started.set()

        writer = threading.Thread(target=write_logs)
        writer.start()
        # 至少接受一条日志后再关闭，防止写线程还没开始就得到空集合相等的结果。
        self.assertTrue(started.wait(2))
        self.db.close()
        writer.join(2)
        self.assertFalse(writer.is_alive())
        conn = sqlite3.connect(self.path)
        self.addCleanup(conn.close)
        rows = conn.execute("SELECT message FROM system_logs ORDER BY id")
        self.assertEqual([row[0] for row in rows], accepted)

    # 显式刷新后两种日志均可查，清空时还要包含尚在写入队列中的新记录。
    def test_flush_and_query_see_all_pending_logs(self):
        self.db.add_system_log("hello")
        self.db.add_operation_log("test", "operator", "test", "save")
        self.assertTrue(self.db.flush())
        self.assertEqual(self.db.query_system_logs()[1], 1)
        self.assertEqual(self.db.query_operation_logs()[1], 1)
        self.db.add_system_log("world")
        self.assertEqual(self.db.clear_system_logs(), 2)
        self.assertEqual(self.db.query_system_logs()[1], 0)

    # 单批失败应持续可见，后续数据仍能写入和查询，清空或关闭时要报告错误。
    def test_failed_log_batch_is_reported_and_does_not_break_later_writes_or_reads(self):
        self.db.add_system_log("before")
        self.assertTrue(self.db.flush())
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                # 触发器只拒绝特定消息，无需真的占满磁盘即可稳定复现一次事务失败。
                "CREATE TRIGGER fail_log BEFORE INSERT ON system_logs WHEN NEW.message='bad' "
                "BEGIN SELECT RAISE(ABORT, 'forced'); END"
            )
        self.db.add_system_log("bad")
        with self.assertRaisesRegex(sqlite3.DatabaseError, "forced"):
            self.db.flush()
        self.assertIn("forced", self.db.write_error)
        self.db.add_system_log("after")
        rows, count = self.db.query_system_logs()
        self.assertEqual(count, 2)
        self.assertEqual([row.message for row in rows], ["after", "before"])
        self.assertEqual(self.db.get_stats()["system_logs"], 2)
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.clear_system_logs()
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.close()

    # 使用 100001 条匹配记录检查历史截断边界，同时验证来源筛选和倒序输出。
    def test_full_export_exceeds_100000_and_respects_filter(self):
        path = self.path.with_suffix(".csv")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            # 直接批量准备测试数据，避免把异步队列的处理速度混入导出测试。
            conn.executemany(
                "INSERT INTO system_logs (ts, level, source, message) VALUES (?, ?, ?, ?)",
                (("2026-12-13 01:00:00", "INFO", "PCS", str(i)) for i in range(100001)),
            )
        self.db.add_system_log("unrelated", source="CMS")
        self.assertEqual(self.db.export_system_logs_csv(path, source="PCS"), 100001)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.reader(stream)
            self.assertEqual(next(rows)[0], "ID")
            self.assertEqual(next(rows)[-1], "100000")
            self.assertEqual(sum(1 for _ in rows), 100000)

    # 按账号和关键字筛选后核对中文角色名，含逗号和换行的字段应能完整读回。
    def test_operation_export_uses_same_filters_and_unicode_as_the_table(self):
        path = self.path.with_suffix(".csv")
        self.db.add_operation_log("test", "operator", "操作", "保存", detail="一,二\n三")
        self.db.add_operation_log("other", "admin", "操作", "保存")
        self.assertEqual(self.db.export_operation_logs_csv(path, username="test", keyword="保存"), 1)
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        self.assertEqual(rows[1][2:4], ["test", "操作员"])
        self.assertEqual(rows[1][7], "一,二\n三")

    # 模拟替换目标文件失败，旧文件内容必须保留，同时拒绝把数据库本身作为输出路径。
    def test_failed_export_preserves_old_csv_and_database(self):
        path = self.path.with_suffix(".csv")
        path.write_text("old", encoding="utf-8")
        with patch("app.storage.db.os.replace", side_effect=OSError("模拟写入错误")):
            with self.assertRaises(OSError):
                self.db.export_system_logs_csv(path)
        self.assertEqual(path.read_text(encoding="utf-8"), "old")
        with self.assertRaises(ValueError):
            self.db.export_system_logs_csv(self.path)

    # 第二个配置项写入失败时，第一个配置项也必须回滚，避免产生混合版本。
    def test_settings_change_is_atomic(self):
        self.db.set_setting("cms.port", "before")
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(
                "CREATE TRIGGER fail_setting BEFORE INSERT ON settings WHEN NEW.key = 'cms.timeout_s' "
                "BEGIN SELECT RAISE(ABORT, 'forced'); END"
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.set_settings({"cms.port": "after", "cms.timeout_s": "1.0"})
        self.assertEqual(self.db.get_setting("cms.port"), "before")
