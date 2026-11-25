"""业务事件上云（P3）：业务行变更进 outbox 的桥与合并语义。

锁四件事：
1. 只有登录态（PERSON 且有 owner_id）的行才入队——单机/游客零出网；
2. 同一行连续改多次合并成**一条**未同步变更（云端只存最新快照，中间态无意义）；
3. 先是 upsert 后是 delete：合并时直接改写成 delete，不让云端先写后删；
4. AdviceStore 的创建/状态流转真的会触发钩子，且钩子异常不影响主写。
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from quant_desk.advice.models import AdviceCreate
from quant_desk.advice.store import AdviceStore
from quant_desk.local.business_sync import BusinessSyncBridge
from quant_desk.local.migration import run_migration
from quant_desk.local.sync_outbox import SyncOutboxStore


def _stores(tmp_path: Path) -> tuple[AdviceStore, SyncOutboxStore]:
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    return AdviceStore(db), SyncOutboxStore(db)


def _bridge(tmp_path: Path) -> tuple[BusinessSyncBridge, SyncOutboxStore]:
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    return BusinessSyncBridge(SyncOutboxStore(db)), SyncOutboxStore(db)


def test_guest_rows_never_leave_the_machine(tmp_path: Path):
    """AC：单机模式零出网——GUEST 行的变更不能进 outbox。"""
    bridge, _ = _bridge(tmp_path)
    assert bridge.emit_row("advice", "upsert",
                           {"id": "a1", "owner_scope": "GUEST", "owner_id": "",
                            "symbol": "600000"}) is False
    # 声明 PERSON 但没有 id：等同无主行，也不推（云端会 403 整批）
    assert bridge.emit_row("advice", "upsert",
                           {"id": "a2", "owner_scope": "PERSON", "owner_id": ""}) is False
    assert bridge.emit_row("advice", "upsert", {"id": "a3"}) is False


def test_person_row_enqueues_snapshot_without_owner_fields(tmp_path: Path):
    bridge, outbox = _bridge(tmp_path)
    assert bridge.emit_row("advice", "upsert", {
        "id": "a1", "owner_scope": "PERSON", "owner_id": "u1",
        "symbol": "600000", "status": "proposed"}) is True

    row = outbox.pending(owner_scope="PERSON", owner_id="u1", business_only=True)[0]
    assert row["table_name"] == "advice"
    assert row["row_id"] == "a1"
    assert row["op"] == "upsert"
    assert row["event_type"] == "advice_upsert"
    payload = json.loads(row["payload_json"])
    assert payload["symbol"] == "600000"
    # 归属由 token 派生：payload 里出现 owner 字段会被云端 403 拒整批
    assert "owner_id" not in payload and "owner_scope" not in payload


def test_repeat_updates_coalesce_into_one_pending_row(tmp_path: Path):
    bridge, outbox = _bridge(tmp_path)
    for status in ("proposed", "approved", "executed"):
        bridge.emit_row("advice", "upsert", {
            "id": "a1", "owner_scope": "PERSON", "owner_id": "u1", "status": status})
    rows = outbox.pending(owner_scope="PERSON", owner_id="u1", business_only=True)
    assert len(rows) == 1
    assert json.loads(rows[0]["payload_json"])["status"] == "executed"
    assert int(rows[0]["rev"]) == 3      # 合并次数留痕，便于排障时知道改了几回


def test_delete_after_upsert_rewrites_the_pending_row(tmp_path: Path):
    bridge, outbox = _bridge(tmp_path)
    bridge.emit_row("advice", "upsert", {
        "id": "a1", "owner_scope": "PERSON", "owner_id": "u1", "status": "proposed"})
    assert bridge.emit_delete("advice", "a1", owner_scope="PERSON", owner_id="u1") is False
    rows = outbox.pending(owner_scope="PERSON", owner_id="u1", business_only=True)
    assert len(rows) == 1
    assert rows[0]["op"] == "delete"
    assert rows[0]["event_type"] == "advice_delete"
    assert json.loads(rows[0]["payload_json"])["_deleted"] is True


def test_business_and_order_streams_are_separated(tmp_path: Path):
    """两条补传通路的请求体契约不同：混批必被云端整批拒。"""
    bridge, outbox = _bridge(tmp_path)
    outbox.enqueue(event_type="order_placed", client_order_id="gl-1",
                   payload={"symbol": "600000"}, channel="fqgate",
                   owner_scope="PERSON", owner_id="u1")
    bridge.emit_row("advice", "upsert", {
        "id": "a1", "owner_scope": "PERSON", "owner_id": "u1"})

    business = outbox.pending(owner_scope="PERSON", owner_id="u1", business_only=True)
    orders = outbox.pending(owner_scope="PERSON", owner_id="u1", order_only=True)
    assert [r["table_name"] for r in business] == ["advice"]
    assert [r["client_order_id"] for r in orders] == ["gl-1"]


def test_advice_store_emits_on_create_and_status_change(tmp_path: Path):
    store, outbox = _stores(tmp_path)
    store.on_change = BusinessSyncBridge(outbox).emit_row

    advice = store.create(
        AdviceCreate(symbol="600000", market="USHA", side="buy", qty=100,
                     price_ref=10.0, thesis="放量突破", confidence="medium",
                     evidence={"k": "v"}),
        owner_scope="PERSON", owner_id="u1")
    rows = outbox.pending(owner_scope="PERSON", owner_id="u1", business_only=True)
    assert len(rows) == 1

    assert store.update_status(advice.id, "approved", decided_at="2026-11-25T10:00:00",
                              owner_scope="PERSON", owner_id="u1") is True
    rows = outbox.pending(owner_scope="PERSON", owner_id="u1", business_only=True)
    assert len(rows) == 1                       # 合并，不是两条
    payload = json.loads(rows[0]["payload_json"])
    assert payload["status"] == "approved"
    assert payload["id"] == advice.id


def test_hook_failure_does_not_break_the_write(tmp_path: Path):
    """同步是旁路：钩子炸了，建议也必须写成功（回滚主业务是不可接受的）。"""
    store, _ = _stores(tmp_path)

    def boom(*_a, **_k):
        raise RuntimeError("bridge down")

    store.on_change = boom
    advice = store.create(
        AdviceCreate(symbol="000001", market="USZA", side="buy", qty=10,
                     thesis="t", confidence="low", evidence={}),
        owner_scope="PERSON", owner_id="u1")
    assert store.get(advice.id) is not None


def test_business_rows_are_owner_scoped(tmp_path: Path):
    """A 账号的业务事件不能被 B 账号的补传通路取走。"""
    bridge, outbox = _bridge(tmp_path)
    bridge.emit_row("advice", "upsert",
                    {"id": "a1", "owner_scope": "PERSON", "owner_id": "userA"})
    assert outbox.pending(owner_scope="PERSON", owner_id="userB", business_only=True) == []
    assert len(outbox.pending(owner_scope="PERSON", owner_id="userA",
                              business_only=True)) == 1


def test_purge_synced_also_cleans_business_rows(tmp_path: Path):
    """已同步的业务事件与成交回执同款清理，不额外占用本地空间。"""
    bridge, outbox = _bridge(tmp_path)
    bridge.emit_row("advice", "upsert", {"id": "a1", "owner_scope": "PERSON",
                                        "owner_id": "u1"})
    row = outbox.pending(business_only=True)[0]
    outbox.mark_synced(row["id"])
    db = outbox._db_path  # noqa: SLF001
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("UPDATE sync_outbox SET synced_at='2020-01-01T00:00:00' WHERE id=?",
                     (row["id"],))
        conn.commit()
    finally:
        conn.close()
    assert outbox.purge_synced(retention_days=30) == 1



def test_stats_separate_order_and_business_streams(tmp_path: Path):
    """状态卡的口径：成交卡只显示成交笔数，业务事件不能算进"待补传的成交"。"""
    bridge, outbox = _bridge(tmp_path)
    outbox.enqueue(event_type="order_placed", client_order_id="gl-1",
                   payload={"symbol": "600000"}, channel="fqgate",
                   owner_scope="PERSON", owner_id="u1")
    bridge.emit_row("advice", "upsert", {"id": "a1", "owner_scope": "PERSON",
                                        "owner_id": "u1"})

    assert outbox.stats(owner_scope="PERSON", owner_id="u1", order_only=True)["pending"] == 1
    assert outbox.stats(owner_scope="PERSON", owner_id="u1", business_only=True)["pending"] == 1
    assert outbox.stats()["pending"] == 2
