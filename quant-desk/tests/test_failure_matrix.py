"""P8 故障矩阵的部分可自动化项：5xx / 429 退避、磁盘满不入主链路。

401/403 的分级在前端（``outboxBlocked.spec.ts``）与接口（``test_sync_outbox_api.py``）
已经锁过，这里补剩下的：
- 5xx / 429 一律走"记失败 + 指数退避"，不进 blocked、不丢行；
- 磁盘满/写库失败时，补传入队异常必须被吞掉——已经成交的单不能因为账本同步
  写不进去而变成"下单失败"（6.1 的 fail-safe：入队失败只告警不回滚）。
MySQL 不可用属云端侧故障（从客户端看就是 5xx），本仓只能验证这一侧的映射。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from quant_desk.api.app import _enqueue_sync_order, create_app
from quant_desk.local.migration import run_migration
from quant_desk.local.sync_outbox import SyncOutboxStore

_OWNER = {"X-Owner-Scope": "ACCOUNT", "X-Owner-Id": "u1"}


@pytest.fixture()
def client(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    store = SyncOutboxStore(db)
    app = create_app()
    app.state.sync_outbox = store
    app.state.settings = SimpleNamespace(data_dir=tmp_path)
    return TestClient(app), store, db


def _entry_id(store: SyncOutboxStore, coid: str) -> str:
    store.enqueue(client_order_id=coid, payload={"symbol": "600000", "side": "buy", "qty": 100},
                  channel="fqgate", owner_scope="PERSON", owner_id="u1")
    return [r["id"] for r in store.pending() if r["client_order_id"] == coid][0]


@pytest.mark.parametrize("status", [500, 502, 503, 504, 429])
def test_5xx_and_429_back_off_without_blocking(client, status):
    tc, store, _db = client
    entry_id = _entry_id(store, f"gl-{status}")
    resp = tc.post("/api/local/sync-outbox/fail", headers=_OWNER,
                   json={"entry_ids": [entry_id], "error": f"HTTP {status}",
                         "http_status": status})
    assert resp.status_code == 200
    body = resp.json()
    assert body["marked"] == 1
    assert body.get("blocked", 0) == 0

    row = store.pending()[0]
    assert int(row["attempts"]) == 1          # 记一次失败，等退避窗口
    assert row["next_retry_at"] is not None   # 不是"立刻重试"，避免打爆云端
    assert row["blocked_reason"] is None      # 5xx/429 可自愈，不进 blocked


def _retry_delta_seconds(row) -> float:
    from datetime import datetime

    return (datetime.strptime(row["next_retry_at"], "%Y-%m-%dT%H:%M:%S")
            - datetime.now()).total_seconds()


@pytest.mark.parametrize("hinted,low,high", [
    (1800, 1600, 2000),       # 云端要求 30 分钟：明显长于本地 1 分钟窗口，采信云端
    (30, 0, 120),             # 云端说 30 秒：不短于本地基准 60 秒
    (9999999, 86000, 86600),  # 离谱值按 24h 封顶，不把行卡死
])
def test_retry_after_is_respected_and_capped(client, hinted, low, high):
    tc, store, _db = client
    entry_id = _entry_id(store, f"gl-ra-{hinted}")
    resp = tc.post("/api/local/sync-outbox/fail", headers=_OWNER,
                   json={"entry_ids": [entry_id], "error": "HTTP 429",
                         "http_status": 429, "retry_after": hinted})
    assert resp.status_code == 200
    row = store.pending()[0]
    assert low <= _retry_delta_seconds(row) <= high


def test_enqueue_failure_does_not_break_placed_order():
    """磁盘满/写库失败：入队抛异常必须被吞掉（成交已经发生，不能报下单失败）。"""

    class _BoomStore:
        def enqueue(self, **_kwargs):
            raise sqlite3.OperationalError("database or disk is full")

    app = FastAPI()
    app.state.sync_outbox = _BoomStore()
    app.state.accounts = None
    owner = SimpleNamespace(owner_scope="ACCOUNT", owner_id="u1")

    # 不抛异常即为通过：fail-safe 只在日志里留 warning
    _enqueue_sync_order(app, owner=owner, client_order_id="gl-disk", symbol="600000",
                        side="buy", qty=100, price=10.0, channel="fqgate")
