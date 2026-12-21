import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from .. import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK(role IN ('admin','user')),
    points INTEGER NOT NULL DEFAULT 0 CHECK(points >= 0)
);
CREATE TABLE IF NOT EXISTS points_ledger (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    execution_id TEXT REFERENCES executions(id),
    delta INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    reason TEXT NOT NULL CHECK(reason IN ('execution','refund','admin_adjust')),
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
-- 一次执行最多退款一次
CREATE UNIQUE INDEX IF NOT EXISTS ux_ledger_refund ON points_ledger(execution_id) WHERE reason='refund';

CREATE TABLE IF NOT EXISTS workflows (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    platform TEXT NOT NULL DEFAULT 'other',
    status TEXT NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','published','inactive')),
    draft_definition TEXT NOT NULL,
    draft_price INTEGER NOT NULL DEFAULT 0 CHECK(draft_price >= 0),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_versions (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL REFERENCES workflows(id),
    version INTEGER NOT NULL,
    price INTEGER NOT NULL CHECK(price >= 0),
    definition TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(workflow_id, version)
);
-- 发布版本不可变
CREATE TRIGGER IF NOT EXISTS workflow_versions_immutable BEFORE UPDATE ON workflow_versions
BEGIN SELECT RAISE(ABORT, 'workflow_versions is immutable'); END;

CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY,
    code TEXT NOT NULL,
    user_id TEXT NOT NULL REFERENCES users(id),
    workflow_id TEXT NOT NULL REFERENCES workflows(id),
    workflow_version_id TEXT REFERENCES workflow_versions(id),
    workflow_name TEXT NOT NULL,
    version INTEGER,
    mode TEXT NOT NULL CHECK(mode IN ('live','simulate')),
    request_key TEXT,
    definition TEXT NOT NULL,
    inputs TEXT NOT NULL DEFAULT '{}',
    session_enc TEXT,  -- 加密的平台 Session，仅执行期间保留，结束即清空
    debug INTEGER NOT NULL DEFAULT 0,  -- 调试模式：失败时暂停并保留浏览器（仅模拟运行）
    status TEXT NOT NULL CHECK(status IN ('queued','running','waiting_for_user','succeeded','failed','payment_unknown','cancelled')),
    payment_status TEXT NOT NULL DEFAULT 'none' CHECK(payment_status IN ('none','submitting','paid','declined','unknown')),
    unbind_status TEXT NOT NULL DEFAULT 'none' CHECK(unbind_status IN ('none','removed','failed')),
    browser_started INTEGER NOT NULL DEFAULT 0,
    current_step TEXT,
    points_charged INTEGER NOT NULL DEFAULT 0,
    message TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    UNIQUE(user_id, request_key)
);
CREATE INDEX IF NOT EXISTS ix_executions_created ON executions(created_at);

CREATE TABLE IF NOT EXISTS execution_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id TEXT NOT NULL REFERENCES executions(id),
    seq INTEGER NOT NULL,
    step_id TEXT NOT NULL,
    type TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    message TEXT,
    screenshot TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    UNIQUE(execution_id, seq)
);

-- 付款尝试：同一账号同一续费周期最多一次成功（或进行中/结果不明）的付款
CREATE TABLE IF NOT EXISTS payment_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    execution_id TEXT NOT NULL REFERENCES executions(id),
    account_id TEXT,
    period TEXT NOT NULL,
    payment_method_id TEXT,
    status TEXT NOT NULL CHECK(status IN ('submitting','paid','declined','unknown')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_payment_once ON payment_attempts(account_id, period)
    WHERE account_id IS NOT NULL AND status IN ('submitting','paid','unknown');

CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    platform TEXT NOT NULL,
    label TEXT NOT NULL,
    email TEXT NOT NULL,
    password_enc TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS payment_methods (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    label TEXT NOT NULL,
    holder TEXT NOT NULL,
    last4 TEXT NOT NULL,
    exp_month INTEGER NOT NULL,
    exp_year INTEGER NOT NULL,
    secret_enc TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""

SEED = """
INSERT OR IGNORE INTO users(id, display_name, role, points) VALUES ('admin', '管理员', 'admin', 0);
INSERT OR IGNORE INTO users(id, display_name, role, points) VALUES ('demo-user', '演示用户', 'user', 2480);
"""


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect() -> sqlite3.Connection:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=10, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    """BEGIN IMMEDIATE 事务：异常时回滚。"""
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


def initialize() -> None:
    with session() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        _migrate(conn)
        conn.executescript(SEED)


def _migrate(conn: sqlite3.Connection) -> None:
    """给旧数据库补上后来新增的列。"""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(executions)")}
    if "session_enc" not in columns:
        conn.execute("ALTER TABLE executions ADD COLUMN session_enc TEXT")
    if "debug" not in columns:
        conn.execute("ALTER TABLE executions ADD COLUMN debug INTEGER NOT NULL DEFAULT 0")
