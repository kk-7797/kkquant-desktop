"""outbox 接口层测试：403 分流 blocked（AC-13）与 IF-16 解除阻塞。

store 层的状态机在 tests/test_sync_outbox.py 里锁；这里只锁接口契约：
- ``/fail`` 带 ``http_status=403`` 走阻塞分支（不累加 attempts），其余走退避；
- ``/pending`` 默认不带 blocked，``include_blocked=1`` 才露出；
- ``/unblock`` 只放行"当前归属且确实阻塞"的 entry，别的一律 skipped；
- 解除只回 pending、不触发推送。

用法：TestClient 不进入 lifespan（不起真实引擎），只把 ``sync_outbox`` 与
``settings`` 塞进 ``app.state``——端点读的就是这两样。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.local.migration import run_migration
from quant_desk.local.sync_outbox import SyncOutboxStore

_OWNER_HEADERS = {"X-Owner-Scope": "ACCOUNT", "X-Owner-Id": "u1"}


@pytest.fixture()
def client(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    store = SyncOutboxStore(db)
    app = create_app()
    app.state.sync_outbox = store
    app.state.settings = SimpleNamespace(data_dir=tmp_path)
    return TestClient(app), store


def _enqueue(store: SyncOutboxStore, coid: str, owner_id: str = "u1") -> str:
    store.enqueue(client_order_id=coid,
                  payload={"symbol": "600000", "side": "buy", "qty": 100},
                  channel="fqgate", owner_scope="PERSON", owner_id=owner_id)
    rows = store.pending(owner_scope="PERSON", owner_id=owner_id)
    return [r["id"] for r in rows if r["client_order_id"] == coid][0]


def test_fail_403_blocks_instead_of_backoff(client):
    tc, store = client
    entry_id = _enqueue(store, "gl-403")
    resp = tc.post("/api/local/sync-outbox/fail",
                   headers=_OWNER_HEADERS,
                   json={"entry_ids": [entry_id], "error": "OWNER_MISMATCH",
                         "http_status": 403, "error_code": "OWNER_MISMATCH"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["blocked"] == 1
    assert body["marked"] == 0
    assert body["failed"] == 0        # 阻塞不算失败：失败计数不能涨
    assert body["retrying"] == 0

    # 行本身：attempts 保持 0，next_retry_at 为空，不可自愈
    row = store.pending(include_blocked=True)[0]
    assert row["blocked_reason"] == "OWNER_MISMATCH"
    assert int(row["attempts"]) == 0
    assert row["next_retry_at"] is None


def test_fail_without_403_still_backs_off(client):
    tc, store = client
    entry_id = _enqueue(store, "gl-500")
    body = tc.post("/api/local/sync-outbox/fail",
                   headers=_OWNER_HEADERS,
                   json={"entry_ids": [entry_id], "error": "gateway 503",
                         "http_status": 500}).json()
    assert body["marked"] == 1
    assert body["blocked"] == 0
    assert body["failed"] == 1
    assert body["retrying"] == 1


def test_pending_excludes_blocked_until_asked(client):
    tc, store = client
    blocked_id = _enqueue(store, "gl-bk")
    _enqueue(store, "gl-live")
    tc.post("/api/local/sync-outbox/fail", headers=_OWNER_HEADERS,
            json={"entry_ids": [blocked_id], "error": "x", "http_status": 403})

    default_ids = {r["id"] for r in tc.get("/api/local/sync-outbox/pending",
                                           headers=_OWNER_HEADERS).json()["items"]}
    assert blocked_id not in default_ids
    with_blocked = {r["id"] for r in tc.get(
        "/api/local/sync-outbox/pending", headers=_OWNER_HEADERS,
        params={"include_blocked": 1}).json()["items"]}
    assert blocked_id in with_blocked


def test_unblock_returns_entry_to_queue(client):
    tc, store = client
    entry_id = _enqueue(store, "gl-ub")
    tc.post("/api/local/sync-outbox/fail", headers=_OWNER_HEADERS,
            json={"entry_ids": [entry_id], "error": "OWNER_MISMATCH",
                  "http_status": 403})

    body = tc.post("/api/local/sync-outbox/unblock", headers=_OWNER_HEADERS,
                   json={"entry_ids": [entry_id], "reason": "切回正确账号"}).json()
    assert body["ok"] is True
    assert body["unblocked"] == 1
    assert body["not_blocked"] == []
    assert body["blocked"] == 0
    assert body["pending"] == 1

    # 解除后再进补传通路（ready 取批能拿到），但没有任何"立即推送"动作
    ready = tc.get("/api/local/sync-outbox/pending", headers=_OWNER_HEADERS,
                   params={"ready": 1}).json()["items"]
    assert [r["id"] for r in ready] == [entry_id]

    # 幂等：重复解除 0 行、不报错
    again = tc.post("/api/local/sync-outbox/unblock", headers=_OWNER_HEADERS,
                    json={"entry_ids": [entry_id]}).json()
    assert again["unblocked"] == 0
    assert again["not_blocked"] == [entry_id]


def test_unblock_rejects_other_owner_and_unblocked_entries(client):
    """归属校验：A 不能解除 B 的阻塞，也不能对未阻塞行"解除"（会把 attempts 清零）。"""
    tc, store = client
    mine = _enqueue(store, "gl-mine")
    other = _enqueue(store, "gl-other", owner_id="u2")
    store.mark_blocked([other], "OWNER_MISMATCH")
    tc.post("/api/local/sync-outbox/fail", headers=_OWNER_HEADERS,
            json={"entry_ids": [mine], "error": "x", "http_status": 403})

    body = tc.post("/api/local/sync-outbox/unblock", headers=_OWNER_HEADERS,
                   json={"entry_ids": [other, mine]}).json()
    assert body["unblocked"] == 1           # 只有 mine
    assert body["not_blocked"] == [other]
    assert store.stats(owner_scope="PERSON", owner_id="u2")["blocked"] == 1


def test_unblock_writes_audit_row(client):
    tc, store = client
    entry_id = _enqueue(store, "gl-audit")
    tc.post("/api/local/sync-outbox/fail", headers=_OWNER_HEADERS,
            json={"entry_ids": [entry_id], "error": "x", "http_status": 403})
    tc.post("/api/local/sync-outbox/unblock", headers=_OWNER_HEADERS,
            json={"entry_ids": [entry_id], "reason": "人工核实"})

    db = store._db_path  # noqa: SLF001 - 测试要读同一库
    conn = sqlite3.connect(str(db))
    try:
        rows = conn.execute(
            "SELECT action FROM local_audit WHERE action = 'unblock'").fetchall()
    finally:
        conn.close()
    assert len(rows) == 1


def test_pending_and_stats_split_business_from_orders(client):
    """两条补传通路的请求体契约不同：接口必须能按通路取值，不能混批。"""
    tc, store = client
    _enqueue(store, "gl-order")
    store.enqueue_change(table_name="advice", row_id="adv-1", op="upsert",
                         payload={"id": "adv-1", "status": "approved"},
                         owner_scope="PERSON", owner_id="u1")

    orders = tc.get("/api/local/sync-outbox/pending", headers=_OWNER_HEADERS,
                    params={"order": 1}).json()
    business = tc.get("/api/local/sync-outbox/pending", headers=_OWNER_HEADERS,
                      params={"business": 1}).json()
    assert {r["table_name"] for r in orders["items"]} == {"trade_order"}
    assert {r["table_name"] for r in business["items"]} == {"advice"}

    assert tc.get("/api/local/sync-outbox/stats", headers=_OWNER_HEADERS,
                  params={"order": 1}).json()["pending"] == 1
    assert tc.get("/api/local/sync-outbox/stats", headers=_OWNER_HEADERS,
                  params={"business": 1}).json()["pending"] == 1
