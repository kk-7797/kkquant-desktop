"""报价时效判定：盘前 / 停牌 / 废码 / 无上下文。

这些用例锁的是「哪种报价不能拿来做估值」的口径，不是实现细节：

1. 收盘后全天零成交且现价等于昨收 → ``stale``（停牌或废码）；
2. 盘前报价就是上一交易日收盘 → ``pre_open``，可用于估值但要注明；
3. 盘中零成交只标 ``unknown``——流动性差的票几分钟不成交是常态，不能批量判停牌；
4. 没有交易日历上下文 → 一律 ``unknown``，只标注不拦截。
"""
from __future__ import annotations

from datetime import date, datetime

from quant_desk.data.quote_freshness import (
    PHASE_LUNCH,
    PHASE_NON_TRADING,
    PHASE_POST_CLOSE,
    PHASE_PRE_OPEN,
    PHASE_TRADING,
    STATUS_FRESH,
    STATUS_PRE_OPEN,
    STATUS_STALE,
    STATUS_UNKNOWN,
    attach_freshness,
    build_context,
    is_trading_day,
    reference_quote_day,
    session_phase,
)

# 2026-12-14 是周一，2026-12-11 是周五
MONDAY = date(2026, 12, 14)
FRIDAY = date(2026, 12, 11)
SUNDAY = date(2026, 12, 13)


def _at(hour: int, minute: int = 0, day: date = MONDAY) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute)


class TestCalendar:
    def test_weekday_and_weekend(self):
        assert is_trading_day(MONDAY) is True
        assert is_trading_day(SUNDAY) is False

    def test_holiday_file_is_respected(self):
        assert is_trading_day(MONDAY, {"2026-12-14"}) is False

    def test_session_phases(self):
        assert session_phase(_at(9, 0)) == PHASE_PRE_OPEN
        assert session_phase(_at(10, 0)) == PHASE_TRADING
        assert session_phase(_at(12, 0)) == PHASE_LUNCH
        assert session_phase(_at(16, 0)) == PHASE_POST_CLOSE
        assert session_phase(_at(10, 0, SUNDAY)) == PHASE_NON_TRADING

    def test_reference_day_before_open_is_previous_trading_day(self):
        assert reference_quote_day(_at(9, 0)) == FRIDAY

    def test_reference_day_after_open_is_today(self):
        assert reference_quote_day(_at(10, 0)) == MONDAY

    def test_reference_day_on_weekend_rolls_back_to_friday(self):
        assert reference_quote_day(_at(10, 0, SUNDAY)) == FRIDAY

    def test_reference_day_skips_holiday(self):
        assert reference_quote_day(_at(10, 0), {"2026-12-14"}) == FRIDAY

    def test_build_context_carries_phase_and_reference(self):
        context = build_context(_at(9, 0))
        assert context.session_phase == PHASE_PRE_OPEN
        assert context.reference_quote_day == "2026-12-11"


