"""报价时效接入风控概览：停牌不冒充当日盈亏。

口径：

* ``stale`` 行**不参与**今日盈亏合计（停牌当日变动按 0 处理，排除不改变总额，
  但界面能明确看到「有一只没算」）；
* 未判定（空串）与 ``unknown`` 行照常计入——升级不能让存量数字一夜变样；
* 全仓停牌时给 ``None`` + 原因，而不是 0。
"""
from __future__ import annotations

import pytest

from quant_desk.risk.overview import (
    PositionRow,
    apply_quotes,
    build_risk_overview,
)


def _overview(rows, *, quotes_online=True):
    return build_risk_overview(
        rows,
        source="live",
        quotes_online=quotes_online,
        quotes_error=None,
        risk_summary={"dry_run": True, "daily_cap": None, "used_value": 0, "orders": 0},
    )


def test_stale_row_is_excluded_and_counted():
    rows = [
        PositionRow("600519", 100, avg_cost=1700, price=1750, prev_close=1740,
                    quote_status="stale"),
        PositionRow("000001", 1000, avg_cost=12, price=10, prev_close=10.2),
    ]
    pnl = _overview(rows)["today_pnl"]
    assert pnl["value"] == pytest.approx(-200.0)
    assert pnl["covered"] == 1
    assert pnl["total"] == 2
    assert pnl["excluded_stale"] == 1
    assert "1 只停牌/报价陈旧已排除" in pnl["reason"]


def test_all_stale_returns_none_not_zero():
    rows = [
        PositionRow("600519", 100, avg_cost=1700, price=1700, prev_close=1700,
                    quote_status="stale"),
    ]
    pnl = _overview(rows)["today_pnl"]
    assert pnl["value"] is None
    assert pnl["pct"] is None
    assert pnl["excluded_stale"] == 1
    assert "停牌" in pnl["reason"]
    assert "不计入合计" in pnl["reason"]


def test_unknown_status_is_still_counted():
    rows = [PositionRow("600519", 100, avg_cost=1700, price=1750, prev_close=1740,
                        quote_status="unknown")]
    pnl = _overview(rows)["today_pnl"]
    assert pnl["value"] == pytest.approx(1000.0)
    assert pnl["excluded_stale"] == 0


def test_pre_open_is_counted_at_previous_close():
    rows = [PositionRow("600519", 100, avg_cost=1700, price=1740, prev_close=1740,
                        quote_status="pre_open")]
    pnl = _overview(rows)["today_pnl"]
    assert pnl["value"] == pytest.approx(0.0)
    assert pnl["covered"] == 1


def test_apply_quotes_carries_status_and_date():
    rows = [PositionRow("600519", 100, avg_cost=1700)]
    apply_quotes(rows, [{"code": "USHA600519", "price": 1700, "prev_close": 1700,
                         "quote_status": "stale", "quote_date": "2026-12-10"}])
    assert rows[0].quote_status == "stale"
    assert rows[0].quote_date == "2026-12-10"


def test_apply_quotes_without_status_keeps_legacy_behaviour():
    rows = [PositionRow("600519", 100, avg_cost=1700)]
    apply_quotes(rows, [{"code": "USHA600519", "price": 1750, "prev_close": 1740}])
    assert rows[0].quote_status == ""
    assert _overview(rows)["today_pnl"]["value"] == pytest.approx(1000.0)
