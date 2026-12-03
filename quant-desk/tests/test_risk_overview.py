"""风险三指标（W1-4）口径守护测试。

这些用例锁的是**不能篡改的口径**，不是实现细节：

1. 行情不可用时 ``today_pnl.value`` 必须是 ``None`` + 原因，不能是 0——
   0 会被界面读成「今天没亏」，正是设计文档禁的那类静默误导；
2. 集中度缺现价时退回成本价，必须在 ``basis``/``basis_note`` 里写明口径；
3. 日内额度只读风控闸门的当日累计，未配置上限就是 ``None`` 而不是 0；
4. 认不出的持仓行直接丢弃，不造 qty=0 的假持仓。
"""
from __future__ import annotations

import pytest

from quant_desk.risk.overview import (
    PositionRow,
    apply_quotes,
    build_risk_overview,
    normalize_positions,
    symbol_code,
)


def _overview(rows, *, source="live", quotes_online=False, quotes_error=None,
              risk=None, extras=None):
    return build_risk_overview(
        rows,
        source=source,
        quotes_online=quotes_online,
        quotes_error=quotes_error,
        risk_summary=risk or {"dry_run": True, "daily_cap": None, "used_value": 0,
                             "orders": 0},
        extras=extras,
    )


class TestNormalize:
    def test_accepts_api_envelope_and_alias_fields(self):
        payload = {
            "ok": True,
            "data": {
                "positions": [
                    {"stock_no": "600519", "current_amount": 100,
                     "cost_price": 1700.0, "现价": 1750.0, "昨收": 1740.0},
                ]
            },
        }
        rows = normalize_positions(payload)
        assert len(rows) == 1
        row = rows[0]
        assert row.symbol == "600519"
        assert row.qty == 100
        assert row.avg_cost == 1700.0
        assert row.price == 1750.0
        assert row.prev_close == 1740.0

    def test_accepts_symbol_keyed_map(self):
        rows = normalize_positions({"positions": {"600519": {"qty": 10, "avg_cost": 100}}})
        assert [(r.symbol, r.qty) for r in rows] == [("600519", 10)]

    def test_drops_rows_without_symbol_or_qty(self):
        payload = {"positions": [{"qty": 10}, {"symbol": "600519"},
                                 {"symbol": "000001", "qty": 0}]}
        rows = normalize_positions(payload)
        assert [r.symbol for r in rows] == ["000001"]

    def test_placeholder_price_is_none_not_zero(self):
        rows = normalize_positions([{"symbol": "600519", "qty": 100,
                                     "avg_cost": 1700, "price": "--"}])
        assert rows[0].price is None


class TestQuotes:
    def test_apply_quotes_matches_market_prefix(self):
        rows = [PositionRow(symbol="600519", qty=100, avg_cost=1700)]
        applied = apply_quotes(rows, [{"code": "USHA600519", "price": 1750, "prev_close": 1740}])
        assert applied == 1
        assert rows[0].price == 1750
        assert rows[0].prev_close == 1740

    def test_symbol_code(self):
        assert symbol_code("USHA600519") == "600519"
        assert symbol_code("600519") == "600519"


class TestConcentration:
    def test_uses_market_value_when_all_prices_present(self):
        rows = [
            PositionRow("600519", 100, avg_cost=1500, price=1750, prev_close=1740),
            PositionRow("000001", 1000, avg_cost=12, price=10, prev_close=10.2),
        ]
        out = _overview(rows)
        conc = out["concentration"]
        assert conc["basis"] == "market_value"
        assert conc["basis_note"] == "按实时市值占比计算"
        # 175000 vs 10000 → 94.59%
        assert conc["max_symbol"] == "600519"
        assert conc["max_weight_pct"] == pytest.approx(94.59, abs=0.01)
        assert [t["symbol"] for t in conc["top"]] == ["600519", "000001"]

    def test_falls_back_to_cost_basis_and_says_so(self):
        rows = [
            PositionRow("600519", 100, avg_cost=1500),
            PositionRow("000001", 1000, avg_cost=12),
        ]
        out = _overview(rows, quotes_online=False, quotes_error="FQGate 不可达")
        conc = out["concentration"]
        assert conc["basis"] == "cost"
        assert "成本价" in conc["basis_note"]
        assert "非实时市值" in conc["basis_note"]
        assert conc["max_symbol"] == "600519"


