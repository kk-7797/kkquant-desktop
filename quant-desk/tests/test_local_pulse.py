"""本机脉搏接口回归：单机只读本机账本，在线模式本机 + 云端分开展示。

锁三件事：
1. 模拟盘净值/委托分布只来自 ``paper_account.json``，不再依赖云端成交流水；
2. 本机实盘（mode=live 运行）的委托成交能按日重放成净值，且只统计已成交；
3. 归属隔离：游客看不到 PERSON 的实盘运行，反之亦然。
"""
from __future__ import annotations

from pathlib import Path
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.paper_trading import PaperAccountBook
from quant_desk.runner.store import RunInstance, RunStore


class _FakeMarket:
    def __init__(self, prices: dict[str, float]) -> None:
        self.prices = prices

    async def quote_snapshots(self, symbols, **_kw):
        return [{"symbol": s, "price": self.prices[s]}
                for s in symbols if s in self.prices]


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    app = create_app()
    app.state.paper_book = PaperAccountBook(tmp_path)
    app.state.run_store = RunStore(tmp_path / "runs.db")
    app.state.market = None  # 单测默认不碰真实行情；需要估值的用例单独注入
    # 不进入 with：跳过 lifespan，避免测试里拉起巡检/受控端
    return TestClient(app)


def _live_run(store: RunStore, run_id: str = "r1",
              capital: float = 100_000.0,
              owner_scope: str = "GUEST",
              owner_id: str = "") -> RunInstance:
    run = RunInstance(id=run_id, strategy_id="s1", strategy_name="实盘",
                      mode="live", channel="guling", capital=capital,
                      owner_scope=owner_scope, owner_id=owner_id)
    store.create(run)
    return run


# --- 模拟盘 ---------------------------------------------------------------

def test_sim_curve_empty_before_any_trade(client: TestClient) -> None:
    body = client.get("/api/local-pulse/equity-curve",
                      params={"mode": "SIM"}).json()
    assert body["hasData"] is False
    assert body["source"] == "sim"
    assert body["points"] == []
    assert body["tradeCount"] == 0
    assert body["baseCapital"] == pytest.approx(1_000_000)
    assert body["metrics"]["cumReturn"] is None


def test_sim_curve_replays_local_paper_trades(client: TestClient) -> None:
    acct = client.app.state.paper_book.default
    acct.buy("600000", 1_000, 10.0)
    acct.settle_day()
    acct.sell("600000", 500, 11.0)

    body = client.get("/api/local-pulse/equity-curve",
                      params={"mode": "SIM"}).json()
    assert body["hasData"] is True
    assert body["tradeCount"] == 2
    assert len(body["points"]) >= 2
    # 起点补 nav=1.0，只有当天成交也能画出线
    assert body["points"][0]["nav"] == 1.0
    # 卖出价高于成本，扣费后仍应为正收益
    assert body["points"][-1]["nav"] > 1.0
    assert body["metrics"]["cumReturn"] > 0
    assert body["startDate"] <= body["endDate"]


def test_sim_curve_marks_latest_position_to_market(client: TestClient) -> None:
    client.app.state.market = _FakeMarket({"600000": 12.0})
    acct = client.app.state.paper_book.default
    acct.buy("600000", 1_000, 10.0)

    body = client.get("/api/local-pulse/equity-curve",
                      params={"mode": "SIM"}).json()
    assert body["hasData"] is True
    last = body["points"][-1]
    assert last["date"] == datetime.now().strftime("%Y-%m-%d")
    # 成本 10 元、现价 12 元，1 万持仓浮盈约 2 千，净值应从 1.0 抬到约 1.002
    assert last["nav"] > 1.001
    assert "最新点按持仓现价估值" in body["note"]


def test_sim_order_dist_uses_same_day_paper_fills(client: TestClient) -> None:
    acct = client.app.state.paper_book.default
    acct.buy("600000", 1_000, 10.0)
    acct.settle_day()
    acct.sell("600000", 500, 11.0)
    acct.buy("000001", 200, 5.0)

    body = client.get("/api/local-pulse/order-dist",
                      params={"mode": "SIM", "days": 1}).json()
    assert body["total"] == 3
    assert body["buyCount"] == 2
    assert body["sellCount"] == 1
    assert body["buyAmount"] == pytest.approx(1_000 * 10 + 200 * 5)
    assert body["sellAmount"] == pytest.approx(500 * 11)
    top = body["bySymbol"][0]
    assert top["symbol"] == "600000"
    assert top["buyCount"] == 1 and top["sellCount"] == 1


# --- 本机实盘 -------------------------------------------------------------

def test_live_curve_empty_without_filled_orders(client: TestClient) -> None:
    body = client.get("/api/local-pulse/equity-curve",
                      params={"mode": "LIVE"}).json()
    assert body["hasData"] is False
    assert body["source"] == "live"
    assert body["baseCapital"] == pytest.approx(0)


def test_live_curve_replays_filled_orders(client: TestClient) -> None:
    store: RunStore = client.app.state.run_store
    _live_run(store)
    store.create_order("c1", "r1", "600000", "USHA", "buy",
                       1_000, 10.0, "2026-11-29")
    store.update_order("c1", status="filled", filled_qty=1_000)

    body = client.get("/api/local-pulse/equity-curve",
                      params={"mode": "LIVE"}).json()
    assert body["hasData"] is True
    assert body["source"] == "live"
    assert body["tradeCount"] == 1
    assert body["baseCapital"] == pytest.approx(100_000)
    # 成本法：买入只把现金换成等额持仓成本，nav 仍为 1
    assert body["points"][-1]["nav"] == pytest.approx(1.0)


def test_live_order_dist_only_counts_filled(client: TestClient) -> None:
    store: RunStore = client.app.state.run_store
    _live_run(store)
    store.create_order("c1", "r1", "600000", "USHA", "buy",
                       1_000, 10.0, "2026-11-29")
    store.update_order("c1", status="filled", filled_qty=1_000)
    # 未成交委托不应进入委托分布
    store.create_order("c2", "r1", "000001", "USHA", "buy",
                       200, 5.0, "2026-11-29")

    body = client.get("/api/local-pulse/order-dist",
                      params={"mode": "LIVE", "days": 1}).json()
    assert body["total"] == 1
    assert body["buyCount"] == 1
    assert body["buyAmount"] == pytest.approx(1_000 * 10)
    assert [r["symbol"] for r in body["bySymbol"]] == ["600000"]


def test_live_pulse_is_owner_scoped(client: TestClient) -> None:
    store: RunStore = client.app.state.run_store
    _live_run(store, run_id="p1", owner_scope="PERSON", owner_id="13")
    store.create_order("c1", "p1", "600519", "USHA", "buy",
                       100, 1_500.0, "2026-11-29")
    store.update_order("c1", status="filled", filled_qty=100)

    guest_curve = client.get("/api/local-pulse/equity-curve",
                             params={"mode": "LIVE"}).json()
    assert guest_curve["hasData"] is False

    person_curve = client.get(
        "/api/local-pulse/equity-curve",
        params={"mode": "LIVE"},
        headers={"X-Owner-Scope": "ACCOUNT", "X-Owner-Id": "13"},
    ).json()
    assert person_curve["hasData"] is True
    assert person_curve["tradeCount"] == 1
