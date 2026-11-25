"""本地成交回执 outbox 测试（双模式账本同步第一刀）。

DoD：
- 同一 `(event_type, client_order_id)` 重复入队只落一行（幂等，防重复补传）；
- 无 client_order_id 不入队；
- 按 owner_scope/owner_id 隔离，A 账号看不到 B 账号的待补传；
- pending/failed 计数正确；mark_synced 后不再出现在 pending；
- 新库（v1 建表已带列）与老库（v8 ALTER 补列）都能建出完整结构。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from quant_desk.local.migration import run_migration
from quant_desk.local.sync_outbox import (
    EVENT_ORDER_CANCELLED, EVENT_ORDER_PLACED, SyncOutboxStore)


def _db(tmp_path: Path) -> Path:
    """跑一遍迁移拿到带完整 sync_outbox 结构的库。"""
    db = tmp_path / "outbox.sqlite3"
    run_migration(db)
    return db


def _store(tmp_path: Path) -> SyncOutboxStore:
    return SyncOutboxStore(_db(tmp_path))


def _enqueue(store: SyncOutboxStore, coid: str, **kw):
    base = dict(client_order_id=coid,
                payload={"symbol": "600000", "side": "buy", "qty": 100},
                channel="fqgate")
    base.update(kw)
    return store.enqueue(**base)


def test_columns_present_after_migration(tmp_path: Path):
    db = _db(tmp_path)
    conn = sqlite3.connect(str(db))
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(sync_outbox)")}
    finally:
        conn.close()
    assert {"event_type", "client_order_id", "channel", "payload_json",
            "owner_scope", "owner_id", "attempts", "last_error",
            "strategy_id", "created_at", "synced_at"} <= cols


def test_strategy_id_is_stored_on_row(tmp_path: Path):
    """v11：策略归属写进独立列，补传门控才能按策略查询。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-strat", strategy_id="s-1")
    row = store.pending()[0]
    assert row["strategy_id"] == "s-1"
    # 归属键只落在独立列：payload 保持券商回执原样，不改写对账口径
    assert '"strategy_id"' not in row["payload_json"]


