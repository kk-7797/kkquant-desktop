"""数据能力层 schema 测试：DDL 幂等建表、表与索引齐全。"""
from __future__ import annotations

import sqlite3

from quant_desk.data.schema import (
    DATA_TABLES,
    DERIVED_TABLES,
    FILE_TABLES,
    ensure_data_tables,
)

EXPECTED_TABLES = {
    "data_capability", "data_probe_run", "data_quality_event", "bar_daily",
    "adj_factor", "data_gap", "strategy_data_req",
    "data_file_dataset", "data_record", "data_derived",
}

EXPECTED_INDEXES = {
    "idx_data_quality_created", "idx_data_probe_finished",
    "idx_file_dataset_capability", "idx_data_record_lookup",
    "idx_data_record_dataset", "idx_derived_capability_date",
}


def _names(conn: sqlite3.Connection, kind: str) -> set[str]:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type=?", (kind,)
    ).fetchall()
    return {r[0] for r in rows}


def test_ensure_data_tables_creates_all_tables_and_indexes():
    conn = sqlite3.connect(":memory:")
    ensure_data_tables(conn)

    tables = _names(conn, "table")
    assert EXPECTED_TABLES <= tables
    indexes = _names(conn, "index")
    assert EXPECTED_INDEXES <= indexes
    conn.close()


def test_ensure_data_tables_is_idempotent():
    conn = sqlite3.connect(":memory:")
    ensure_data_tables(conn)
    # 二次执行：IF NOT EXISTS，不应抛错
    ensure_data_tables(conn)
    assert EXPECTED_TABLES <= _names(conn, "table")
    conn.close()


def test_data_tables_ddl_is_nonempty_tuple():
    assert len(DATA_TABLES) >= 7
    assert len(FILE_TABLES) >= 2
    assert all(stmt.strip() for stmt in (*DATA_TABLES, *FILE_TABLES))
