"""横截面运行循环：多标的同 bar 只执行最新交易日信号。"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import datetime as dt

import pytest

from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.runner import RunManager, RunStore
from quant_desk.runner.probe import CrossSectionRuntime
from quant_desk.strategy import StrategyCreate, StrategyService, StrategyStore


CROSS_BUY_CODE = """
import backtrader as bt

class CrossBuy(bt.Strategy):
    def next(self):
        for data in self.datas:
            if not self.getposition(data) and data.close[0] > data.open[0]:
                self.buy(data=data, size=100)
"""


def _bars(symbol: str, days: int = 5, *, start: float = 10.0,
          step: float = 0.2) -> list[dict]:
    rows = []
    for i in range(days):
        close = start + i * step
        rows.append({
            "date": f"2026-01-{i + 1:02d}",
            "open": round(close - 0.1, 3),
            "high": round(close + 0.1, 3),
            "low": round(close - 0.2, 3),
            "close": round(close, 3),
            "volume": 100_000 + i,
        })
    return rows


def _factory(bt):
    class CrossBuy(bt.Strategy):
        def next(self):
            for data in self.datas:
                if not self.getposition(data) and data.close[0] > data.open[0]:
                    self.buy(data=data, size=100)
    return CrossBuy


def test_cross_runtime_only_emits_latest_bar_for_each_symbol() -> None:
    frames = {"600000": _bars("600000"), "600519": _bars("600519", start=20)}
    runtime = CrossSectionRuntime(_factory, initial_cash=100_000.0)
    intents = runtime.push(frames)
    assert {i.symbol for i in intents} == {"600000", "600519"}
    assert {i.date for i in intents} == {"2026-01-05"}
    assert all(i.side == "buy" and i.size == 100 for i in intents)


def test_cross_runtime_skips_stale_symbol_on_final_day() -> None:
    """B 最后一天停牌：策略遍历到 B 也不能拿旧 bar 下单。"""
    a = _bars("600000", days=5)
    b = _bars("600519", days=2, start=20)
    runtime = CrossSectionRuntime(_factory, initial_cash=100_000.0)
    intents = runtime.push({"600000": a, "600519": b})
    assert {i.symbol for i in intents} == {"600000"}


def test_cross_runtime_requires_two_symbols() -> None:
    runtime = CrossSectionRuntime(_factory)
    with pytest.raises(Exception, match="至少需要 2 个标的"):
        runtime.push({"600000": _bars("600000")})


class _FakeMarket:
    async def klines(self, market: str, code: str, **kw):
        days = max(10, int(kw.get("count") or 10))
        start = dt.date(2025, 1, 1)
        rows = []
        for i in range(days):
            close = 10 + i * 0.05
            rows.append({
                "date": (start + dt.timedelta(days=i)).isoformat(),
                "open": close - 0.05, "high": close + 0.1,
                "low": close - 0.1, "close": close, "volume": 100_000,
            })
        return "test", rows


class _FakeRegistry:
    def get(self, code: str):
        return SimpleNamespace(
            probe=lambda **_: SimpleNamespace(
                ready=True, live_allowed=True, block_reason="", status="ready"))


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr("quant_desk.runner.manager.is_trading_hours",
                        lambda dt=None: False)


async def _start_cross_run(tmp_path: Path, paper: PaperTradingAccount):
    svc = StrategyService(StrategyStore(tmp_path / "strat.db"))
    strategy = await svc.create(StrategyCreate(
        name="横截面测试", code=CROSS_BUY_CODE, explanation="测试",
        data_requirements={
            "required": ["bar.daily", "universe.cn"],
            "crossSection": True,
            "historyBars": 20,
            "universe": {"kind": "list", "symbols": []},
        }))
    await svc.transition_status(strategy.id, "verified")
    manager = RunManager(
        store=RunStore(tmp_path / "runs.db"), strategy_service=svc,
        market=_FakeMarket(), paper_account=paper,
        fqgate_trade=SimpleNamespace(), trader=SimpleNamespace(),
        registry=_FakeRegistry())
    try:
        run = await manager.start_run(
            strategy_id=strategy.id, mode="sim",
            symbols=["600000", "600519"], capital=100_000.0)
        result = await manager.manual_tick(run.id)
        return manager, run, result
    finally:
        manager.shutdown()


async def test_manager_cross_tick_executes_multi_symbol_intents(tmp_path: Path) -> None:
    paper = PaperTradingAccount()
    manager, run, result = await _start_cross_run(tmp_path, paper)
    assert {item["symbol"] for item in result["executed"]} == {"600000", "600519"}
    assert len(result["executed"]) == 2
    positions = {symbol: pos.qty for symbol, pos in paper.positions.items()}
    assert positions.get("600000", 0) > 0
    assert positions.get("600519", 0) > 0