def test_pending_gate_by_strategy_ids(tmp_path: Path):
    """补传白名单：只交出已转存策略的回执；空列表 = 一条都不交。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-linked", strategy_id="s-linked")
    _enqueue(store, "gl-local", strategy_id="s-local")
    _enqueue(store, "gl-null")  # 历史行 / 查不到归属
    rows = store.pending(strategy_ids=["s-linked"])
    assert [r["client_order_id"] for r in rows] == ["gl-linked"]
    # 空列表是硬边界：宁可什么都不传，也不能把未转存策略的成交写进云端
    assert store.pending(strategy_ids=[]) == []
    # 不传参数保持原语义（明细展示/对账仍可看全量）
    assert len(store.pending()) == 3


def test_stats_local_only_count(tmp_path: Path):
    store = _store(tmp_path)
    _enqueue(store, "gl-linked", strategy_id="s-linked")
    _enqueue(store, "gl-local", strategy_id="s-local")
    _enqueue(store, "gl-null")
    stats = store.stats(linked_strategy_ids=["s-linked"])
    assert stats["pending"] == 3
    assert stats["local_only"] == 2
    # 一条策略都没转存：全部待补传都只留本机
    assert store.stats(linked_strategy_ids=[])["local_only"] == 3
    # 不关心数据域的调用方：local_only 恒为 0，既有语义不变
    assert store.stats()["local_only"] == 0
    # 已同步的条目不计入 local_only
    linked_row = store.pending(strategy_ids=["s-linked"])[0]
    store.mark_synced(linked_row["id"])
    assert store.stats(linked_strategy_ids=["s-linked"])["local_only"] == 2


def test_enqueue_twice_is_idempotent(tmp_path: Path):
    store = _store(tmp_path)
    assert _enqueue(store, "gl-aaa") is True
    assert _enqueue(store, "gl-aaa") is False
    rows = store.pending()
    assert len(rows) == 1
    assert rows[0]["client_order_id"] == "gl-aaa"
    assert rows[0]["event_type"] == EVENT_ORDER_PLACED


def test_cancel_event_is_separate_from_place(tmp_path: Path):
    """撤单与下单是不同 event_type，同 coid 可各入队一次，互不覆盖。"""
    store = _store(tmp_path)
    assert _enqueue(store, "gl-same") is True
    assert _enqueue(store, "gl-same", event_type=EVENT_ORDER_CANCELLED,
                    payload={"state": "cancelled", "side": "buy", "qty": 100}) is True
    rows = store.pending()
    assert len(rows) == 2
    by_type = {r["event_type"]: r for r in rows}
    assert by_type[EVENT_ORDER_PLACED]["op"] == "place"
    assert by_type[EVENT_ORDER_CANCELLED]["op"] == "cancel"


def test_blank_coid_is_skipped(tmp_path: Path):
    store = _store(tmp_path)
    assert _enqueue(store, "   ") is False
    assert store.pending() == []


def test_payload_roundtrip(tmp_path: Path):
    store = _store(tmp_path)
    _enqueue(store, "gl-bbb", payload={"symbol": "000001", "qty": 200,
                                       "price": "10.50", "advice_id": "a-1"})
    row = store.pending()[0]
    assert '"symbol":"000001"' in row["payload_json"]
    assert row["channel"] == "fqgate"


def test_owner_isolation(tmp_path: Path):
    store = _store(tmp_path)
    _enqueue(store, "gl-a", owner_scope="PERSON", owner_id="userA")
    _enqueue(store, "gl-b", owner_scope="PERSON", owner_id="userB")
    _enqueue(store, "gl-guest", owner_scope="GUEST")

    a = store.pending(owner_scope="PERSON", owner_id="userA")
    assert [r["client_order_id"] for r in a] == ["gl-a"]
    b = store.pending(owner_scope="PERSON", owner_id="userB")
    assert [r["client_order_id"] for r in b] == ["gl-b"]
    guest = store.pending(owner_scope="GUEST")
    assert [r["client_order_id"] for r in guest] == ["gl-guest"]


def test_update_payload_merges_truth(tmp_path: Path):
    """成交真值回填：合并进 payload，不影响其它字段。"""
    import json
    store = _store(tmp_path)
    _enqueue(store, "gl-eee", payload={"symbol": "600000", "side": "buy",
                                       "qty": 100, "state": "submitted_unconfirmed"})
    row = store.pending()[0]
    assert store.update_payload(row["id"], {
        "state": "filled", "fill_price": 10.5, "fill_qty": 100}) is True
    updated = store.pending()[0]
    payload = json.loads(updated["payload_json"])
    assert payload["state"] == "filled"
    assert payload["fill_price"] == 10.5
    assert payload["fill_qty"] == 100
    # 原有字段保留
    assert payload["symbol"] == "600000"


def test_update_payload_skips_synced(tmp_path: Path):
    """已同步的条目不再改 payload，避免账本与本地口径漂移。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-fff")
    row = store.pending()[0]
    store.mark_synced(row["id"])
    assert store.update_payload(row["id"], {"state": "filled"}) is False


def test_mark_synced_removes_from_pending(tmp_path: Path):
    store = _store(tmp_path)
    _enqueue(store, "gl-ccc")
    row = store.pending()[0]
    assert store.mark_synced(row["id"]) is True
    assert store.pending() == []
    # 重复标记返回 False（幂等）
    assert store.mark_synced(row["id"]) is False


