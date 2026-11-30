"""P8 运维体检与清理：库大小、blocked、未裁决冲突、已同步历史。

设计 7.2 要求"容量月检、冲突未解决周检、blocked 周检、已同步历史清理"，
本文件把这些检查固化成可执行的断言，避免"文档里有、实际没人做"。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.local import ops
from quant_desk.local.migration import run_migration
from quant_desk.local.sync_outbox import SyncOutboxStore
from quant_desk.local.sync_pull import add_conflict


@pytest.fixture()
def client(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    app = create_app()
    app.state.settings = SimpleNamespace(data_dir=tmp_path)
    return TestClient(app), db


def _enqueue(store: SyncOutboxStore, coid: str, *, blocked: bool = False) -> None:
    store.enqueue(client_order_id=coid,
                  payload={"symbol": "600000", "side": "buy", "qty": 100},
                  channel="fqgate", owner_scope="PERSON", owner_id="u1")
    if blocked:
        entry_id = [r["id"] for r in store.pending() if r["client_order_id"] == coid][0]
        store.mark_blocked([entry_id], reason="OWNER_MISMATCH")


def test_empty_db_report_is_ok(client):
    tc, _db = client
    body = tc.get("/api/local/ops/report").json()
    assert body["level"] == "ok"
    ids = {check["id"] for check in body["checks"]}
    assert {"db_size", "blocked_outbox", "sync_conflict", "pending_age",
            "synced_rows", "audit_actions"} <= ids
    assert body["stats"]["outbox"]["pending"] == 0
    assert body["stats"]["conflicts"]["unresolved"] == 0


def test_report_flags_blocked_and_unresolved_conflict(client):
    tc, db = client
    store = SyncOutboxStore(db)
    _enqueue(store, "gl-1", blocked=True)
    add_conflict(db, table="strategy", row_id="s1", kind="version",
                 owner_scope="PERSON", owner_id="u1", local_rev=2, cloud_rev=1)

    body = tc.get("/api/local/ops/report").json()
    assert body["level"] == "error"       # blocked 是 error，优先于 warn
    checks = {check["id"]: check for check in body["checks"]}
    assert checks["blocked_outbox"]["level"] == "error"
    assert checks["sync_conflict"]["level"] == "warn"
    assert body["stats"]["outbox"]["blocked"] == 1
    assert body["stats"]["conflicts"]["unresolved"] == 1


def test_pending_age_warns_after_24h(client):
    tc, db = client
    store = SyncOutboxStore(db)
    _enqueue(store, "gl-old")
    old = (datetime.now() - timedelta(hours=30)).isoformat(timespec="seconds")
    conn = sqlite3.connect(str(db))
    conn.execute("UPDATE sync_outbox SET created_at = ?", (old,))
    conn.commit()
    conn.close()

    body = tc.get("/api/local/ops/report").json()
    checks = {check["id"]: check for check in body["checks"]}
    assert checks["pending_age"]["level"] == "warn"
    assert "30" in checks["pending_age"]["detail"]


def test_purge_only_removes_synced_rows(client):
    tc, db = client
    store = SyncOutboxStore(db)
    _enqueue(store, "gl-pending")
    _enqueue(store, "gl-done")
    # 直接把一条标成已同步，模拟云端 ack 之后的历史
    conn = sqlite3.connect(str(db))
    conn.execute(
        "UPDATE sync_outbox SET synced_at = ? WHERE client_order_id = 'gl-done'",
        ((datetime.now() - timedelta(days=90)).isoformat(timespec="seconds"),),
    )
    conn.commit()
    conn.close()

    resp = tc.post("/api/local/ops/purge-synced", json={"retention_days": 30, "keep_latest": 0})
    assert resp.status_code == 200
    assert resp.json()["deleted"] == 1

    rows = {row["client_order_id"] for row in store.pending()}
    assert "gl-pending" in rows
    assert "gl-done" not in rows


def test_ops_report_counts_audit_actions(client, tmp_path: Path):
    tc, db = client
    conn = sqlite3.connect(str(db))
    for action in ("order_placed", "sync_outbox_unblock"):
        conn.execute(
            "INSERT INTO local_audit (id, actor, action, target, created_at) VALUES (?,?,?,?,?)",
            (action, "PERSON:u1", action, "x", datetime.now().isoformat(timespec="seconds")),
        )
    conn.commit()
    conn.close()

    body = tc.get("/api/local/ops/report").json()
    assert "order_placed" in body["stats"]["audit"]["actions"]
    checks = {check["id"]: check for check in body["checks"]}
    # 缺 adopt 不是故障，只是提示"这套流程还没跑过"
    assert checks["audit_actions"]["level"] == "warn"


def test_data_history_retention_purge(client):
    """探测 30 天 / 质量事件 90 天：超期删，期内留，体检给 warn。"""
    tc, db = client
    from quant_desk.data.store import DataStore

    store = DataStore(db)      # 建数据层表
    store.close()
    old_probe = (datetime.now() - timedelta(days=45)).isoformat(timespec="seconds")
    old_event = (datetime.now() - timedelta(days=100)).isoformat(timespec="seconds")
    fresh = datetime.now().isoformat(timespec="seconds")
    conn = sqlite3.connect(str(db))
    conn.executemany(
        "INSERT INTO data_probe_run (id, started_at, finished_at, provider_id, "
        "total, ok, failed) VALUES (?,?,?,?,?,?,?)",
        [("old-run", old_probe, old_probe, "fqgate", 13, 3, 10),
         ("new-run", fresh, fresh, "fqgate", 13, 4, 9)])
    conn.executemany(
        "INSERT INTO data_quality_event (id, capability_id, source, kind, created_at) "
        "VALUES (?,?,?,?,?)",
        [("q-old", "bar.daily", "local_store", "degraded", old_event),
         ("q-new", "adj.factor", "local_store", "gap", fresh)])
    conn.commit()
    conn.close()

    body = tc.get("/api/local/ops/report").json()
    checks = {check["id"]: check for check in body["checks"]}
    assert body["stats"]["data"]["probeRuns"] == 2
    assert body["stats"]["data"]["probeRunsStale"] == 1
    assert body["stats"]["data"]["qualityEventsStale"] == 1
    assert checks["data_history"]["level"] == "warn"

    res = tc.post("/api/local/ops/purge-data-history", json={})
    assert res.status_code == 200
    assert res.json() == {"probeRuns": 1, "qualityEvents": 1}

    after = tc.get("/api/local/ops/report").json()
    assert after["stats"]["data"]["probeRuns"] == 1
    assert after["stats"]["data"]["qualityEvents"] == 1
    assert {c["id"]: c for c in after["checks"]}["data_history"]["level"] == "ok"


def test_db_size_uses_wal_and_shm(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    (tmp_path / "quant_desk.sqlite3-wal").write_bytes(b"x" * 1024)
    stats = ops.db_stats(db)
    assert stats["sizeBytes"] >= 1024
    assert stats["sizeMb"] >= 0
