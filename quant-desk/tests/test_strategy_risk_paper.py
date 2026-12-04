"""策略级风控 + 模拟盘测试。"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from quant_desk.paper_trading import PaperTradingAccount
from quant_desk.strategy_risk import StrategyRiskConfig, StrategyRiskGate

# --- 策略级风控 -----------------------------------------------------------

def test_strategy_risk_passes_valid_signal():
    gate = StrategyRiskGate(StrategyRiskConfig())
    r = gate.check_signal("600000", 10000, 1_000_000)
    assert r.ok


def test_strategy_risk_daily_value_cap():
    gate = StrategyRiskGate(StrategyRiskConfig(max_daily_value=50000))
    gate.check_signal("600000", 40000, 1_000_000)
    gate.record_signal("600000", 40000)
    r = gate.check_signal("600000", 20000, 1_000_000)
    assert not r.ok
    assert "日内额度" in r.reason


def test_strategy_risk_signal_frequency_cap():
    gate = StrategyRiskGate(StrategyRiskConfig(max_signals_per_day=2))
    gate.record_signal("A", 1000)
    gate.record_signal("B", 1000)
    r = gate.check_signal("C", 1000, 1_000_000)
    assert not r.ok
    assert "信号上限" in r.reason


def test_strategy_risk_max_positions():
    gate = StrategyRiskGate(StrategyRiskConfig(max_positions=2))
    gate.record_signal("A", 1000)
    gate.record_signal("B", 1000)
    r = gate.check_signal("C", 1000, 1_000_000)
    assert not r.ok
    assert "持仓数" in r.reason


def test_strategy_risk_cooldown_after_stops():
    gate = StrategyRiskGate(StrategyRiskConfig(
        stop_loss_threshold=2, signal_cooldown_secs=3600))
    gate.record_stop_loss()
    gate.record_stop_loss()
    r = gate.check_signal("A", 1000, 1_000_000)
    assert not r.ok
    assert "冷却" in r.reason


def test_strategy_risk_position_pct_cap():
    gate = StrategyRiskGate(StrategyRiskConfig(max_position_pct=0.05))
    r = gate.check_signal("A", 60000, 1_000_000)
    assert not r.ok
    assert "占比" in r.reason


def test_strategy_risk_win_resets_stops():
    gate = StrategyRiskGate(StrategyRiskConfig(
        stop_loss_threshold=3, signal_cooldown_secs=3600))
    gate.record_stop_loss()
    gate.record_stop_loss()
    gate.record_win()
    gate.record_stop_loss()
    r = gate.check_signal("A", 1000, 1_000_000)
    assert r.ok


# --- 模拟盘 ---------------------------------------------------------------

def test_paper_buy_reduces_cash():
    acct = PaperTradingAccount(initial_cash=100000)
    r = acct.buy("600000", 100, 8.5)
    assert r["ok"]
    assert acct.cash < 100000


def test_paper_buy_insufficient_funds():
    acct = PaperTradingAccount(initial_cash=100)
    r = acct.buy("600000", 100, 8.5)
    assert not r["ok"]
    assert "资金不足" in r["reason"]


def test_paper_sell_t_plus_1_blocked():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.5)
    r = acct.sell("600000", 100, 9.0)
    assert not r["ok"]
    assert "T+1" in r["reason"]


def test_paper_settle_day_enables_selling():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.5)
    acct.settle_day()
    r = acct.sell("600000", 100, 9.0)
    assert r["ok"]


def test_paper_sell_increases_cash():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.0)
    acct.settle_day()
    cash_before = acct.cash
    acct.sell("600000", 100, 9.0)
    assert acct.cash > cash_before


def test_paper_can_go_live_blocked_by_days():
    acct = PaperTradingAccount()
    result = acct.can_go_live(min_days=20)
    assert not result["can_go_live"]
    assert any("20" in b for b in result["blockers"])


def _backdate(acct: PaperTradingAccount, days: int) -> None:
    """把账本起始时间往前拨，模拟「已经跑了 N 个自然日」。"""
    acct.started_at = (
        datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    acct.refresh_availability()


def test_paper_can_go_live_after_20_days():
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.0)
    acct.settle_day()          # T+1 解锁
    acct.sell("600000", 100, 9.0)
    _backdate(acct, 35)        # 5 周 ≥ 20 个交易日
    result = acct.can_go_live(min_days=20)
    assert result["can_go_live"]


def test_trading_days_follow_calendar_not_clicks():
    """交易日由日历推算：点「结算」不再能堆出天数（否则 20 天门槛可被刷）。"""
    acct = PaperTradingAccount(initial_cash=100000)
    for _ in range(25):
        acct.settle_day()
    assert acct.trading_days == 0
    _backdate(acct, 35)
    assert acct.trading_days >= 20


def test_trading_days_skip_weekends():
    from datetime import date

    from quant_desk.paper_trading import _trading_days_since

    # 2026-11-20 周五 → 11-23 周一：只算 1 个交易日
    assert _trading_days_since("2026-11-20T10:00:00", date(2026, 11, 23)) == 1
    assert _trading_days_since("2026-11-20T10:00:00", date(2026, 11, 22)) == 0


def test_trading_days_exclude_known_holidays():
    """本地日历里的节假日不计入模拟交易日（此前会把假日算成交易日）。"""
    from datetime import date

    from quant_desk.paper_trading import _trading_days_since

    # 11-23 周一、11-24 周二共 2 个工作日；扣掉节假日 11-23 → 1 天
    assert _trading_days_since("2026-11-20", date(2026, 11, 24),
                               holidays={"2026-11-23"}) == 1


class _FakeCalendarClient:
    def __init__(self, payload) -> None:
        self.payload = payload
        self.calls: list[tuple[str, str]] = []

    async def trading_days(self, start_date: str, end_date: str):
        self.calls.append((start_date, end_date))
        return self.payload


class _BrokenCalendarClient:
    async def trading_days(self, start_date: str, end_date: str):
        raise RuntimeError("gateway down")


def test_parse_calendar_dates_handles_wrapped_payloads():
    from quant_desk.trading_calendar import parse_calendar_dates

    payload = {"data": {"records": ["20260101", {"trade_date": "20260102"},
                                    {"不认识的字段": "20260103"}]}}
    assert parse_calendar_dates(payload) == {"2026-01-01", "2026-01-02"}


async def test_sync_holidays_persists_and_recomputes_days(tmp_path):
    """国庆窗口：网关只返回 4 个交易日，本地应剔除 5 个工作日假期。"""
    from datetime import date

    from quant_desk.paper_trading import _trading_days_since
    from quant_desk.trading_calendar import load_holidays, sync_holidays

    acct = PaperTradingAccount(initial_cash=100000,
                               storage_path=tmp_path / "paper_account.json")
    acct.started_at = "2026-09-28T09:30:00"
    end = date(2026, 10, 9)
    assert _trading_days_since(acct.started_at, end) == 9  # 纯工作日口径

    client = _FakeCalendarClient({"records": [
        "20260929", "20260930", "20261008", "20261009"]})
    meta = await sync_holidays(client, acct, today=end)

    assert meta["source"] == "fqgate" and meta["added"] == 5
    assert client.calls == [("20260928", "20261009")]
    assert load_holidays(tmp_path) == {
        "2026-10-01", "2026-10-02", "2026-10-05",
        "2026-10-06", "2026-10-07"}
    # 09-29、09-30、10-08、10-09 是交易日；假期被剔除
    assert _trading_days_since(acct.started_at, end,
                               holidays=acct.holidays) == 4


async def test_sync_holidays_failure_keeps_local_calendar(tmp_path):
    """网关不可用/返回不完整时不能改动本地日历，更不能把天数抹成 0。"""
    from datetime import date

    from quant_desk.paper_trading import _trading_days_since
    from quant_desk.trading_calendar import load_holidays, sync_holidays

    acct = PaperTradingAccount(initial_cash=100000,
                               storage_path=tmp_path / "paper_account.json")
    acct.started_at = "2026-09-28T09:30:00"
    end = date(2026, 10, 9)

    failed = await sync_holidays(_BrokenCalendarClient(), acct, today=end)
    assert failed["source"] == "local"
    assert load_holidays(tmp_path) == set()

    partial = await sync_holidays(_FakeCalendarClient({"records": []}), acct,
                                  today=end)
    assert partial["source"] == "local"
    assert _trading_days_since(acct.started_at, end,
                               holidays=acct.holidays) == 9


def test_paper_sell_records_realized_pnl():
    """卖出要落已实现盈亏：这是「模拟胜率」的唯一可信口径。"""
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 100, 8.0)
    acct.settle_day()
    acct.sell("600000", 100, 9.0)
    trade = acct.trades[-1]
    # 毛利 100 − 卖出佣金 5 − 印花税 0.9 − 卖出过户费 0.01
    # − 买入佣金 5 − 买入过户费 0.01
    assert trade.pnl == pytest.approx(89.08, abs=0.01)


def test_paper_round_trip_pnl_matches_cash_delta():
    """已实现盈亏必须与现金变动一致（含买入佣金），否则账本自相矛盾。"""
    acct = PaperTradingAccount(initial_cash=100000)
    cash_before = acct.cash
    acct.buy("600000", 1000, 8.0)
    acct.settle_day()
    acct.sell("600000", 1000, 9.0)

    assert acct.trades[-1].pnl == pytest.approx(acct.cash - cash_before, abs=0.01)


def test_paper_partial_sell_amortizes_buy_fees():
    """分笔卖出按数量摊销买入佣金，剩余仓位的待摊费用不能丢。"""
    acct = PaperTradingAccount(initial_cash=100000)
    acct.buy("600000", 1000, 8.0)  # 佣金 5（最低）+ 过户费 0.08
    pos = acct.positions["600000"]
    assert pos.buy_fees == pytest.approx(5.08)
    acct.settle_day()

    cash_mid = acct.cash
    acct.sell("600000", 400, 9.0)
    # 卖出 40% → 摊销 40% 买入费用（2.032 元）
    assert acct.trades[-1].pnl == pytest.approx(
        (9.0 - 8.0) * 400 - 5 - 3.6 - 0.04 - 2.032, abs=0.01)
    assert acct.cash - cash_mid == pytest.approx(9.0 * 400 - 5 - 3.6 - 0.04,
                                                 abs=0.01)
    assert acct.positions["600000"].buy_fees == pytest.approx(3.048)


def test_paper_can_go_live_win_rate_counts_realized_pnl():
    """模拟胜率按逐笔已实现盈亏算，不再「卖出即胜」恒等于 100%。"""
    acct = PaperTradingAccount(initial_cash=100000)
    _backdate(acct, 35)
    # 一笔赚、两笔亏 → 胜率 1/3，低于「回测 60% × 0.8 = 48%」应被拦
    for price in (9.0, 7.0, 7.0):
        acct.buy("600000", 100, 8.0)
        acct.settle_day()
        acct.sell("600000", 100, price)
    result = acct.can_go_live(min_days=20, backtest_win_rate=0.6)
    assert result["paper_win_rate"] == pytest.approx(33.33, abs=0.01)
    assert not result["can_go_live"]
    assert any("模拟胜率" in b for b in result["blockers"])


def test_paper_can_go_live_win_rate_unknown_for_old_ledger():
    """旧账本的卖出没有 pnl：说「判不了」，不补 0、也不当作达标。"""
    from quant_desk.paper_trading import PaperTrade

    acct = PaperTradingAccount(initial_cash=100000)
    _backdate(acct, 35)
    acct.trades.append(PaperTrade(
        "600000", "sell", 100, 9.0, 900.0, 5.9, "2026-01-01T10:00:00"))
    result = acct.can_go_live(min_days=20, backtest_win_rate=0.6)
    assert not result["can_go_live"]
    assert result["paper_win_rate"] is None
    assert any("判不了" in b for b in result["blockers"])


def test_paper_can_go_live_no_sell_win_rate_unknown():
    """只有买入、没有卖出：模拟胜率判不了，不能算达标。"""
    acct = PaperTradingAccount(initial_cash=100000)
    _backdate(acct, 35)
    acct.buy("600000", 100, 8.0)
    acct.settle_day()
    result = acct.can_go_live(min_days=20, backtest_win_rate=0.6)
    assert not result["can_go_live"]
    assert result["paper_win_rate"] is None
    assert any("无卖出记录" in b for b in result["blockers"])


def test_paper_can_go_live_returns_gate_contract_fields():
    """前端门槛卡直接消费这四个字段：缺一个都得补 0 或猜，所以固定契约。"""
    acct = PaperTradingAccount(initial_cash=100000)
    _backdate(acct, 35)
    result = acct.can_go_live(min_days=20)
    for key in ("can_go_live", "trading_days", "min_days", "paper_win_rate", "blockers"):
        assert key in result


def test_paper_summary_shape():
    acct = PaperTradingAccount(initial_cash=500000)
    s = acct.summary()
    assert s["initial_cash"] == 500000
    assert "positions" in s and "trades" in s