def test_purge_synced_keeps_pending_and_failed(tmp_path: Path):
    """清理只动已同步行：待补传/失败重试行必须原样保留。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-old")
    old_id = store.pending()[0]["id"]
    store.mark_synced(old_id)
    _enqueue(store, "gl-pending")
    _enqueue(store, "gl-failed")
    failed_id = [r for r in store.pending() if r["client_order_id"] == "gl-failed"][0]["id"]
    store.mark_failed(failed_id, "network down")

    # 把已同步时间改成很远以前，时间窗策略才会命中
    conn = sqlite3.connect(str(_db(tmp_path)))
    try:
        conn.execute("UPDATE sync_outbox SET synced_at = '2020-01-01T00:00:00' WHERE id = ?",
                     (old_id,))
        conn.commit()
    finally:
        conn.close()

    assert store.purge_synced(retention_days=30) == 1
    stats = store.stats()
    assert stats["synced"] == 0
    assert stats["pending"] == 2
    assert stats["failed"] == 1
    assert {r["client_order_id"] for r in store.pending()} == {"gl-pending", "gl-failed"}


def test_purge_synced_caps_row_count(tmp_path: Path):
    """时间窗内也要有数量上限：保留最新的 keep_latest 条已同步行。"""
    store = _store(tmp_path)
    for i in range(5):
        _enqueue(store, f"gl-cap-{i}")
    for i, row in enumerate(store.pending()):
        store.mark_synced(row["id"])
        conn = sqlite3.connect(str(_db(tmp_path)))
        try:
            conn.execute("UPDATE sync_outbox SET synced_at = ? WHERE id = ?",
                         (f"2026-11-19T00:00:0{i}", row["id"]))
            conn.commit()
        finally:
            conn.close()

    assert store.purge_synced(retention_days=3650, keep_latest=2) == 3
    assert store.stats()["synced"] == 2


def test_mark_failed_sets_backoff_window(tmp_path: Path):
    """失败后写退避窗口：ready_only 拿不到它，但全量与失败计数仍可见。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-retry")
    entry = store.pending()[0]
    store.mark_failed(entry["id"], "cloud down")

    row = store.pending()[0]
    assert row["attempts"] == 1
    assert row["last_error"] == "cloud down"
    assert row["next_retry_at"]
    # 补传通路（ready_only）跳过窗口内条目，明细通路（全量）仍能看到
    assert store.pending(ready_only=True) == []
    stats = store.stats()
    assert stats["pending"] == 1
    assert stats["failed"] == 1
    assert stats["retrying"] == 1
    # 最早重试时间：给前端渲染"约 N 分钟后重试"
    assert stats["earliest_retry_at"] == row["next_retry_at"]


def test_backoff_expires_and_backlog_returns(tmp_path: Path):
    store = _store(tmp_path)
    _enqueue(store, "gl-ready")
    entry = store.pending()[0]
    store.mark_failed(entry["id"], "cloud down")

    conn = sqlite3.connect(str(_db(tmp_path)))
    try:
        conn.execute("UPDATE sync_outbox SET next_retry_at = '2020-01-01T00:00:00'")
        conn.commit()
    finally:
        conn.close()

    assert len(store.pending(ready_only=True)) == 1
    assert store.stats()["retrying"] == 0


def test_mark_failed_many_and_synced_clears_backoff(tmp_path: Path):
    store = _store(tmp_path)
    for coid in ("gl-m1", "gl-m2"):
        _enqueue(store, coid)
    ids = [r["id"] for r in store.pending()]
    assert store.mark_failed_many(ids, "gateway 503") == 2
    assert store.stats()["failed"] == 2
    assert store.stats()["retrying"] == 2

    store.mark_synced(ids[0])
    synced_row = [r for r in store.pending() if r["id"] == ids[0]]
    assert synced_row == []
    assert store.stats()["pending"] == 1
    assert store.stats()["retrying"] == 1


def test_backoff_grows_exponentially_and_caps():
    from quant_desk.local.sync_outbox import _retry_backoff_seconds
    assert _retry_backoff_seconds(1) == 60
    assert _retry_backoff_seconds(2) == 180
    assert _retry_backoff_seconds(3) == 540
    assert _retry_backoff_seconds(5) == 3600
    assert _retry_backoff_seconds(99) == 3600


