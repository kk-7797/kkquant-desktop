"""本机 TCA：佣金/滑点可算，未记录项保持 null 不补 0。"""
from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from quant_desk.api.app import create_app
from quant_desk.tca import build_local_tca, signal_to_tca_row


def _sig(**extra):
    base = {
        "id": "sig-1",
        "symbol": "600000",
        "side": "BUY",
        "qty": 100,
        "price_ref": 10.0,
        "fill_price": 10.2,
        "commission": 5.0,
        "stamp_duty": 0.0,
        "transfer_fee": 0.1,
        "total_fee": 5.1,
        "conflict_status": "executed",
    }
    base.update(extra)
    return base


def test_buy_signal_slippage_and_fee_decomposition():
    row = signal_to_tca_row(_sig())
    assert row is not None
    assert row["action"] == "BUY"
    assert row["orderQty"] == 100 and row["filledQty"] == 100
    assert row["avgFillPrice"] == 10.2
    assert row["commission"] == 5.0
    # 买入成交价高于参考价：成本为正 (10.2 - 10.0) * 100 = 20
    assert row["slippageCost"] == 20.0
    assert row["totalCost"] == 25.1
    assert row["implementationShortfall"] == 25.1
    assert row["marketImpact"] is None
    assert row["opportunityCost"] is None
    assert row["totalCostBps"] == round(25.1 / (10.2 * 100) * 10000, 4)


def test_sell_signal_slippage_sign_flips():
    row = signal_to_tca_row(_sig(side="SELL", price_ref=10.4, fill_price=10.1))
    assert row is not None
    # 卖得比参考价低：成本为正 (10.4 - 10.1) * 100
    assert row["slippageCost"] == 30.0


def test_history_total_fee_only_keeps_commission_null():
    row = signal_to_tca_row(_sig(commission=None, stamp_duty=None, transfer_fee=None, total_fee=6.0))
    assert row is not None
    assert row["commission"] is None
    assert row["totalCost"] == 26.0
    summary = build_local_tca([_sig(commission=None, stamp_duty=None, transfer_fee=None, total_fee=6.0)])
    assert summary["totalCommission"] is None
    assert summary["totalCost"] == 26.0
    assert summary["totalMarketImpact"] is None
    assert summary["totalOpportunityCost"] is None


def test_missing_reference_price_keeps_slippage_null_and_fallback_fill():
    row = signal_to_tca_row(_sig(fill_price=None, price_ref=10.0, commission=2.0, total_fee=2.0))
    assert row is not None
    assert row["avgFillPrice"] == 10.0
    assert row["slippageCost"] is None
    assert row["totalCost"] == 2.0


def test_non_executed_and_zero_qty_are_ignored():
    assert signal_to_tca_row(_sig(conflict_status="pending")) is None
    assert signal_to_tca_row(_sig(qty=0)) is None
    empty = build_local_tca([_sig(conflict_status="rejected")])
    assert empty["orderCount"] == 0
    assert empty["totalCost"] is None
    assert empty["avgCostPerOrder"] is None
    assert empty["analyses"] == []


class _FakeAdvice:
    def __init__(self, signals):
        self._signals = signals

    async def list_signals(self, **_kw):
        return self._signals


def test_risk_tca_route_filters_owner_and_returns_summary():
    app = create_app()
    app.state.advice = _FakeAdvice([SimpleNamespace(model_dump=_sig), SimpleNamespace(model_dump=lambda: _sig(id="sig-2", conflict_status="pending"))])
    client = TestClient(app)
    resp = client.get("/api/risk/tca")
    assert resp.status_code == 200
    body = resp.json()
    assert body["orderCount"] == 1
    assert body["totalCost"] == 25.1
    assert body["totalMarketImpact"] is None
    assert body["totalOpportunityCost"] is None
    assert body["analyses"][0]["clientOrderId"] == "sig-1"
    assert "不补 0" in body["note"]