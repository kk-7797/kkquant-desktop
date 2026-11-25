"""P4 增量拉取与冲突裁决的测试（AC-10 / AC-11 / 6.2.6 / 6.2.7）。

锁住四件事，它们都是"静默覆盖用户数据"的反面：
1. 整批成功才推进游标，中途失败保持原值；
2. 同 seq 重放幂等（applied→skipped，不重复记冲突）；
3. 本机有未上云改动 / 云端 rev 落后 → 记冲突，业务行不被改；
4. 裁决三选一里"使用云端"对建议域**拒绝**（6.2.7.3：不能把执行态改回未执行）。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quant_desk.advice.store import AdviceStore
from quant_desk.api.app import create_app
from quant_desk.local import sync_pull
from quant_desk.local.migration import run_migration
from quant_desk.local.sync_outbox import SyncOutboxStore

_OWNER_HEADERS = {"X-Owner-Scope": "ACCOUNT", "X-Owner-Id": "u1"}


@pytest.fixture()
def db(tmp_path: Path) -> Path:
    path = tmp_path / "quant_desk.sqlite3"
    AdviceStore(path)          # 先建业务表（advice 等），再跑迁移补同步元数据表
    run_migration(path)
    return path


def _conn(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def _insert_advice(path: Path, adv_id: str, *, status: str = "proposed",
                   owner_scope: str = "PERSON", owner_id: str = "u1") -> None:
    conn = _conn(path)
    try:
        conn.execute(
            "INSERT INTO advice (id, created_at, trade_date, symbol, market, side, qty,"
            " thesis, confidence, evidence_json, status, source, owner_scope, owner_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (adv_id, "2026-11-01T09:00:00", "2026-11-01", "600000", "USHA", "buy", 100,
             "本地论点", "high", "{}", status, "agent", owner_scope, owner_id))
        conn.commit()
    finally:
        conn.close()


def _items(*rows: dict) -> list[dict]:
    return list(rows)


# ---------------------------------------------------------------- store 层

def test_cursor_starts_at_zero_and_is_owner_isolated(db: Path) -> None:
    assert sync_pull.cursor_of(db, "advice", owner_scope="PERSON", owner_id="u1") == 0
    sync_pull.apply_changes(db, stream="advice", items=_items(), next_seq=5,
                            owner_scope="PERSON", owner_id="u1")
    assert sync_pull.cursor_of(db, "advice", owner_scope="PERSON", owner_id="u1") == 5
    # 别的账号看不到这条游标（否则 A 的 seq 会让 B 跳过数据）
    assert sync_pull.cursor_of(db, "advice", owner_scope="PERSON", owner_id="u2") == 0


def test_replay_same_seq_is_idempotent(db: Path) -> None:
    payload = {"table": "advice", "rowId": "a1", "op": "upsert", "rev": 2,
               "payload": {"id": "a1", "status": "proposed"}, "serverSeq": 7}
    first = sync_pull.apply_changes(db, stream="advice", items=_items(payload),
                                    next_seq=7, owner_scope="PERSON", owner_id="u1")
    assert first["applied"] == 1 and first["conflicts"] == 0
    again = sync_pull.apply_changes(db, stream="advice", items=_items(payload),
                                    next_seq=7, owner_scope="PERSON", owner_id="u1")
    assert again["applied"] == 0 and again["skipped"] == 1
    assert sync_pull.count_conflicts(db, owner_scope="PERSON", owner_id="u1") == 0


def test_local_unsynced_change_becomes_conflict_not_overwrite(db: Path) -> None:
    _insert_advice(db, "a1", status="proposed")
    outbox = SyncOutboxStore(db)
    outbox.enqueue_change(table_name="advice", row_id="a1", op="upsert",
                          payload={"id": "a1", "status": "proposed"},
                          owner_scope="PERSON", owner_id="u1")
    payload = {"rowId": "a1", "op": "upsert", "rev": 3, "serverSeq": 9,
               "payload": {"id": "a1", "status": "executed"}}
    result = sync_pull.apply_changes(db, stream="advice", items=_items(payload),
                                     next_seq=9, owner_scope="PERSON", owner_id="u1")
    assert result["conflicts"] == 1
    conflicts = sync_pull.list_conflicts(db, owner_scope="PERSON", owner_id="u1")
    assert conflicts[0]["kind"] == "content"
    assert conflicts[0]["cloud_payload"]["status"] == "executed"
    # 本机业务行没被云端快照覆盖
    conn = _conn(db)
    try:
        assert conn.execute("SELECT status FROM advice WHERE id='a1'").fetchone()[0] == "proposed"
    finally:
        conn.close()


def test_delete_leaves_tombstone_and_does_not_resurrect(db: Path) -> None:
    sync_pull.apply_changes(
        db, stream="advice", items=_items(
            {"rowId": "a2", "op": "delete", "rev": 4, "serverSeq": 10, "payload": {}}),
        next_seq=10, owner_scope="PERSON", owner_id="u1")
    conn = _conn(db)
    try:
        state = conn.execute(
            "SELECT deleted_at FROM sync_state WHERE table_name='advice' AND row_id='a2'"
            " AND owner_scope='PERSON' AND owner_id='u1'").fetchone()
        assert state is not None and state["deleted_at"]
    finally:
        conn.close()
    result = sync_pull.apply_changes(
        db, stream="advice", items=_items(
            {"rowId": "a2", "op": "upsert", "rev": 5, "serverSeq": 11,
             "payload": {"id": "a2"}}),
        next_seq=11, owner_scope="PERSON", owner_id="u1")
    assert result["applied"] == 0 and result["skipped"] == 1


def test_use_cloud_rejected_for_advice(db: Path) -> None:
    _insert_advice(db, "a1")
    SyncOutboxStore(db).enqueue_change(
        table_name="advice", row_id="a1", op="upsert", payload={"id": "a1"},
        owner_scope="PERSON", owner_id="u1")
    sync_pull.apply_changes(
        db, stream="advice", items=_items(
            {"rowId": "a1", "op": "upsert", "rev": 2, "serverSeq": 3,
             "payload": {"id": "a1", "status": "executed"}}),
        next_seq=3, owner_scope="PERSON", owner_id="u1")
    cid = sync_pull.list_conflicts(db, owner_scope="PERSON", owner_id="u1")[0]["id"]
    with pytest.raises(ValueError):
        sync_pull.resolve_conflict(db, cid, "use_cloud",
                                   owner_scope="PERSON", owner_id="u1")
    # 未裁决前冲突记录仍是未解决，前端不能把它当已处理
    assert sync_pull.count_conflicts(db, owner_scope="PERSON", owner_id="u1") == 1


def test_keep_local_requeues_and_closes_conflict(db: Path) -> None:
    _insert_advice(db, "a1")
    SyncOutboxStore(db).enqueue_change(
        table_name="advice", row_id="a1", op="upsert", payload={"id": "a1"},
        owner_scope="PERSON", owner_id="u1")
    sync_pull.apply_changes(
        db, stream="advice", items=_items(
            {"rowId": "a1", "op": "upsert", "rev": 2, "serverSeq": 3,
             "payload": {"id": "a1", "status": "executed"}}),
        next_seq=3, owner_scope="PERSON", owner_id="u1")
    cid = sync_pull.list_conflicts(db, owner_scope="PERSON", owner_id="u1")[0]["id"]
    sync_pull.resolve_conflict(db, cid, "keep_local",
                              owner_scope="PERSON", owner_id="u1", resolved_by="PERSON")
    assert sync_pull.count_conflicts(db, owner_scope="PERSON", owner_id="u1") == 0
    assert len(SyncOutboxStore(db).pending(owner_scope="PERSON", owner_id="u1")) >= 1


def test_resolve_is_owner_scoped(db: Path) -> None:
    _insert_advice(db, "a1")
    SyncOutboxStore(db).enqueue_change(
        table_name="advice", row_id="a1", op="upsert", payload={"id": "a1"},
        owner_scope="PERSON", owner_id="u1")
    sync_pull.apply_changes(
        db, stream="advice", items=_items(
            {"rowId": "a1", "op": "upsert", "rev": 2, "serverSeq": 3, "payload": {}}),
        next_seq=3, owner_scope="PERSON", owner_id="u1")
    cid = sync_pull.list_conflicts(db, owner_scope="PERSON", owner_id="u1")[0]["id"]
    with pytest.raises(ValueError):
        sync_pull.resolve_conflict(db, cid, "keep_local",
                                   owner_scope="PERSON", owner_id="u2")
    assert sync_pull.count_conflicts(db, owner_scope="PERSON", owner_id="u2") == 0


def test_bad_stream_rejected(db: Path) -> None:
    with pytest.raises(ValueError):
        sync_pull.apply_changes(db, stream="orders", items=[], next_seq=1,
                                owner_scope="PERSON", owner_id="u1")


# ---------------------------------------------------------------- 接口层

@pytest.fixture()
def client(db: Path):
    app = create_app()
    app.state.sync_outbox = SyncOutboxStore(db)
    app.state.settings = SimpleNamespace(data_dir=db.parent)
    return TestClient(app), db


def test_api_apply_and_cursor(client) -> None:
    http, path = client
    r = http.post("/api/local/sync/apply", headers=_OWNER_HEADERS, json={
        "stream": "advice", "nextSeq": 4,
        "items": [{"rowId": "a1", "op": "upsert", "rev": 1, "serverSeq": 4,
                   "payload": {"id": "a1"}}]})
    assert r.status_code == 200, r.text
    assert r.json()["applied"] == 1
    cur = http.get("/api/local/sync/cursor?stream=advice", headers=_OWNER_HEADERS)
    assert cur.json()["lastSeq"] == 4


def test_api_rejects_unknown_stream_and_bad_resolution(client) -> None:
    http, _ = client
    assert http.post("/api/local/sync/apply", headers=_OWNER_HEADERS,
                     json={"stream": "orders", "items": [], "nextSeq": 1}).status_code == 400
    assert http.post("/api/local/sync/conflicts/cf-nope/resolve", headers=_OWNER_HEADERS,
                     json={"resolution": "merge"}).status_code == 400


def test_api_stats_expose_conflicts(client) -> None:
    http, path = client
    _insert_advice(path, "a1")
    SyncOutboxStore(path).enqueue_change(
        table_name="advice", row_id="a1", op="upsert", payload={"id": "a1"},
        owner_scope="PERSON", owner_id="u1")
    http.post("/api/local/sync/apply", headers=_OWNER_HEADERS, json={
        "stream": "advice", "nextSeq": 2,
        "items": [{"rowId": "a1", "op": "upsert", "rev": 2, "serverSeq": 2, "payload": {}}]})
    stats = http.get("/api/local/sync-outbox/stats", headers=_OWNER_HEADERS).json()
    assert stats["conflicts"] == 1
    listed = http.get("/api/local/sync/conflicts", headers=_OWNER_HEADERS).json()
    assert listed["total"] == 1
    cid = listed["items"][0]["id"]
    done = http.post(f"/api/local/sync/conflicts/{cid}/resolve", headers=_OWNER_HEADERS,
                     json={"resolution": "keep_local"})
    assert done.status_code == 200 and done.json()["conflicts"] == 0


# ---------------------------------------------------------------- P5 策略云链接

@pytest.mark.asyncio
async def test_cloud_link_records_sync_state(db: Path) -> None:
    from quant_desk.strategy.models import StrategyCreate
    from quant_desk.strategy.service import StrategyService
    from quant_desk.strategy.store import StrategyStore

    svc = StrategyService(StrategyStore(db))
    s = await svc.create(StrategyCreate(name="A", code="x=1"))
    await svc.link_to_cloud(s.id, "778", 3)
    assert sync_pull.synced_rev_of(db, "strategy", s.id, "GUEST", "") == 3
    conn = _conn(db)
    try:
        row = conn.execute(
            "SELECT local_rev, synced_rev FROM sync_state WHERE table_name='strategy'"
            " AND row_id=? AND owner_scope='GUEST'", (s.id,)).fetchone()
        assert row["local_rev"] == 3 and row["synced_rev"] == 3
    finally:
        conn.close()


def test_cloud_link_conflict_is_not_overwritten(db: Path) -> None:
    """云端副本 rev 高于本次转存所基于的 rev：409 + 冲突记录，本地 rev 不回退。"""
    from types import SimpleNamespace as NS

    from quant_desk.strategy.store import StrategyStore
    from quant_desk.strategy.service import StrategyService

    app = create_app()
    svc = StrategyService(StrategyStore(db))
    app.state.strategy = svc
    app.state.strategy_store = svc.store
    app.state.settings = SimpleNamespace(data_dir=db.parent)
    http = TestClient(app)

    sid = svc.store.create(__import__(
        "quant_desk.strategy.models", fromlist=["StrategyCreate"]
    ).StrategyCreate(name="A", code="x=1")).id
    ok = http.post(f"/api/strategy/{sid}/cloud-link",
                   json={"cloud_id": "778", "rev": 5})
    assert ok.status_code == 200 and ok.json()["rev"] == 5
    stale = http.post(f"/api/strategy/{sid}/cloud-link",
                      json={"cloud_id": "778", "rev": 2})
    assert stale.status_code == 409
    assert stale.json()["detail"]["code"] == "SYNC_CONFLICT"
    assert sync_pull.count_conflicts(db, owner_scope="GUEST", owner_id="") == 1
    # 本地记录的 rev 没有被回写成 2
    assert svc.store.get(sid).rev == 5
    # 冲突里带双方版本，裁决界面才能解释"云端 5 / 本次 2"
    cf = sync_pull.list_conflicts(db, owner_scope="GUEST", owner_id="")[0]
    assert cf["cloud_payload"]["rev"] == 5 and cf["local_payload"]["rev"] == 2