def test_skip_and_unskip(tmp_path: Path):
    """跳过：pending/ready_only 都不再返回；恢复：回到待补传队列。"""
    store = _store(tmp_path)
    for coid in ("gl-s1", "gl-s2", "gl-s3"):
        _enqueue(store, coid)
    ids = {r["client_order_id"]: r["id"] for r in store.pending()}

    assert store.mark_skipped([ids["gl-s1"], ids["gl-s2"]], "脏回执") == 2
    # pending（含 ready_only）都不再返回跳过行，也不计入 pending/failed/retrying
    assert {r["client_order_id"] for r in store.pending()} == {"gl-s3"}
    assert {r["client_order_id"] for r in store.pending(ready_only=True)} == {"gl-s3"}
    stats = store.stats()
    assert stats["pending"] == 1
    assert stats["skipped"] == 2
    assert stats["retrying"] == 0

    # 失败过的行被跳过：attempts 留痕但不再计入 failed
    store.mark_failed(ids["gl-s3"], "cloud down")
    store.mark_skipped([ids["gl-s3"]], "算了不要了")
    stats = store.stats()
    assert stats["failed"] == 0
    assert stats["skipped"] == 3

    # 恢复后回到待补传（gl-s2 / gl-s3 仍是跳过态）
    assert store.unskip([ids["gl-s1"]]) == 1
    stats = store.stats()
    assert stats["skipped"] == 2
    assert stats["pending"] == 1
    assert {r["client_order_id"] for r in store.pending(ready_only=True)} == {"gl-s1"}


def test_purge_synced_is_owner_scoped(tmp_path: Path):
    """owner 隔离：A 账号触发清理不动 B 账号的本地追溯窗口。"""
    store = _store(tmp_path)
    for oid, coid in (("u1", "gl-u1"), ("u2", "gl-u2")):
        assert _enqueue(store, coid, owner_scope="PERSON", owner_id=oid) is True
        row = [r for r in store.pending(owner_scope="PERSON", owner_id=oid)
               if r["client_order_id"] == coid][0]
        store.mark_synced(row["id"])
        conn = sqlite3.connect(str(_db(tmp_path)))
        try:
            conn.execute("UPDATE sync_outbox SET synced_at = '2020-01-01T00:00:00'"
                         " WHERE client_order_id = ?", (coid,))
            conn.commit()
        finally:
            conn.close()

    assert store.purge_synced(retention_days=30,
                              owner_scope="PERSON", owner_id="u1") == 1
    assert store.stats()["synced"] == 1  # u2 的行原样保留
    assert store.purge_synced(retention_days=30,
                              owner_scope="PERSON", owner_id="u1") == 0


def test_mark_failed_and_stats(tmp_path: Path):
    store = _store(tmp_path)
    _enqueue(store, "gl-ddd")
    row = store.pending()[0]
    store.mark_failed(row["id"], "network down")
    stats = store.stats()
    assert stats["pending"] == 1
    assert stats["failed"] == 1
    assert stats["synced"] == 0

    store.mark_synced(row["id"])
    stats = store.stats()
    assert stats["pending"] == 0
    assert stats["synced"] == 1
    # synced 后 failed 不再计入（口径：未同步且尝试过才算失败）
    assert stats["failed"] == 0


def test_enqueue_writes_biz_key_and_payload_hash(tmp_path: Path):
    """v11 新增三列：幂等键落 biz_key、内容摘要落 payload_hash（冲突检测用）。"""
    import hashlib
    store = _store(tmp_path)
    assert _enqueue(store, "gl-hash", payload={"symbol": "600000", "qty": 100}) is True
    row = store.pending()[0]
    assert row["biz_key"] == "gl-hash"
    assert int(row["rev"]) == 1
    expected = hashlib.sha256(row["payload_json"].encode("utf-8")).hexdigest()
    assert row["payload_hash"] == expected
    assert row["blocked_reason"] is None