class TestTodayPnl:
    def test_offline_market_returns_none_not_zero(self):
        rows = [PositionRow("600519", 100, avg_cost=1700)]
        out = _overview(rows, quotes_online=False, quotes_error="FQGate 不可达")
        pnl = out["today_pnl"]
        assert pnl["value"] is None
        assert pnl["pct"] is None
        assert "行情不可用" in pnl["reason"]
        assert "FQGate 不可达" in pnl["reason"]

    def test_computes_from_broker_snapshot_even_when_quotes_offline(self):
        """券商快照自带现价/昨收时，行情断开也能算——不能丢掉已拿到的真数字。"""
        rows = [PositionRow("600519", 100, avg_cost=1700, price=1750, prev_close=1740)]
        out = _overview(rows, quotes_online=False, quotes_error="FQGate 不可达")
        assert out["today_pnl"]["value"] == pytest.approx(1000.0)
        assert out["today_pnl"]["pct"] == pytest.approx(1000 / 174000 * 100, abs=0.01)

    def test_online_but_no_prev_close_says_missing(self):
        rows = [PositionRow("600519", 100, avg_cost=1700, price=1750)]
        out = _overview(rows, quotes_online=True)
        assert out["today_pnl"]["value"] is None
        assert "缺少现价或昨日收盘价" in out["today_pnl"]["reason"]

    def test_partial_coverage_is_annotated(self):
        rows = [
            PositionRow("600519", 100, avg_cost=1700, price=1750, prev_close=1740),
            PositionRow("000001", 1000, avg_cost=12),
        ]
        out = _overview(rows, quotes_online=True)
        assert out["today_pnl"]["value"] == pytest.approx(1000.0)
        assert out["today_pnl"]["covered"] == 1
        assert "按 1/2 只" in out["today_pnl"]["reason"]

    def test_no_positions(self):
        out = _overview([])
        assert out["position_count"] == 0
        assert out["source"] == "none"
        assert out["today_pnl"]["value"] is None
        assert "没有持仓" in out["today_pnl"]["reason"]


class TestDailyQuota:
    def test_cap_used_remaining(self):
        out = _overview(
            [PositionRow("600519", 100, avg_cost=1700)],
            risk={"dry_run": False, "daily_cap": 500_000, "used_value": 120_000, "orders": 2},
        )
        quota = out["daily_quota"]
        assert quota["cap"] == 500_000
        assert quota["used"] == 120_000
        assert quota["remaining"] == 380_000
        assert quota["used_pct"] == 24.0
        assert quota["orders"] == 2

    def test_no_cap_is_none_not_zero(self):
        out = _overview(
            [PositionRow("600519", 100, avg_cost=1700)],
            risk={"dry_run": True, "daily_cap": None, "used_value": 0},
        )
        quota = out["daily_quota"]
        assert quota["cap"] is None
        assert quota["remaining"] is None
        assert quota["used_pct"] is None
        assert "未配置日内上限" in quota["note"]


class TestPaperAccount:
    def test_cash_market_value_and_today_pnl_use_same_snapshot(self):
        rows = [PositionRow("600519", 100, avg_cost=1700, price=1750, prev_close=1740)]
        out = _overview(
            rows,
            source="paper",
            quotes_online=True,
            extras={"paper_account": {"cash": 880_000, "initial_cash": 1_000_000}},
        )
        account = out["paper_account"]
        assert out["source"] == "paper"
        assert account["cash"] == 880_000
        assert account["market_value"] == 175_000
        assert account["total_asset"] == 1_055_000
        assert account["total_pnl"] == 55_000
        assert account["today_pnl"] == 1_000
        assert account["quote_complete"] is True

    def test_missing_quote_does_not_fake_market_value_with_cost(self):
        rows = [PositionRow("600519", 100, avg_cost=1700)]
        out = _overview(
            rows,
            source="paper",
            quotes_online=False,
            quotes_error="FQGate 不可达",
            extras={"paper_account": {"cash": 880_000, "initial_cash": 1_000_000}},
        )
        account = out["paper_account"]
        assert account["market_value"] is None
        assert account["total_asset"] is None
        assert account["quote_complete"] is False
        assert account["today_pnl"] is None

    def test_empty_paper_account_still_reports_cash(self):
        out = _overview(
            [],
            source="paper",
            quotes_online=False,
            extras={"paper_account": {"cash": 1_000_000, "initial_cash": 1_000_000}},
        )
        account = out["paper_account"]
        assert out["source"] == "paper"
        assert account["cash"] == 1_000_000
        assert account["market_value"] == 0
        assert account["total_asset"] == 1_000_000
        assert account["total_pnl"] == 0
