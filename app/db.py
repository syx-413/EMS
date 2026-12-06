# -*- coding: utf-8 -*-
"""SQLite 数据存储模块：用户认证、系统/告警日志、操作审计日志。

数据库默认保存在 data/ems.db，使用 Python 标准库 sqlite3（无需额外依赖）。
采用 WAL 日志模式与线程锁，保证界面与后台采集线程并发访问安全。
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import queue
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

ROLE_ADMIN = "admin"
ROLE_OPERATOR = "operator"
ROLE_VIEWER = "viewer"

ROLE_LABELS = {
    ROLE_ADMIN: "管理员",
    ROLE_OPERATOR: "操作员",
    ROLE_VIEWER: "值班员(只读)",
}

ALL_ROLES = (ROLE_ADMIN, ROLE_OPERATOR, ROLE_VIEWER)

LEVEL_INFO = "INFO"
LEVEL_WARN = "WARN"
LEVEL_ALARM = "ALARM"
LEVEL_ERROR = "ERROR"

PBKDF2_ITERATIONS = 120_000


def now_str(ts: float | None = None) -> str:
    """格式化本地时间为 YYYY-MM-DD HH:MM:SS。"""
    return time.strftime(
        "%Y-%m-%d %H:%M:%S", time.localtime(ts if ts is not None else time.time())
    )


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """使用 PBKDF2-HMAC-SHA256 计算密码哈希，返回 (hex_hash, salt)。"""
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    )
    return dk.hex(), salt


def verify_password(password: str, expected_hash: str, salt: str) -> bool:
    actual_hash, _ = hash_password(password, salt)
    return hmac.compare_digest(actual_hash, expected_hash)


@dataclass
class User:
    id: int
    username: str
    display_name: str
    role: str
    enabled: bool = True
    created_at: str = ""
    last_login_at: str = ""

    @property
    def role_label(self) -> str:
        return ROLE_LABELS.get(self.role, self.role)

    @property
    def can_control(self) -> bool:
        return self.role in (ROLE_ADMIN, ROLE_OPERATOR)

    @property
    def is_admin(self) -> bool:
        return self.role == ROLE_ADMIN


@dataclass
class SystemLog:
    id: int
    ts: str
    level: str
    source: str
    message: str


@dataclass
class OperationLog:
    id: int
    ts: str
    username: str
    role: str
    module: str
    action: str
    target: str
    detail: str
    result: str


class EmsDatabase:
    """EMS SQLite 存储管理器。

    默认启用异步批量写入（async_write=True）：
    - add_system_log / add_operation_log 仅将日志放入内存队列即返回，不阻塞 Qt 主线程；
    - 后台写入线程批量合并事务提交到 SQLite（WAL 模式）；
    - 查询、统计、导出、清空与关闭前会自动 flush 队列，保证读取实时一致且退出零丢失。
    """

    def __init__(
        self,
        db_path: str | Path,
        async_write: bool = True,
        batch_size: int = 64,
    ):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._async_write = bool(async_write)
        self._batch_size = max(1, int(batch_size))
        self._closed = False
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.db_path),
            check_same_thread=False,
            timeout=10.0,
        )
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        self._seed_default_users()

        self._write_queue: Optional[queue.Queue] = None
        self._writer_thread: Optional[threading.Thread] = None
        if self._async_write:
            self._write_queue = queue.Queue()
            self._writer_thread = threading.Thread(
                target=self._writer_loop,
                name="ems-sqlite-writer",
                daemon=True,
            )
            self._writer_thread.start()

    @property
    def async_write(self) -> bool:
        return self._async_write

    @property
    def pending_writes(self) -> int:
        if self._write_queue is None:
            return 0
        return self._write_queue.qsize()

    def _commit_batch(self, batch: list[tuple]) -> None:
        if not batch:
            return
        with self._lock:
            if self._closed:
                return
            sys_rows = [item[1:] for item in batch if item[0] == "sys"]
            op_rows = [item[1:] for item in batch if item[0] == "op"]
            if sys_rows:
                self._conn.executemany(
                    "INSERT INTO system_logs (ts, level, source, message) VALUES (?, ?, ?, ?)",
                    sys_rows,
                )
            if op_rows:
                self._conn.executemany(
                    """
                    INSERT INTO operation_logs
                        (ts, username, role, module, action, target, detail, result)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    op_rows,
                )
            self._conn.commit()

    def _writer_loop(self) -> None:
        assert self._write_queue is not None
        q = self._write_queue
        while True:
            item = q.get()
            batch: list[tuple] = []
            flush_events: list[threading.Event] = []
            stop_events: list[threading.Event] = []

            def _dispatch(entry: tuple) -> None:
                kind = entry[0]
                if kind == "flush":
                    flush_events.append(entry[1])
                elif kind == "stop":
                    stop_events.append(entry[1])
                else:
                    batch.append(entry)

            _dispatch(item)
            # 顺带拉取队列中已就绪的记录，合并为单事务批量写入
            while len(batch) < self._batch_size:
                try:
                    nxt = q.get_nowait()
                except queue.Empty:
                    break
                _dispatch(nxt)
                if stop_events:
                    # 收到停止信号后尽量排空队列，避免丢失日志
                    while True:
                        try:
                            rem = q.get_nowait()
                        except queue.Empty:
                            break
                        _dispatch(rem)
                    break

            try:
                self._commit_batch(batch)
            finally:
                for ev in flush_events:
                    ev.set()
                for ev in stop_events:
                    ev.set()

            if stop_events:
                break

    def flush(self, timeout: float = 5.0) -> bool:
        """等待后台异步队列中的日志全部落盘。"""
        if not self._async_write or self._write_queue is None:
            return True
        if self._writer_thread is None or not self._writer_thread.is_alive():
            return True
        ev = threading.Event()
        self._write_queue.put(("flush", ev))
        return ev.wait(timeout=timeout)

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")

            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id            INTEGER PRIMARY KEY AUTOINCREMENT,
                    username      TEXT    NOT NULL UNIQUE,
                    display_name  TEXT    NOT NULL,
                    role          TEXT    NOT NULL DEFAULT 'viewer',
                    password_hash TEXT    NOT NULL,
                    salt          TEXT    NOT NULL,
                    enabled       INTEGER NOT NULL DEFAULT 1,
                    created_at    TEXT    NOT NULL,
                    last_login_at TEXT    NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS system_logs (
                    id      INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts      TEXT NOT NULL,
                    level   TEXT NOT NULL DEFAULT 'INFO',
                    source  TEXT NOT NULL DEFAULT 'EMS',
                    message TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sys_logs_ts     ON system_logs(ts DESC);
                CREATE INDEX IF NOT EXISTS idx_sys_logs_level  ON system_logs(level);
                CREATE INDEX IF NOT EXISTS idx_sys_logs_source ON system_logs(source);

                CREATE TABLE IF NOT EXISTS operation_logs (
                    id       INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts       TEXT NOT NULL,
                    username TEXT NOT NULL,
                    role     TEXT NOT NULL,
                    module   TEXT NOT NULL,
                    action   TEXT NOT NULL,
                    target   TEXT NOT NULL DEFAULT '',
                    detail   TEXT NOT NULL DEFAULT '',
                    result   TEXT NOT NULL DEFAULT '成功'
                );
                CREATE INDEX IF NOT EXISTS idx_op_logs_ts     ON operation_logs(ts DESC);
                CREATE INDEX IF NOT EXISTS idx_op_logs_user   ON operation_logs(username);
                CREATE INDEX IF NOT EXISTS idx_op_logs_module ON operation_logs(module);

                CREATE TABLE IF NOT EXISTS settings (
                    key        TEXT PRIMARY KEY,
                    value      TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def _seed_default_users(self) -> None:
        """首次建库时初始化默认账号。"""
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
            if row["cnt"] > 0:
                return
            defaults = [
                ("admin", "系统管理员", ROLE_ADMIN, "admin123"),
                ("operator", "运维操作员", ROLE_OPERATOR, "123456"),
                ("viewer", "监控值班员", ROLE_VIEWER, "123456"),
            ]
            created = now_str()
            for username, display_name, role, pwd in defaults:
                pwd_hash, salt = hash_password(pwd)
                self._conn.execute(
                    """
                    INSERT INTO users (username, display_name, role, password_hash, salt, enabled, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                    """,
                    (username, display_name, role, pwd_hash, salt, created),
                )
            self._conn.commit()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if (
            self._async_write
            and self._write_queue is not None
            and self._writer_thread is not None
            and self._writer_thread.is_alive()
        ):
            ev = threading.Event()
            self._write_queue.put(("stop", ev))
            ev.wait(timeout=5.0)
            self._writer_thread.join(timeout=2.0)
        with self._lock:
            self._conn.close()

    # ==================== 系统配置项（主题等持久化） ====================
    def get_setting(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, str(value), now_str()),
            )
            self._conn.commit()

    # ==================== 用户管理与认证 ====================
    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> User:
        return User(
            id=int(row["id"]),
            username=row["username"],
            display_name=row["display_name"],
            role=row["role"],
            enabled=bool(row["enabled"]),
            created_at=row["created_at"],
            last_login_at=row["last_login_at"],
        )

    def authenticate(self, username: str, password: str) -> tuple[Optional[User], str]:
        """校验用户名与密码，成功返回 (User, '')，失败返回 (None, 原因)。"""
        uname = (username or "").strip()
        if not uname or not password:
            return None, "请输入用户名和密码"
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE username = ?", (uname,)
            ).fetchone()
            if row is None:
                return None, "用户名或密码错误"
            if not row["enabled"]:
                return None, "该账号已被禁用，请联系管理员"
            if not verify_password(password, row["password_hash"], row["salt"]):
                return None, "用户名或密码错误"
            login_ts = now_str()
            self._conn.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?",
                (login_ts, row["id"]),
            )
            self._conn.commit()
            user = self._row_to_user(row)
            user.last_login_at = login_ts
            return user, ""

    def verify_admin_password(
        self, password: str, username: str = ""
    ) -> tuple[Optional[User], str]:
        """校验管理员授权密码（不修改 last_login_at），用于非管理员退出等高权限二次确认。"""
        if not password:
            return None, "请输入管理员退出密码"
        uname = (username or "").strip()
        with self._lock:
            if uname:
                row = self._conn.execute(
                    "SELECT * FROM users WHERE username = ?", (uname,)
                ).fetchone()
                if row is None or not verify_password(
                    password, row["password_hash"], row["salt"]
                ):
                    return None, "管理员账号或密码错误"
                if not row["enabled"]:
                    return None, "该管理员账号已被禁用"
                if row["role"] != ROLE_ADMIN:
                    return None, "该账号不是管理员，无法授权退出"
                return self._row_to_user(row), ""
            rows = self._conn.execute(
                "SELECT * FROM users WHERE role = ? AND enabled = 1", (ROLE_ADMIN,)
            ).fetchall()
            for row in rows:
                if verify_password(password, row["password_hash"], row["salt"]):
                    return self._row_to_user(row), ""
            return None, "管理员密码错误"

    def list_users(self) -> list[User]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
            return [self._row_to_user(r) for r in rows]

    def get_user(self, username: str) -> Optional[User]:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            return self._row_to_user(row) if row else None

    def _active_admin_count(self, exclude_username: str | None = None) -> int:
        if exclude_username:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE role = ? AND enabled = 1 AND username != ?",
                (ROLE_ADMIN, exclude_username),
            ).fetchone()
        else:
            row = self._conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE role = ? AND enabled = 1",
                (ROLE_ADMIN,),
            ).fetchone()
        return int(row["cnt"])

    def create_user(
        self,
        username: str,
        display_name: str,
        role: str,
        password: str,
        enabled: bool = True,
    ) -> tuple[bool, str]:
        uname = (username or "").strip()
        dname = (display_name or "").strip() or uname
        if not uname:
            return False, "用户名不能为空"
        if len(uname) > 32 or any(ch.isspace() for ch in uname):
            return False, "用户名不能包含空白且长度不超过 32 位"
        if role not in ALL_ROLES:
            return False, f"无效的角色：{role}"
        if len(password or "") < 6:
            return False, "密码长度至少 6 位"

        pwd_hash, salt = hash_password(password)
        with self._lock:
            try:
                self._conn.execute(
                    """
                    INSERT INTO users (username, display_name, role, password_hash, salt, enabled, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        uname,
                        dname,
                        role,
                        pwd_hash,
                        salt,
                        1 if enabled else 0,
                        now_str(),
                    ),
                )
                self._conn.commit()
                return True, ""
            except sqlite3.IntegrityError:
                return False, f"用户名 '{uname}' 已存在"

    def update_user(
        self,
        username: str,
        display_name: str,
        role: str,
        enabled: bool,
        operator_username: str = "",
    ) -> tuple[bool, str]:
        dname = (display_name or "").strip() or username
        if role not in ALL_ROLES:
            return False, f"无效的角色：{role}"
        if operator_username and username == operator_username and not enabled:
            return False, "不能禁用当前已登录的账号"
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            if row is None:
                return False, "用户不存在"
            # 防止把最后一个启用状态的管理员降权或禁用
            was_active_admin = row["role"] == ROLE_ADMIN and bool(row["enabled"])
            will_be_active_admin = role == ROLE_ADMIN and bool(enabled)
            if was_active_admin and not will_be_active_admin:
                if self._active_admin_count(exclude_username=username) == 0:
                    return False, "系统至少需要保留一个启用的管理员账号"
            self._conn.execute(
                "UPDATE users SET display_name = ?, role = ?, enabled = ? WHERE username = ?",
                (dname, role, 1 if enabled else 0, username),
            )
            self._conn.commit()
            return True, ""

    def reset_password(self, username: str, new_password: str) -> tuple[bool, str]:
        if len(new_password or "") < 6:
            return False, "新密码长度至少 6 位"
        pwd_hash, salt = hash_password(new_password)
        with self._lock:
            cur = self._conn.execute(
                "UPDATE users SET password_hash = ?, salt = ? WHERE username = ?",
                (pwd_hash, salt, username),
            )
            self._conn.commit()
            if cur.rowcount == 0:
                return False, "用户不存在"
            return True, ""

    def change_password(
        self, username: str, old_password: str, new_password: str
    ) -> tuple[bool, str]:
        if len(new_password or "") < 6:
            return False, "新密码长度至少 6 位"
        if old_password == new_password:
            return False, "新密码不能与原密码相同"
        with self._lock:
            row = self._conn.execute(
                "SELECT password_hash, salt FROM users WHERE username = ?",
                (username,),
            ).fetchone()
            if row is None:
                return False, "用户不存在"
            if not verify_password(old_password, row["password_hash"], row["salt"]):
                return False, "原密码不正确"
            pwd_hash, salt = hash_password(new_password)
            self._conn.execute(
                "UPDATE users SET password_hash = ?, salt = ? WHERE username = ?",
                (pwd_hash, salt, username),
            )
            self._conn.commit()
            return True, ""

    def delete_user(
        self, username: str, operator_username: str = ""
    ) -> tuple[bool, str]:
        if username == operator_username:
            return False, "不能删除当前已登录的账号"
        with self._lock:
            row = self._conn.execute(
                "SELECT role, enabled FROM users WHERE username = ?", (username,)
            ).fetchone()
            if row is None:
                return False, "用户不存在"
            if row["role"] == ROLE_ADMIN and bool(row["enabled"]):
                if self._active_admin_count(exclude_username=username) == 0:
                    return False, "系统至少需要保留一个启用的管理员账号"
            self._conn.execute("DELETE FROM users WHERE username = ?", (username,))
            self._conn.commit()
            return True, ""

    # ==================== 系统/告警日志 ====================
    def add_system_log(
        self,
        message: str,
        level: str = LEVEL_INFO,
        source: str = "EMS",
        ts: str | None = None,
    ) -> int:
        ts_val = ts or now_str()
        if self._async_write and self._write_queue is not None and not self._closed:
            self._write_queue.put(("sys", ts_val, level, source, str(message)))
            return 0
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO system_logs (ts, level, source, message) VALUES (?, ?, ?, ?)",
                (ts_val, level, source, str(message)),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)

    def query_system_logs(
        self,
        start_ts: str = "",
        end_ts: str = "",
        level: str = "",
        source: str = "",
        keyword: str = "",
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[SystemLog], int]:
        self.flush()
        where: list[str] = []
        params: list[object] = []
        if start_ts:
            where.append("ts >= ?")
            params.append(start_ts)
        if end_ts:
            where.append("ts <= ?")
            params.append(end_ts)
        if level:
            where.append("level = ?")
            params.append(level)
        if source:
            where.append("source = ?")
            params.append(source)
        if keyword:
            where.append("(message LIKE ? OR source LIKE ?)")
            kw = f"%{keyword}%"
            params.extend([kw, kw])

        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            total = int(
                self._conn.execute(
                    f"SELECT COUNT(*) AS cnt FROM system_logs{where_sql}", params
                ).fetchone()["cnt"]
            )
            rows = self._conn.execute(
                f"SELECT id, ts, level, source, message FROM system_logs{where_sql} "
                f"ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, int(limit), int(offset)],
            ).fetchall()
            items = [
                SystemLog(
                    id=int(r["id"]),
                    ts=r["ts"],
                    level=r["level"],
                    source=r["source"],
                    message=r["message"],
                )
                for r in rows
            ]
            return items, total

    def clear_system_logs(self) -> int:
        self.flush()
        with self._lock:
            cur = self._conn.execute("DELETE FROM system_logs")
            self._conn.commit()
            return int(cur.rowcount)

    # ==================== 操作日志 ====================
    def add_operation_log(
        self,
        username: str,
        role: str,
        module: str,
        action: str,
        target: str = "",
        detail: str = "",
        result: str = "成功",
        ts: str | None = None,
    ) -> int:
        ts_val = ts or now_str()
        row = (
            ts_val,
            username or "未登录",
            role or "-",
            module,
            action,
            target,
            detail,
            result,
        )
        if self._async_write and self._write_queue is not None and not self._closed:
            self._write_queue.put(("op", *row))
            return 0
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO operation_logs
                    (ts, username, role, module, action, target, detail, result)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                row,
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)

    def query_operation_logs(
        self,
        start_ts: str = "",
        end_ts: str = "",
        username: str = "",
        module: str = "",
        result: str = "",
        keyword: str = "",
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[OperationLog], int]:
        self.flush()
        where: list[str] = []
        params: list[object] = []
        if start_ts:
            where.append("ts >= ?")
            params.append(start_ts)
        if end_ts:
            where.append("ts <= ?")
            params.append(end_ts)
        if username:
            where.append("username = ?")
            params.append(username)
        if module:
            where.append("module = ?")
            params.append(module)
        if result:
            where.append("result = ?")
            params.append(result)
        if keyword:
            where.append(
                "(action LIKE ? OR target LIKE ? OR detail LIKE ? OR username LIKE ?)"
            )
            kw = f"%{keyword}%"
            params.extend([kw, kw, kw, kw])

        where_sql = (" WHERE " + " AND ".join(where)) if where else ""
        with self._lock:
            total = int(
                self._conn.execute(
                    f"SELECT COUNT(*) AS cnt FROM operation_logs{where_sql}", params
                ).fetchone()["cnt"]
            )
            rows = self._conn.execute(
                f"SELECT id, ts, username, role, module, action, target, detail, result "
                f"FROM operation_logs{where_sql} ORDER BY id DESC LIMIT ? OFFSET ?",
                [*params, int(limit), int(offset)],
            ).fetchall()
            items = [
                OperationLog(
                    id=int(r["id"]),
                    ts=r["ts"],
                    username=r["username"],
                    role=r["role"],
                    module=r["module"],
                    action=r["action"],
                    target=r["target"],
                    detail=r["detail"],
                    result=r["result"],
                )
                for r in rows
            ]
            return items, total

    def clear_operation_logs(self) -> int:
        self.flush()
        with self._lock:
            cur = self._conn.execute("DELETE FROM operation_logs")
            self._conn.commit()
            return int(cur.rowcount)

    def list_distinct_op_users(self) -> list[str]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT username FROM operation_logs ORDER BY username ASC"
            ).fetchall()
            return [r["username"] for r in rows]

    def list_distinct_op_modules(self) -> list[str]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT module FROM operation_logs ORDER BY module ASC"
            ).fetchall()
            return [r["module"] for r in rows]

    def list_distinct_sys_sources(self) -> list[str]:
        self.flush()
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT source FROM system_logs ORDER BY source ASC"
            ).fetchall()
            return [r["source"] for r in rows]

    # ==================== 统计与导出 ====================
    def get_stats(self) -> dict[str, int]:
        self.flush()
        with self._lock:
            sys_cnt = int(
                self._conn.execute(
                    "SELECT COUNT(*) AS cnt FROM system_logs"
                ).fetchone()["cnt"]
            )
            op_cnt = int(
                self._conn.execute(
                    "SELECT COUNT(*) AS cnt FROM operation_logs"
                ).fetchone()["cnt"]
            )
            usr_cnt = int(
                self._conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()[
                    "cnt"
                ]
            )
        size_bytes = self.db_path.stat().st_size if self.db_path.exists() else 0
        return {
            "system_logs": sys_cnt,
            "operation_logs": op_cnt,
            "users": usr_cnt,
            "db_size_bytes": size_bytes,
        }

    def export_operation_logs_csv(
        self,
        filepath: str | Path,
        start_ts: str = "",
        end_ts: str = "",
        username: str = "",
        module: str = "",
        result: str = "",
        keyword: str = "",
    ) -> int:
        rows, _ = self.query_operation_logs(
            start_ts=start_ts,
            end_ts=end_ts,
            username=username,
            module=module,
            result=result,
            keyword=keyword,
            limit=100_000,
            offset=0,
        )
        return self._write_csv(
            filepath,
            ["ID", "时间", "用户名", "角色", "模块", "操作", "对象", "详情", "结果"],
            (
                [
                    r.id,
                    r.ts,
                    r.username,
                    ROLE_LABELS.get(r.role, r.role),
                    r.module,
                    r.action,
                    r.target,
                    r.detail,
                    r.result,
                ]
                for r in rows
            ),
        )

    def export_system_logs_csv(
        self,
        filepath: str | Path,
        start_ts: str = "",
        end_ts: str = "",
        level: str = "",
        source: str = "",
        keyword: str = "",
    ) -> int:
        rows, _ = self.query_system_logs(
            start_ts=start_ts,
            end_ts=end_ts,
            level=level,
            source=source,
            keyword=keyword,
            limit=100_000,
            offset=0,
        )
        return self._write_csv(
            filepath,
            ["ID", "时间", "级别", "来源", "内容"],
            ([r.id, r.ts, r.level, r.source, r.message] for r in rows),
        )

    @staticmethod
    def _write_csv(
        filepath: str | Path, headers: list[str], rows: Iterable[list[object]]
    ) -> int:
        count = 0
        path = Path(filepath)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for row in rows:
                writer.writerow(row)
                count += 1
        return count
