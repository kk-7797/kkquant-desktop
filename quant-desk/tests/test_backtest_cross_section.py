"""横截面回测：多标的 data feed 与单标的路径隔离。"""
from __future__ import annotations

import pytest

from quant_desk.backtest import run_cross_section_backtest
from quant_desk.strategy.loader import make_strategy_factory

CROSS_CODE = """
class CrossMomentum(bt.Strategy):
    params = dict(size=100)

    def next(self):
        for data in self.datas:
            if len(data) < 2:
                continue
            if data.close[0] > data.close[-1] and not self.getposition(data):
                self.buy(data=data, size=self.p.size)
"""


def _bars(start: float, step: float, days: int = 12) -> list[dict]:
    rows = []
    price = start
    for i in range(days):
        price += step
        rows.append({
            "date": f"2026-01-{i + 1:02d}",
            "open": price, "high": price + 0.1, "low": price - 0.1,
            "close": price, "volume": 10000,
        })
    return rows


def test_cross_section_backtest_trades_multiple_symbols() -> None:
    factory = make_strategy_factory(CROSS_CODE)
    report = run_cross_section_backtest(
        {"USHA600000": _bars(10, 0.2), "USHA600519": _bars(10, -0.2)},
        factory, strategy_name="cross", cash=100_000, commission=0.0)
    assert report["crossSection"] is True
    assert report["universe"] == ["USHA600000", "USHA600519"]
    assert report["universeSize"] == 2
    assert report["bars"] == 12
    assert any(f["is_buy"] for f in report["fills"])


def test_cross_section_backtest_requires_two_symbols() -> None:
    factory = make_strategy_factory(CROSS_CODE)
    with pytest.raises(ValueError, match="至少需要 2 个标的"):
        run_cross_section_backtest(
            {"USHA600000": _bars(10, 0.2)}, factory, cash=100_000)
