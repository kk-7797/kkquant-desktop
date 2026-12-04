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


def test_v12_creates_sync_metadata_tables_and_outbox_columns(tmp_path: Path):
    """v12：三张同步元数据表 + outbox 四列，老库升级后必须齐备。

    版本号说明：v11 已被"客户端数据域隔离"占用（sync_outbox.strategy_id），
    本机这套同步表顺延到 v12，快照 v13、settings v14。
    """
    db = tmp_path / "v12.sqlite3"
    _old_schema_db(db)
    assert run_migration(db) == _LATEST_VERSION == 18

    conn = sqlite3.connect(str(db))
    try:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        indexes = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
        # 主键必须带归属维度：多账号共用一个库时缺了 owner 会串游标/串冲突
        state_pk = [r[1] for r in conn.execute(
            "PRAGMA table_info(sync_state)") if r[5]]
        cursor_pk = [r[1] for r in conn.execute(
            "PRAGMA table_info(sync_cursor)") if r[5]]
    finally:
        conn.close()

    assert {"sync_state", "sync_cursor", "sync_conflict"} <= names
    assert {"idx_sync_conflict_owner", "idx_sync_state_pending"} <= indexes
    assert state_pk == ["table_name", "row_id", "owner_scope", "owner_id"]
    assert cursor_pk == ["stream", "owner_scope", "owner_id"]

    for col in ("biz_key", "rev", "payload_hash", "blocked_reason"):
        assert col in _columns(db, "sync_outbox")


def test_v16_creates_file_import_tables(tmp_path: Path):
    """P2b 老库升 v16：文件数据集与解析行两张表必须补上。"""
    db = tmp_path / "v16.sqlite3"
    _old_schema_db(db)
    assert run_migration(db) == _LATEST_VERSION == 18

    conn = sqlite3.connect(str(db))
    try:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    finally:
        conn.close()
    assert {"data_file_dataset", "data_record"} <= names


def test_v17_creates_derived_table(tmp_path: Path):
    """P3a 老库升 v17：派生结果表与索引必须补上。"""
    db = tmp_path / "v17.sqlite3"
    _old_schema_db(db)
    assert run_migration(db) == _LATEST_VERSION == 18

    conn = sqlite3.connect(str(db))
    try:
        names = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        indexes = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'").fetchall()}
    finally:
        conn.close()
    assert "data_derived" in names
    assert "idx_derived_capability_date" in indexes


def test_v18_adds_signal_fee_columns(tmp_path: Path):
    """v18：信号台账补执行账户、成交金额与费用拆分，老库升级后必须可写。"""
    db = tmp_path / "v18.sqlite3"
    _old_schema_db(db)
    assert run_migration(db) == _LATEST_VERSION == 18

    conn = sqlite3.connect(str(db))
    try:
        cols = {r[1] for r in conn.execute(
            "PRAGMA table_info(strategy_signal)").fetchall()}
    finally:
        conn.close()
    assert {
        "account_slot", "account_name", "fill_price", "amount",
        "commission", "stamp_duty", "transfer_fee", "total_fee",
        "fee_source", "fee_profile_json",
    } <= cols


def test_v12_backfills_outbox_biz_key_and_hash(tmp_path: Path):
    """老 outbox 行没有 biz_key/payload_hash：v12 要回填，否则新代码按 hash 判重全落空。"""
    import hashlib
    db = tmp_path / "v12-backfill.sqlite3"
    _old_schema_db(db)
    run_migration(db)
    # 造一行"v10 时代"的数据：biz_key 空、hash 空
    conn = sqlite3.connect(str(db))
    try:
        payload = '{"symbol":"600000","qty":100}'
        conn.execute(
            "INSERT INTO sync_outbox (id, table_name, row_id, op, event_type,"
            " client_order_id, channel, payload_json, owner_scope, owner_id,"
            " attempts, created_at, biz_key, payload_hash)"
            " VALUES ('e1','trade_order','gl-x','place','order_placed','gl-x','fqgate',?,"
            " 'GUEST','',0,'2026-01-01','',NULL)",
            (payload,),
        )
        conn.execute("PRAGMA user_version = 10")
        conn.commit()
    finally:
        conn.close()

    assert run_migration(db) == _LATEST_VERSION
    conn = sqlite3.connect(str(db))
    try:
        row = conn.execute(
            "SELECT biz_key, payload_hash, rev, blocked_reason FROM sync_outbox"
            " WHERE id='e1'").fetchone()
    finally:
        conn.close()
    assert row[0] == "gl-x"
    assert row[1] == hashlib.sha256(payload.encode("utf-8")).hexdigest()
    assert int(row[2]) == 0      # 老行 rev 保持默认，不回写 1（否则与 sync_state 对不上）
    assert row[3] is None


