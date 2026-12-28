# -*- coding: utf-8 -*-
"""SQLite 数据存储模块：用户认证、系统/告警日志、操作审计日志。

数据库默认保存在 data/ems.db，使用 Python 标准库 sqlite3（无需额外依赖）。
采用 WAL 日志模式与线程锁，保证界面与后台采集线程并发访问安全。
"""

from __future__ import annotations

import csv
import os
import tempfile
from contextlib import closing
import hashlib
import hmac
import queue
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Iterator, Optional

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

# 当前用户表没有逐条保存迭代次数。调整该值前要设计旧密码的验证与迁移方式。
PBKDF2_ITERATIONS = 120_000


def now_str(ts: float | None = None) -> str:
    """格式化本地时间为 YYYY-MM-DD HH:MM:SS。"""
    # 时间筛选按文本比较，写入和查询必须使用同一时区及固定宽度的日期格式。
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
    """用已保存的盐重新计算密码哈希，通过 compare_digest 比较摘要。"""
    actual_hash, _ = hash_password(password, salt)
    return hmac.compare_digest(actual_hash, expected_hash)


@dataclass
class User:
    """供登录会话和账号表格使用的用户信息，不携带密码哈希或盐。"""
    id: int
    username: str
    display_name: str
    role: str
    enabled: bool = True
    created_at: str = ""
    last_login_at: str = ""

    @property
    def role_label(self) -> str:
        """按角色键显示中文名称，未知角色保留原值方便定位旧配置。"""
        return ROLE_LABELS.get(self.role, self.role)

    @property
    def can_control(self) -> bool:
        """只判断角色是否有操作权限。入口还需核对用户登录和启用状态。"""
        return self.role in (ROLE_ADMIN, ROLE_OPERATOR)

    @property
    def is_admin(self) -> bool:
        """判断是否具有管理员角色，账号启用状态由认证或调用方核对。"""
        return self.role == ROLE_ADMIN


@dataclass
class SystemLog:
    """设备状态与告警历史记录，id 表示数据库中的写入顺序。"""
    id: int
    ts: str
    level: str
    source: str
    message: str


