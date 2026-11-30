"""JSON 导入导出测试：GUEST 导出、PERSON 导入、冲突 skip / overwrite 口径。

注：strategy 表主键为单列 id，GUEST 与 PERSON 不能物理共存同 id；冲突分支用
手工构造的导入快照（data）命中 PERSON 既有行，不依赖库内 GUEST 同 id 行。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from quant_desk.local.export_import import export_guest_data, import_to_person
from quant_desk.local.migration import run_migration
from quant_desk.strategy.store import StrategyStore
from quant_desk.memory.store import MemoryStore
from quant_desk.advice.store import AdviceStore


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "quant_desk.sqlite3"
    run_migration(path)
    for store in (StrategyStore(path), MemoryStore(path), AdviceStore(path)):
        store.close()
    return path


def _insert_strategy(conn: sqlite3.Connection, sid: str, name: str,
                     scope: str, owner_id: str, updated_at: str) -> None:
    conn.execute(
        "INSERT INTO strategy (id, name, description, code, params_json, status,"
        " version, explanation, tags_json, source, created_at, updated_at,"
        " owner_scope, owner_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (sid, name, "desc", "code", "{}", "draft", 1, None, None, "octop",
         updated_at, updated_at, scope, owner_id),
    )


def _strategy_row(sid: str, name: str, updated_at: str) -> dict:
    return {
        "id": sid, "name": name, "description": "desc", "code": "code",
        "params_json": "{}", "status": "draft", "version": 1,
        "explanation": None, "tags_json": None, "source": "octop",
        "created_at": updated_at, "updated_at": updated_at,
        "owner_scope": "GUEST", "owner_id": "",
    }


def _make_data(rows: list[dict]) -> dict:
    return {"tables": {"strategy": rows, "memory": [], "advice": [],
                       "strategy_backtest": []}}


def test_export_empty_db_has_four_tables(db: Path):
    data = export_guest_data(db)
    assert data["owner_scope"] == "GUEST"
    assert set(data["tables"].keys()) == {
        "strategy", "memory", "advice", "strategy_backtest",
    }
    for rows in data["tables"].values():
        assert rows == []


def test_export_only_guest_rows(db: Path):
    conn = sqlite3.connect(str(db))
    _insert_strategy(conn, "s-guest", "游客策略", "GUEST", "", _now())
    _insert_strategy(conn, "s-person", "登录策略", "PERSON", "u-1", _now())
    conn.commit()
    conn.close()

    data = export_guest_data(db)
    ids = {r["id"] for r in data["tables"]["strategy"]}
    assert ids == {"s-guest"}


def test_import_new_row_is_marked_person(db: Path):
    data = _make_data([_strategy_row("new-1", "导入策略", "2026-01-01T00:00:00")])
    counts = import_to_person(db, data, "u-1", on_conflict="skip")
    assert counts["strategy"] == 1

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT owner_scope, owner_id, name FROM strategy WHERE id='new-1'"
    ).fetchone()
    conn.close()
    assert row["owner_scope"] == "PERSON"
    assert row["owner_id"] == "u-1"
    assert row["name"] == "导入策略"


def test_import_skip_conflict_does_not_overwrite(db: Path):
    conn = sqlite3.connect(str(db))
    _insert_strategy(conn, "s1", "个人现名", "PERSON", "u-1", "2026-02-01T00:00:00")
    conn.commit()
    conn.close()

    data = _make_data([_strategy_row("s1", "快照旧名", "2026-01-01T00:00:00")])
    counts = import_to_person(db, data, "u-1", on_conflict="skip")
    assert counts["strategy"] == 0

    conn = sqlite3.connect(str(db))
    name = conn.execute(
        "SELECT name FROM strategy WHERE id='s1' AND owner_scope='PERSON'"
    ).fetchone()[0]
    conn.close()
    assert name == "个人现名"


def test_import_overwrite_wins_only_when_newer(db: Path):
    conn = sqlite3.connect(str(db))
    _insert_strategy(conn, "s1", "个人旧名", "PERSON", "u-1", "2026-02-01T00:00:00")
    conn.commit()
    conn.close()

    data = _make_data([_strategy_row("s1", "快照新名", "2026-03-01T00:00:00")])
    counts = import_to_person(db, data, "u-1", on_conflict="overwrite")
    assert counts["strategy"] == 1

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "SELECT name, owner_scope, owner_id FROM strategy WHERE id='s1'"
    ).fetchone()
    conn.close()
    assert row["name"] == "快照新名"
    assert row["owner_scope"] == "PERSON"
    assert row["owner_id"] == "u-1"


def test_import_overwrite_keeps_existing_when_older(db: Path):
    conn = sqlite3.connect(str(db))
    _insert_strategy(conn, "s1", "个人新名", "PERSON", "u-1", "2026-02-01T00:00:00")
    conn.commit()
    conn.close()

    data = _make_data([_strategy_row("s1", "快照旧名", "2026-01-01T00:00:00")])
    counts = import_to_person(db, data, "u-1", on_conflict="overwrite")
    assert counts["strategy"] == 0

    conn = sqlite3.connect(str(db))
    name = conn.execute(
        "SELECT name FROM strategy WHERE id='s1' AND owner_scope='PERSON'"
    ).fetchone()[0]
    conn.close()
    assert name == "个人新名"
