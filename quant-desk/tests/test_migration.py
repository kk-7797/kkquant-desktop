"""SQLite 迁移幂等性测试（回归）。

背景：迁移脚本里 ALTER 的列名解析取错了一位（``parts[4]`` 是关键字 ``COLUMN``），
于是「列是否存在」的判断永远为假，对**已经带该列的新库**执行 ALTER 直接
``duplicate column name: owner_scope``，服务启动即崩。

这三条用例分别锁：新库不炸、老库能补列、重复执行无副作用。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from quant_desk.advice.store import AdviceStore
from quant_desk.local.migration import _LATEST_VERSION, run_migration
from quant_desk.memory.store import MemoryStore
from quant_desk.strategy.store import StrategyStore

_TABLES = ("advice", "memory", "strategy", "strategy_backtest", "strategy_signal")


def _columns(db: Path, table: str) -> list[str]:
    conn = sqlite3.connect(str(db))
    try:
        return [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    finally:
        conn.close()


def _version(db: Path) -> int:
    conn = sqlite3.connect(str(db))
    try:
        return int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def _old_schema_db(db: Path) -> None:
    """造一个缺失 owner_scope 的老库（模拟迁移前的生产库）。"""
    conn = sqlite3.connect(str(db))
    try:
        conn.executescript(
            """
            CREATE TABLE strategy (id TEXT PRIMARY KEY, name TEXT, status TEXT,
                                   created_at TEXT, updated_at TEXT);
            CREATE TABLE advice (id TEXT PRIMARY KEY, symbol TEXT, side TEXT, qty INTEGER,
                                 status TEXT, created_at TEXT);
            CREATE TABLE memory (id TEXT PRIMARY KEY, category TEXT, key TEXT, value TEXT,
                                 created_at TEXT, updated_at TEXT);
            CREATE TABLE strategy_backtest (id TEXT PRIMARY KEY, strategy_id TEXT,
                                            created_at TEXT);
            CREATE TABLE strategy_signal (id TEXT PRIMARY KEY, strategy_id TEXT,
                                          symbol TEXT, side TEXT, created_at TEXT);
            """
        )
        conn.commit()
    finally:
        conn.close()


def test_fresh_db_from_store_schema_migrates_without_error(tmp_path: Path):
    """新库建表已带 owner_scope：迁移必须全部跳过而不是 duplicate column。"""
    db = tmp_path / "fresh.sqlite3"
    AdviceStore(db)
    StrategyStore(db)
    MemoryStore(db)

    assert run_migration(db) == _LATEST_VERSION
    for table in _TABLES:
        assert "owner_scope" in _columns(db, table)


def test_old_db_gets_owner_scope_columns(tmp_path: Path):
    db = tmp_path / "old.sqlite3"
    _old_schema_db(db)
    assert _version(db) == 0

    assert run_migration(db) == _LATEST_VERSION
    for table in _TABLES:
        assert "owner_scope" in _columns(db, table)


def test_running_twice_is_noop(tmp_path: Path):
    db = tmp_path / "twice.sqlite3"
    _old_schema_db(db)
    first = run_migration(db)
    second = run_migration(db)
    assert first == second == _LATEST_VERSION
    assert "owner_scope" in _columns(db, "strategy_signal")


def test_missing_table_is_skipped_not_fatal(tmp_path: Path):
    """更老的库整张表都没有时，ALTER 应跳过（交由 Store 的建表语句补齐）。"""
    db = tmp_path / "partial.sqlite3"
    conn = sqlite3.connect(str(db))
    try:
        conn.executescript(
            "CREATE TABLE strategy (id TEXT PRIMARY KEY, name TEXT, status TEXT);"
        )
        conn.commit()
    finally:
        conn.close()

    assert run_migration(db) == _LATEST_VERSION
    assert "owner_scope" in _columns(db, "strategy")


def test_v4_creates_guest_adoption_table(tmp_path: Path):
    """T22 的导入凭据表由迁移建：老库升级后也要有。"""
    db = tmp_path / "adopt.sqlite3"
    _old_schema_db(db)
    run_migration(db)
    conn = sqlite3.connect(str(db))
    try:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()
    assert "guest_adoption" in names


def test_v5_adds_remote_control_schema(tmp_path: Path):
    """T11：老库补两列 + 两张新表；新库不重复 ALTER。"""
    db = tmp_path / "control.sqlite3"
    _old_schema_db(db)
    assert run_migration(db) == _LATEST_VERSION

    cols = _columns(db, "strategy")
    assert "status_before_stop" in cols
    assert "version_before_stop" in cols

    conn = sqlite3.connect(str(db))
    try:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()
    assert {"remote_control_device", "control_idempotency"} <= names

    fresh = tmp_path / "fresh-control.sqlite3"
    StrategyStore(fresh)
    assert run_migration(fresh) == _LATEST_VERSION
    assert "status_before_stop" in _columns(fresh, "strategy")


def test_v6_adds_storage_and_run_target_fields(tmp_path: Path):
    """D3 转存前置：strategy 要有 storage_state/cloud_id/rev/run_target，
    且默认值必须是"只在本地、本机运行"——否则新策略一建出来就能选云端运行。"""
    db = tmp_path / "v6.sqlite3"
    _old_schema_db(db)
    assert run_migration(db) == _LATEST_VERSION

    cols = _columns(db, "strategy")
    for col in ("storage_state", "cloud_id", "rev", "run_target"):
        assert col in cols

    # 老库里已有的策略补列后必须按"本地"兜底
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "INSERT INTO strategy (id, name, status, created_at, updated_at) "
            "VALUES ('s1','老策略','draft','2026-01-01','2026-01-01')"
        )
        row = conn.execute(
            "SELECT storage_state, rev, run_target FROM strategy WHERE id='s1'"
        ).fetchone()
        assert row[0] == "local_only"
        assert int(row[1]) == 0
        assert row[2] == "local"
    finally:
        conn.close()


def test_v6_migrates_local_profile_last_mode(tmp_path: Path):
    """local_profile.last_mode 的旧值 GUEST → STANDALONE。

    只改这张展示表；owner_scope 的存储值必须继续是 GUEST/PERSON，
    否则 190 处 SQL 字面量全部失效（见 src/quant_desk/local/scope.py 的映射说明）。
    """
    db = tmp_path / "v6-mode.sqlite3"
    # 先造一个"已经升到 v5 的库"：完整 schema 具备，local_profile 里留着旧值
    _old_schema_db(db)
    run_migration(db)
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "DROP TABLE IF EXISTS local_profile"
        )
        conn.executescript(
            """
            CREATE TABLE local_profile (
                guest_id       TEXT PRIMARY KEY,
                schema_version INTEGER NOT NULL,
                created_at     TEXT NOT NULL,
                last_mode      TEXT NOT NULL DEFAULT 'GUEST'
            );
            """
        )
        conn.execute(
            "INSERT INTO local_profile (guest_id, schema_version, created_at, last_mode) "
            "VALUES ('g1', 5, '2026-01-01', 'GUEST')"
        )
        conn.execute("PRAGMA user_version = 5")
        conn.commit()
    finally:
        conn.close()

    assert run_migration(db) == _LATEST_VERSION
    conn = sqlite3.connect(str(db))
    try:
        last_mode = conn.execute(
            "SELECT last_mode FROM local_profile WHERE guest_id='g1'").fetchone()[0]
        scope = conn.execute(
            "SELECT owner_scope FROM strategy LIMIT 1").fetchall()
    finally:
        conn.close()
    assert last_mode == "STANDALONE"
    # 归属列还在（且在 v6 里没有被改名成 STANDALONE/ACCOUNT）
    assert "owner_scope" in _columns(db, "strategy")
    assert scope == []  # 空库，只为证明 SELECT 仍按列名工作


def test_migration_is_idempotent_after_v6(tmp_path: Path):
    db = tmp_path / "idem6.sqlite3"
    StrategyStore(db)
    assert run_migration(db) == _LATEST_VERSION
    assert run_migration(db) == _LATEST_VERSION