@dataclass
class OperationLog:
    """一次用户操作的审计记录，包括发起人、目标、操作内容及结果。"""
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
    - 查询前等待此前的写入。写入失败时保留首个错误，仍允许读取已提交的历史记录。
    """

    def __init__(
        self,
        db_path: str | Path,
        async_write: bool = True,
        batch_size: int = 64,
    ):
        """先建表并初始化账号，再按需启动日志写入线程。batch_size 是每批记录数上限。"""
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._async_write = bool(async_write)
        self._batch_size = max(1, int(batch_size))
        self._closed = False
        # 入队与发送停止标记必须互斥。异步日志入队使用独立的锁，无需等待当前批次提交。
        self._queue_lock = threading.Lock()
        self._writer_error: Exception | None = None
        # check_same_thread=False 仅允许跨线程使用连接。共享连接上的 SQL 操作仍由 _lock 串行保护。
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
        """表示日志写入方式。账号和设置的修改始终在调用线程同步提交。"""
        return self._async_write

    @property
    def pending_writes(self) -> int:
        """返回队列长度的近似值，包括控制标记，不包含已出队但尚未提交的记录。"""
        if self._write_queue is None:
            return 0
        return self._write_queue.qsize()

    @property
    def write_error(self) -> str:
        """本次运行中首个写入错误，供主界面显示，不向故障队列重复写日志。"""
        error = self._writer_error
        return (str(error) or type(error).__name__) if error is not None else ""

    def _enqueue_log(self, entry: tuple) -> bool:
        """异步模式入队后返回 True。同步模式返回 False，由调用方直接执行写入。"""
        with self._queue_lock:
            if self._closed:
                raise sqlite3.ProgrammingError("数据库已关闭")
            if self._write_queue is None:
                return False
            self._write_queue.put(entry)
            return True

    def _commit_batch(self, batch: list[tuple]) -> None:
        """按日志类型分组，在同一事务中提交。任何一组失败时整个批次回滚。"""
        if not batch:
            return
        # 关闭流程持有 _queue_lock 并等待写入线程退出，这里只能获取数据库锁。
        with self._lock, self._conn:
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

    def _writer_loop(self) -> None:
        """阻塞等待首条记录，再合并队列中已到达的日志，遇到同步或停止标记就结束本批。"""
        assert self._write_queue is not None
        q = self._write_queue
        while True:
            batch: list[tuple] = []
            entry = q.get()
            # flush / stop 是队列中的边界，先提交其前面的全部记录。
            while entry[0] not in ("flush", "stop"):
                batch.append(entry)
                # 已达到上限时留待下一轮取新条目，以免提前取走尚未处理的同步标记。
                if len(batch) >= self._batch_size:
                    break
                try:
                    entry = q.get_nowait()
                except queue.Empty:
                    break
            try:
                self._commit_batch(batch)
            except Exception as exc:
                # 保留首个错误，继续处理后续批次并唤醒等待者，避免误报刷盘成功。
                if self._writer_error is None:
                    self._writer_error = exc.with_traceback(None)
            # 提交或回滚完成后才能唤醒等待者。写入失败时也要唤醒，由 flush 报告异常。
            if entry[0] == "flush":
                entry[1].set()
            elif entry[0] == "stop":
                return

    def _check_writer(self) -> None:
        """将后台首个写入异常传回需要确认写入成功的调用方。"""
        if self._writer_error is not None:
            raise sqlite3.DatabaseError(f"日志写入失败：{self._writer_error}") from self._writer_error

    def _wait_for_writes(self, timeout: float | None = None) -> bool:
        """等待队列处理到本次标记。查询仍可读取已提交记录，检查写入错误请调用 flush。"""
        with self._queue_lock:
            if self._closed or self._write_queue is None:
                return True
            ev = threading.Event()
            # 把标记排在已有日志后面。哪怕此后仍有新日志进入，也只等写线程处理到这个位置。
            self._write_queue.put(("flush", ev))
        # 先释放入队锁再等待，让其他线程可以继续提交日志。
        return ev.wait(timeout=timeout)

    def flush(self, timeout: float | None = 5.0) -> bool:
        """等待已入队的写入完成。超时返回 False，写入失败抛出数据库错误。"""
        completed = self._wait_for_writes(timeout)
        self._check_writer()
        return completed

    def _init_schema(self) -> None:
        """创建账号、设置和两类日志表及查询索引，保留已经存在的数据。"""
        with self._lock:
            # WAL 允许独立读取连接在导出快照的同时继续接收日志写入。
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
            # 仅在用户表为空时初始化。部署后应由各账号修改初始密码，日志中不得记录密码。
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
        """停止接受新日志，等待写入线程处理完已接收的记录后再关闭 SQLite 连接。"""
        with self._queue_lock:
            if self._closed:
                return
            self._closed = True
            if self._write_queue is not None and self._writer_thread is not None:
                # 停止标记排在此前接收的所有记录之后。等待线程时不要持有它提交批次所需的 _lock。
                self._write_queue.put(("stop",))
                self._writer_thread.join()
            with self._lock:
                self._conn.close()
            self._check_writer()

    # ==================== 系统配置项（主题等持久化） ====================
    def get_setting(self, key: str, default: str = "") -> str:
        """按键获取文本，缺失时返回调用方指定的默认值。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ).fetchone()
            return row["value"] if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        """通过批量设置的同一条写入路径保存单个键值。"""
        self.set_settings({key: value})

    def set_settings(self, settings: dict[str, str]) -> None:
        """同一设备的配置要么整组提交，要么整组回滚。"""
        updated_at = now_str()
        # sqlite3 连接上下文负责提交或回滚，退出上下文不会关闭连接。
        with self._lock, self._conn:
            self._conn.executemany(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                [(key, str(value), updated_at) for key, value in settings.items()],
            )

    # ==================== 用户管理与认证 ====================
    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> User:
        """只拷贝会话所需字段，避免在界面对象中携带认证凭据。"""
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
            # 认证成功后才更新登录时间。管理员二次授权走独立路径，不会更换当前会话。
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
        """按创建顺序返回所有账号，包括已禁用账号，供管理界面维护。"""
        with self._lock:
            rows = self._conn.execute("SELECT * FROM users ORDER BY id ASC").fetchall()
            return [self._row_to_user(r) for r in rows]

    def get_user(self, username: str) -> Optional[User]:
        """按唯一用户名查找账号，找不到时返回 None。此查询不校验密码。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            return self._row_to_user(row) if row else None

    def _active_admin_count(self, exclude_username: str | None = None) -> int:
        """调用方持有数据库锁时，统计排除指定账号后仍可登录的管理员人数。"""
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
        """校验账号、角色和初始密码后创建用户，返回成功标记及可显示的失败原因。"""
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
        """修改显示名、角色和启用状态，保留用户名及原有密码凭据。"""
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
        """管理员重置密码的存储操作。调用方负责授权，不要求输入目标账号的旧密码。"""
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
        """用户自行修改密码时验证原密码，并为新密码生成独立的盐。"""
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
        """保留至少一个启用的管理员。调用方负责授权并传入当前用户名以防止自删。"""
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
        """写入系统或设备事件。异步入队成功返回 0，同步提交后返回数据库记录 ID。"""
        ts_val = ts or now_str()
        if self._enqueue_log(("sys", ts_val, level, source, str(message))):
            return 0
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO system_logs (ts, level, source, message) VALUES (?, ?, ?, ?)",
                (ts_val, level, source, str(message)),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)

    @staticmethod
    def _system_filter(
        start_ts: str = "",
        end_ts: str = "",
        level: str = "",
        source: str = "",
        keyword: str = "",
    ) -> tuple[str, list[object]]:
        """为日志查询和 CSV 导出共用筛选条件，时间区间包含起止两端。"""
        # SQL 结构只由固定片段组成，用户输入通过占位符绑定。日期和关键字不直接拼进 SQL。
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
        return where_sql, params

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
        """按记录 ID 倒序返回当前页及筛选后的总数，offset 从 0 开始。"""
        self._wait_for_writes()
        where_sql, params = self._system_filter(start_ts, end_ts, level, source, keyword)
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
        """等待在先写入成功后清除全部系统日志，返回删除条数。调用前需由界面确认权限。"""
        self.flush(timeout=None)
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM system_logs")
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
        """记录操作发生时的账号和角色。异步模式返回 0，同步模式返回新记录 ID。"""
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
        if self._enqueue_log(("op", *row)):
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

    @staticmethod
    def _operation_filter(
        start_ts: str = "",
        end_ts: str = "",
        username: str = "",
        module: str = "",
        result: str = "",
        keyword: str = "",
    ) -> tuple[str, list[object]]:
        """构建操作日志的参数化查询条件。关键词同时检索操作、对象、详情及用户名。"""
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
        return where_sql, params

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
        """读取一页操作审计记录，并返回相同筛选条件下的总条数。"""
        self._wait_for_writes()
        where_sql, params = self._operation_filter(start_ts, end_ts, username, module, result, keyword)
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
        """清空全部操作日志，返回删除条数。清空操作本身由调用方在成功后另记一条。"""
        self.flush(timeout=None)
        with self._lock, self._conn:
            cur = self._conn.execute("DELETE FROM operation_logs")
            return int(cur.rowcount)

    def list_distinct_op_users(self) -> list[str]:
        """从历史审计记录生成用户筛选项，包含已删除账号留下的记录。"""
        self._wait_for_writes()
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT username FROM operation_logs ORDER BY username ASC"
            ).fetchall()
            return [r["username"] for r in rows]

    def list_distinct_op_modules(self) -> list[str]:
        """从已保存的操作日志提取模块名称，用于填充筛选框。"""
        self._wait_for_writes()
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT module FROM operation_logs ORDER BY module ASC"
            ).fetchall()
            return [r["module"] for r in rows]

    def list_distinct_sys_sources(self) -> list[str]:
        """返回出现过的日志来源，便于按设备或系统模块查询。"""
        self._wait_for_writes()
        with self._lock:
            rows = self._conn.execute(
                "SELECT DISTINCT source FROM system_logs ORDER BY source ASC"
            ).fetchall()
            return [r["source"] for r in rows]

    # ==================== 统计与导出 ====================
    def get_stats(self) -> dict[str, int]:
        """获取已提交的两类日志数、用户数和主数据库文件大小，大小不含 WAL 等附属文件。"""
        self._wait_for_writes()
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

    def _export_rows(self, sql: str, params: list[object]) -> Iterator[sqlite3.Row]:
        """单条查询提供一致的导出快照，不受 UI 分页或并发新增日志影响。"""
        if not self.flush():
            raise TimeoutError("等待日志写入超时")
        # 每个 :memory: 连接都有独立数据，所以内存库必须在原连接上读取。
        if str(self.db_path) == ":memory:":
            with self._lock:
                yield from self._conn.execute(sql, params)
            return
        # 文件库使用独立的只读连接。迭代大量记录时不会长期占用界面所用连接的锁。
        uri = self.db_path.resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as reader:
            reader.row_factory = sqlite3.Row
            yield from reader.execute(sql, params)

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
        """逐行导出全部匹配的操作日志，角色名称使用和界面相同的中文映射。"""
        where, params = self._operation_filter(start_ts, end_ts, username, module, result, keyword)
        rows = self._export_rows(
            "SELECT id, ts, username, role, module, action, target, detail, result "
            f"FROM operation_logs{where} ORDER BY id DESC", params,
        )
        return self._write_csv(
            filepath,
            ["ID", "时间", "用户名", "角色", "模块", "操作", "对象", "详情", "结果"],
            (
                [r["id"], r["ts"], r["username"], ROLE_LABELS.get(r["role"], r["role"]),
                 r["module"], r["action"], r["target"], r["detail"], r["result"]]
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
        """导出符合条件的全部系统日志，记录顺序与界面一致，返回不含表头的条数。"""
        where, params = self._system_filter(start_ts, end_ts, level, source, keyword)
        rows = self._export_rows(
            f"SELECT id, ts, level, source, message FROM system_logs{where} ORDER BY id DESC", params,
        )
        return self._write_csv(
            filepath, ["ID", "时间", "级别", "来源", "内容"], (list(row) for row in rows),
        )

    def _write_csv(
        self, filepath: str | Path, headers: list[str], rows: Iterable[list[object]]
    ) -> int:
        """消费行迭代器，写入带 UTF-8 签名的 CSV。写完并关闭临时文件后再替换目标。"""
        count = 0
        path = Path(filepath)
        # 先解析符号链接，防止误选运行库或 WAL、共享内存文件作为导出目标。
        if path.resolve() in {Path(str(self.db_path.resolve()) + suffix) for suffix in ("", "-wal", "-shm")}:
            raise ValueError("不能将日志导出到运行中的数据库文件")
        path.parent.mkdir(parents=True, exist_ok=True)
        # 仅在导出完整成功后替换目标，磁盘错误不会破坏上一次导出。
        # 临时文件与目标保存在同一目录，避免 os.replace 跨文件系统失败。
        tmp = tempfile.NamedTemporaryFile(
            mode="w", dir=path.parent, newline="", encoding="utf-8-sig", delete=False,
        )
        try:
            with tmp:
                writer = csv.writer(tmp)
                writer.writerow(headers)
                for row in rows:
                    writer.writerow(row)
                    count += 1
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return count