class TestAssess:
    def _quote(self, **overrides):
        base = {"symbol": "600519", "price": 1700.0, "prev_close": 1700.0,
                "amount": 0.0, "volume": 0.0}
        base.update(overrides)
        return base

    def test_post_close_zero_turnover_is_stale(self):
        state = attach_freshness(self._quote(), build_context(_at(16, 0)))
        assert state["quote_status"] == STATUS_STALE
        assert "停牌" in state["quote_reason"]

    def test_post_close_with_turnover_is_fresh(self):
        state = attach_freshness(
            self._quote(amount=8_000_000.0, volume=4700.0, price=1710.0),
            build_context(_at(16, 0)))
        assert state["quote_status"] == STATUS_FRESH

    def test_flat_close_with_real_turnover_is_not_stale(self):
        state = attach_freshness(
            self._quote(amount=8_000_000.0, volume=4700.0),
            build_context(_at(16, 0)))
        assert state["quote_status"] == STATUS_FRESH

    def test_pre_open_is_flagged_and_usable(self):
        state = attach_freshness(self._quote(), build_context(_at(9, 0)))
        assert state["quote_status"] == STATUS_PRE_OPEN
        assert "上一交易日收盘" in state["quote_reason"]

    def test_trading_zero_turnover_is_unknown_not_stale(self):
        state = attach_freshness(self._quote(), build_context(_at(10, 0)))
        assert state["quote_status"] == STATUS_UNKNOWN

    def test_trading_with_turnover_is_fresh(self):
        state = attach_freshness(
            self._quote(amount=1_000_000.0, volume=600.0),
            build_context(_at(10, 0)))
        assert state["quote_status"] == STATUS_FRESH

    def test_post_close_missing_turnover_is_fresh_not_suspended(self):
        """源没给量额 ≠ 零成交：缺字段时不能把整仓判成停牌。"""
        state = attach_freshness(
            self._quote(amount=None, volume=None), build_context(_at(16, 0)))
        assert state["quote_status"] == STATUS_FRESH
        assert "有效报价" in state["quote_reason"]

    def test_quote_date_behind_reference_is_stale(self):
        state = attach_freshness(
            self._quote(amount=1_000_000.0, volume=600.0, quote_date="2026-12-10"),
            build_context(_at(10, 0)))
        assert state["quote_status"] == STATUS_STALE
        assert "2026-12-10" in state["quote_reason"]

    def test_missing_price_is_unknown(self):
        state = attach_freshness(self._quote(price=None), build_context(_at(10, 0)))
        assert state["quote_status"] == STATUS_UNKNOWN

    def test_without_context_everything_is_unknown(self):
        state = attach_freshness(self._quote(), None)
        assert state["quote_status"] == STATUS_UNKNOWN
        assert "上下文" in state["quote_reason"]

    def test_attach_does_not_mutate_input(self):
        quote = self._quote()
        attach_freshness(quote, build_context(_at(16, 0)))
        assert "quote_status" not in quote

    def test_non_dict_passthrough(self):
        assert attach_freshness(None, None) is None  # type: ignore[arg-type]


class TestSharesOneImplementationWithHours:
    """时段/交易日口径只允许有一份实现——这里锁住「就是同一份」，不是抄得像。"""

    def test_same_function_objects(self):
        from quant_desk import clients
        from quant_desk.data import quote_freshness as qf

        assert qf.session_phase is clients.hours.session_phase
        assert qf.is_trading_day is clients.hours.is_trading_day
        assert qf.previous_trading_day is clients.hours.previous_trading_day
        assert qf.PHASE_NON_TRADING == clients.hours.PHASE_NON_TRADING

    def test_hours_phase_matches_quote_freshness(self):
        from quant_desk.clients import hours

        for moment, expected in (
            (_at(9, 0), PHASE_PRE_OPEN),
            (_at(10, 0), PHASE_TRADING),
            (_at(12, 0), PHASE_LUNCH),
            (_at(16, 0), PHASE_POST_CLOSE),
            (_at(10, 0, SUNDAY), PHASE_NON_TRADING),
        ):
            assert hours.session_phase(moment) == expected == session_phase(moment)

    def test_is_trading_hours_is_phase_trading(self):
        from quant_desk.clients import hours

        assert hours.is_trading_hours(_at(10, 0)) is True
        assert hours.is_trading_hours(_at(12, 0)) is False     # 午休
        assert hours.is_trading_hours(_at(9, 0)) is False      # 盘前
        assert hours.is_trading_hours(_at(16, 0)) is False     # 盘后

    def test_no_holidays_arg_reads_the_shared_cache(self, tmp_path):
        """不传 holidays 时走 hours 的只读缓存：启动接线之后，假期自动生效。"""
        from quant_desk.clients.hours import set_holiday_source
        from quant_desk.trading_calendar import save_holidays

        save_holidays(tmp_path, [MONDAY.isoformat()])
        set_holiday_source(tmp_path)
        try:
            assert session_phase(_at(10, 0)) == PHASE_NON_TRADING
            assert reference_quote_day(_at(10, 0)) == FRIDAY
        finally:
            set_holiday_source(None)

    def test_explicit_holidays_win_over_cache(self, tmp_path):
        from quant_desk.clients.hours import set_holiday_source
        from quant_desk.trading_calendar import save_holidays

        save_holidays(tmp_path, [MONDAY.isoformat()])
        set_holiday_source(tmp_path)
        try:
            # 显式传空集就是不认任何假期（测试/按另一份日历算的场景）
            assert session_phase(_at(10, 0), set()) == PHASE_TRADING
        finally:
            set_holiday_source(None)
