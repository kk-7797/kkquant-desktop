"""策略衰减监控服务测试：纯指标计算 + 状态分级与自动处置。"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from quant_desk.advice.models import AdviceOutcome
from quant_desk.advice.signal_models import StrategySignal
from quant_desk.strategy.decay import DecayService, DecayStatus
from quant_desk.strategy.models import Strategy


def _make_strategy(status: str = "live") -> Strategy:
    return Strategy(
        id="p1", name="衰减测试策略", code="class S: pass",
        status=status, created_at="2026-01-01T00:00:00",
        updated_at="2026-01-01T00:00:00",
    )


def _make_backtest() -> SimpleNamespace:
    return SimpleNamespace(
        created_at="2026-01-01T00:00:00",
        result={"trades": {"win_rate": 80.0}, "max_drawdown_pct": 10.0},
    )


def _make_signal(advice_id: str, day: str,
                 status: str = "converted") -> StrategySignal:
    return StrategySignal(
        id=f"s-{advice_id}", strategy_id="p1", advice_id=advice_id,
        symbol="600000", market="cn", side="buy", qty=100,
        conflict_status=status, created_at=f"{day}T10:00:00",
    )


def _make_outcome(pnl_pct: float) -> AdviceOutcome:
    return AdviceOutcome(
        advice_id="x", settle_date="2026-01-02", horizon_days=1,
        price_at_settle=10.0, pnl_pct=pnl_pct,
    )


class FakeAdvice:
    def __init__(self, signals: list[StrategySignal],
                 outcomes: dict[str, AdviceOutcome]) -> None:
        self.signals = signals
        self.outcomes = outcomes

    async def list_signals(self, *, strategy_id=None, is_paper=None, **_):
        return self.signals

    async def get_outcome(self, advice_id: str):
        return self.outcomes.get(advice_id)


class FakeStrategy:
    def __init__(self, strategy: Strategy | None,
                 backtests: list[SimpleNamespace] | None = None) -> None:
        self.strategy = strategy
        self.backtests = backtests or []
        self.transitions: list[str] = []

    async def get(self, _sid: str):
        return self.strategy

    async def list_backtests(self, _sid: str):
        return self.backtests

    async def transition_status(self, _sid: str, status: str) -> None:
        self.transitions.append(status)


def _service(advice: FakeAdvice, strategy: FakeStrategy) -> DecayService:
    return DecayService(advice, strategy)


# --- 纯指标计算 -----------------------------------------------------------

def test_max_drawdown_empty_sequence():
    svc = _service(FakeAdvice([], {}), FakeStrategy(_make_strategy()))
    assert svc._calc_max_drawdown([]) == 0.0


def test_max_drawdown_no_retreat_is_zero():
    svc = _service(FakeAdvice([], {}), FakeStrategy(_make_strategy()))
    assert svc._calc_max_drawdown([2.0, 3.0, 1.0]) == pytest.approx(0.0, abs=1e-9)


def test_max_drawdown_measures_retreat_from_peak():
    svc = _service(FakeAdvice([], {}), FakeStrategy(_make_strategy()))
    # 先涨到峰值，再回撤；回撤应大于 0
    dd = svc._calc_max_drawdown([10.0, -5.0, -5.0])
    assert dd > 0.0


def test_consecutive_losses_empty():
    svc = _service(FakeAdvice([], {}), FakeStrategy(_make_strategy()))
    assert svc._calc_consecutive_losses([], {}) == 0


def test_consecutive_losses_counts_recent_losing_days():
    signals = [
        _make_signal("a", "2026-11-20"),
        _make_signal("b", "2026-11-21"),
        _make_signal("c", "2026-11-22"),
    ]
    outcomes = {
        "a": _make_outcome(-1.0),
        "b": _make_outcome(-1.0),
        "c": _make_outcome(-1.0),
    }
    svc = _service(FakeAdvice(signals, outcomes), FakeStrategy(_make_strategy()))
    assert svc._calc_consecutive_losses(signals, outcomes) == 3


def test_consecutive_losses_stops_at_recent_winning_day():
    signals = [
        _make_signal("a", "2026-11-20"),
        _make_signal("b", "2026-11-21"),
        _make_signal("c", "2026-11-22"),
    ]
    outcomes = {
        "a": _make_outcome(-1.0),   # 较早：亏
        "b": _make_outcome(2.0),    # 最近一日：盈利，中断连亏
        "c": _make_outcome(-1.0),
    }
    svc = _service(FakeAdvice(signals, outcomes), FakeStrategy(_make_strategy()))
    # 最近一日 2026-11-22 亏，但 2026-11-21 盈利 → 从最近往前遇盈即停
    assert svc._calc_consecutive_losses(signals, outcomes) == 1


# --- evaluate 主流程分支 ---------------------------------------------------

async def test_evaluate_unknown_strategy_is_green():
    svc = _service(FakeAdvice([], {}), FakeStrategy(None))
    status = await svc.evaluate("p1")
    assert status.overall_level == "green"
    assert status.action == "none"
    assert "不存在" in status.action_reason


async def test_evaluate_non_live_strategy_is_not_monitored():
    svc = _service(FakeAdvice([], {}),
                   FakeStrategy(_make_strategy(status="draft")))
    status = await svc.evaluate("p1")
    assert status.overall_level == "green"
    assert status.action == "none"


async def test_evaluate_without_signals_is_green():
    svc = _service(FakeAdvice([], {}), FakeStrategy(_make_strategy(), [_make_backtest()]))
    status = await svc.evaluate("p1")
    assert status.action == "none"
    assert "暂无实盘信号" in status.action_reason


async def test_evaluate_without_converted_signals_is_green():
    sig = _make_signal("a", "2026-11-20", status="pending")
    svc = _service(FakeAdvice([sig], {}), FakeStrategy(_make_strategy(), [_make_backtest()]))
    status = await svc.evaluate("p1")
    assert status.action == "none"
    assert "暂无已转建议" in status.action_reason


async def test_evaluate_healthy_strategy_is_green():
    days = ["2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21"]
    pnls = [2.0, -1.0, 2.0, -1.0]
    signals = [_make_signal(f"a{i}", d) for i, d in enumerate(days)]
    outcomes = {f"a{i}": _make_outcome(p) for i, p in enumerate(pnls)}
    svc = _service(FakeAdvice(signals, outcomes),
                   FakeStrategy(_make_strategy(), [_make_backtest()]))
    status = await svc.evaluate("p1")
    assert status.overall_level == "green"
    assert status.action == "none"


async def test_evaluate_five_consecutive_losses_triggers_orange_pause():
    days = ["2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21", "2026-11-22"]
    signals = [_make_signal(f"a{i}", d) for i, d in enumerate(days)]
    outcomes = {f"a{i}": _make_outcome(-1.0) for i in range(len(days))}
    svc = _service(FakeAdvice(signals, outcomes),
                   FakeStrategy(_make_strategy(), [_make_backtest()]))
    status = await svc.evaluate("p1")
    assert status.overall_level == "orange"
    assert status.action == "pause"


async def test_evaluate_ten_consecutive_losses_triggers_red_stop():
    days = [f"2026-11-{d:02d}" for d in range(20, 30)]
    signals = [_make_signal(f"a{i}", d) for i, d in enumerate(days)]
    outcomes = {f"a{i}": _make_outcome(-1.0) for i in range(len(days))}
    svc = _service(FakeAdvice(signals, outcomes),
                   FakeStrategy(_make_strategy(), [_make_backtest()]))
    status = await svc.evaluate("p1")
    assert status.overall_level == "red"
    assert status.action == "stop"


# --- 自动处置 -------------------------------------------------------------

async def test_apply_action_stop_transitions_to_stopped():
    strategy = FakeStrategy(_make_strategy(), [_make_backtest()])
    svc = _service(FakeAdvice([], {}), strategy)
    status = DecayStatus(strategy_id="p1", overall_level="red",
                         action="stop", action_reason="连续亏损")
    msg = await svc.apply_action(status)
    assert strategy.transitions == ["stopped"]
    assert "停用" in msg


async def test_apply_action_pause_transitions_to_stopped():
    strategy = FakeStrategy(_make_strategy(), [_make_backtest()])
    svc = _service(FakeAdvice([], {}), strategy)
    status = DecayStatus(strategy_id="p1", overall_level="orange",
                         action="pause", action_reason="连续亏损")
    msg = await svc.apply_action(status)
    assert strategy.transitions == ["stopped"]
    assert "暂停" in msg


async def test_apply_action_none_is_noop():
    strategy = FakeStrategy(_make_strategy(), [_make_backtest()])
    svc = _service(FakeAdvice([], {}), strategy)
    status = DecayStatus(strategy_id="p1", overall_level="green", action="none")
    msg = await svc.apply_action(status)
    assert strategy.transitions == []
    assert "无需处置" in msg