def test_mark_blocked_exits_queue_without_attempts(tmp_path: Path):
    """AC-13：403 归属错配 → blocked，不累加 attempts、不退避、不参与补传。"""
    store = _store(tmp_path)
    for coid in ("gl-bk1", "gl-bk2", "gl-ok"):
        _enqueue(store, coid)
    ids = {r["client_order_id"]: r["id"] for r in store.pending()}

    assert store.mark_blocked([ids["gl-bk1"], ids["gl-bk2"]], "OWNER_MISMATCH") == 2

    stats = store.stats()
    assert stats["blocked"] == 2
    assert stats["pending"] == 1
    assert stats["failed"] == 0          # 阻塞不是失败：不污染失败计数
    assert stats["retrying"] == 0        # 也不写退避窗口
    # 自动补传通路拿不到 blocked，明细默认也拿不到（要显式 include_blocked）
    assert {r["client_order_id"] for r in store.pending(ready_only=True)} == {"gl-ok"}
    assert {r["client_order_id"] for r in store.pending()} == {"gl-ok"}
    blocked = store.pending(include_blocked=True)
    row = [r for r in blocked if r["client_order_id"] == "gl-bk1"][0]
    assert row["blocked_reason"] == "OWNER_MISMATCH"
    assert int(row["attempts"]) == 0
    assert row["next_retry_at"] is None


def test_unblock_returns_to_pending(tmp_path: Path):
    """IF-16：解除阻塞只回 pending，不立即推送；重复解除幂等（0 行）。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-ub")
    entry = store.pending()[0]
    store.mark_blocked([entry["id"]], "OWNER_MISMATCH")
    assert store.stats()["blocked"] == 1

    assert store.unblock([entry["id"]]) == 1
    stats = store.stats()
    assert stats["blocked"] == 0
    assert stats["pending"] == 1
    assert store.pending(ready_only=True)[0]["id"] == entry["id"]
    # 再解除：行已不在 blocked，更新 0 行（幂等）
    assert store.unblock([entry["id"]]) == 0


def test_blocked_then_failed_again_stays_out_of_queue(tmp_path: Path):
    """解除后再次 403 会重新 blocked，attempts 仍不累加（不来回刷退避）。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-again")
    entry = store.pending()[0]
    store.mark_blocked([entry["id"]], "OWNER_MISMATCH")
    store.unblock([entry["id"]])
    store.mark_blocked([entry["id"]], "OWNER_MISMATCH")
    row = store.pending(include_blocked=True)[0]
    assert row["blocked_reason"] == "OWNER_MISMATCH"
    assert int(row["attempts"]) == 0
    assert store.stats()["blocked"] == 1


def test_blocked_is_owner_scoped(tmp_path: Path):
    """A 账号的阻塞不拖累 B 账号的计数（同一 sqlite 多账号共存）。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-a", owner_scope="PERSON", owner_id="userA")
    _enqueue(store, "gl-b", owner_scope="PERSON", owner_id="userB")
    a_id = store.pending(owner_scope="PERSON", owner_id="userA")[0]["id"]
    store.mark_blocked([a_id], "OWNER_MISMATCH")

    assert store.stats(owner_scope="PERSON", owner_id="userA")["blocked"] == 1
    b_stats = store.stats(owner_scope="PERSON", owner_id="userB")
    assert b_stats["blocked"] == 0
    assert b_stats["pending"] == 1


def test_mark_synced_clears_blocked_reason(tmp_path: Path):
    """人工处理完外部原因后直接 ack：阻塞位必须清掉，否则统计里留下幽灵行。"""
    store = _store(tmp_path)
    _enqueue(store, "gl-fix")
    entry = store.pending()[0]
    store.mark_blocked([entry["id"]], "OWNER_MISMATCH")
    assert store.mark_synced(entry["id"]) is True
    stats = store.stats()
    assert stats["blocked"] == 0
    assert stats["synced"] == 1
