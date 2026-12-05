"""``/api/risk/overview`` 的行情归一化回归测试。

2026-12-03 实测：FQGate 返回 ``data.records`` + 字段编号（5/6/10），
旧实现按普通 ``symbol/price`` 字典解析，结果 ``quotes.online=true`` 但
``paper_account.market_value`` 为 null，工作台把「总资产」显示成「—」。
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.core import make_risk_service
from quant_desk.relay.hub import TraderOffline


class _Market:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], bool]] = []

    async def quote_snapshots(self, symbols, *, strict: bool = False, **_):
        self.calls.append((list(symbols), strict))
        return [{"symbol": "USZA300750", "price": 212.21, "prev_close": 212.80}]


class _Trader:
    async def position(self):
        raise TraderOffline("本机受控端未连接")


class _PaperBook:
    def get(self, scope: str, owner_id: str):
        return SimpleNamespace(
            cash=915_110.54,
            initial_cash=1_000_000.0,
            positions={
                "USZA300750": SimpleNamespace(
                    symbol="USZA300750", qty=400, avg_cost=212.16),
            },
        )


class _Risk:
    def summary(self):
        return {"dry_run": True, "daily_cap": None, "used_value": 0, "orders": 0}


@pytest.fixture()
def client() -> TestClient:
    app = create_app()
    app.state.market = _Market()
    app.state.trader = _Trader()
    # 2.0.1 起默认实盘通道是 fqgate（KKTrade 兼容别名），风险总览按它读持仓
    app.state.fqgate_trade = _Trader()
    app.state.paper_book = _PaperBook()
    app.state.risk = _Risk()
    # 不跑 lifespan 时也要有风险计算句柄（生产环境在 lifespan 里建）
    app.state.risk_compute = make_risk_service()
    return TestClient(app)


def test_fqgate_records_reach_paper_account(client: TestClient) -> None:
    resp = client.get("/api/risk/overview")
    assert resp.status_code == 200
    body = resp.json()

    assert body["quotes"]["online"] is True
    paper = body["paper_account"]
    assert paper["market_value"] == pytest.approx(84_884.0)
    assert paper["total_asset"] == pytest.approx(999_994.54)
    assert paper["today_pnl"] == pytest.approx(-236.0)
    assert paper["total_pnl"] == pytest.approx(-5.46)
    assert paper["quote_complete"] is True
    assert body["today_pnl"]["value"] == pytest.approx(-236.0)