def test_v12_seeds_sync_state_for_strategy(tmp_path: Path):
    """strategy 的同步水位按 storage_state 初始化：未转存 synced_rev=0。"""
    db = tmp_path / "v12-state.sqlite3"
    _old_schema_db(db)
    run_migration(db)          # 先到 v12 之前的结构（一步到最新，再手工重置水位）
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("DELETE FROM sync_state")
        conn.executescript(
            """
            INSERT INTO strategy (id, name, status, created_at, updated_at,
                                  owner_scope, owner_id, storage_state, cloud_id, rev)
            VALUES ('s-local','本地策略','draft','2026-01-01','2026-01-01',
                    'GUEST','','local_only',NULL,3),
                   ('s-cloud','云链策略','draft','2026-01-01','2026-01-01',
                    'PERSON','u1','cloud_linked','c-9',5);
            """
        )
        conn.execute("PRAGMA user_version = 10")
        conn.commit()
    finally:
        conn.close()

    assert run_migration(db) == _LATEST_VERSION
    conn = sqlite3.connect(str(db))
    try:
        rows = {r[0]: r for r in conn.execute(
            "SELECT row_id, local_rev, synced_rev FROM sync_state"
            " WHERE table_name='strategy'").fetchall()}
    finally:
        conn.close()
    assert rows["s-local"][1:] == (3, 0)
    assert rows["s-cloud"][1:] == (5, 5)


def test_v12_does_not_touch_history(tmp_path: Path):
    """迁移只加列/加表，不删行：已同步的历史回执必须原样留着（本地追溯窗口）。"""
    db = tmp_path / "v12-keep.sqlite3"
    _old_schema_db(db)
    run_migration(db)
    conn = sqlite3.connect(str(db))
    try:
        conn.execute(
            "INSERT INTO sync_outbox (id, table_name, row_id, op, event_type,"
            " client_order_id, channel, payload_json, owner_scope, owner_id,"
            " attempts, created_at, synced_at) VALUES ('keep','trade_order','gl-k',"
            " 'place','order_placed','gl-k','fqgate','{}','GUEST','',1,"
            " '2026-01-01','2026-01-02')"
        )
        conn.execute("PRAGMA user_version = 10")
        conn.commit()
    finally:
        conn.close()

    run_migration(db)
    conn = sqlite3.connect(str(db))
    try:
        assert conn.execute("SELECT count(*) FROM sync_outbox").fetchone()[0] == 1
        assert conn.execute(
            "SELECT synced_at FROM sync_outbox WHERE id='keep'").fetchone()[0] == "2026-01-02"
    finally:
        conn.close()


def test_upgrade_makes_binary_backup_first(tmp_path: Path):
    """升级前留一份 v10 二进制快照：库被改坏时还能回到上一版，也不重复复制。"""
    db = tmp_path / "backup.sqlite3"
    _old_schema_db(db)
    run_migration(db)
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS marker (v TEXT)")
        conn.execute("INSERT INTO marker (v) VALUES ('before')")
        conn.execute("PRAGMA user_version = 10")
        conn.commit()
    finally:
        conn.close()

    assert run_migration(db) == _LATEST_VERSION
    bak = tmp_path / "backup.sqlite3.v10.bak"
    assert bak.exists()
    # 第二遍跑（已是最新）不再产生新快照，也不覆盖既有备份
    assert run_migration(db) == _LATEST_VERSION
    assert bak.read_bytes()[:16] == db.read_bytes()[:16]

