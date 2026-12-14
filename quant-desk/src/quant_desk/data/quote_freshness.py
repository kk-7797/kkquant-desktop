"""报价时效判定：这只票的价，能不能拿来算盈亏和估值。

三类「看着完全正常」的错报价，本模块负责把它们标出来：

1. **僵尸报价**：停牌 / 废码 / 全天无成交，现价恒等于昨收、成交额为 0。
   直接拿去算，会得到「今天不涨不跌」这个假事实；
2. **报价日期落后**：个股停牌时行情源仍返回最后一笔，日期停在几天前。
   只比对日期，不能只看价格；
3. **盘前**：09:30 前的报价就是上一交易日收盘，此时算「今日盈亏」会把
   昨天的涨跌算成今天的。

判定是纯函数：交易日历以「节假日集合 + 当前时间」传进来，不读盘、不联网。
时间按**本机本地时间**判定（与 ``clients.hours`` 一致，A 股终端默认 Asia/Shanghai）。
没有上下文时一律返回 ``unknown``——只标注、不拦截，避免把「不知道」当成
「停牌」批量误伤。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

__all__ = [
    "PHASE_PRE_OPEN", "PHASE_TRADING", "PHASE_LUNCH", "PHASE_POST_CLOSE",
    "PHASE_NON_TRADING", "STATUS_FRESH", "STATUS_PRE_OPEN", "STATUS_STALE",
    "STATUS_UNKNOWN", "FreshnessContext", "QuoteState",
    "is_trading_day", "previous_trading_day", "session_phase",
    "reference_quote_day", "build_context", "assess_quote", "attach_freshness",
]

PHASE_PRE_OPEN = "pre_open"
PHASE_TRADING = "trading"
PHASE_LUNCH = "lunch_break"
PHASE_POST_CLOSE = "post_close"
PHASE_NON_TRADING = "non_trading_day"

STATUS_FRESH = "fresh"
STATUS_PRE_OPEN = "pre_open"
STATUS_STALE = "stale"
STATUS_UNKNOWN = "unknown"

_OPEN = time(9, 30)
_MORNING_CLOSE = time(11, 30)
_AFTERNOON_OPEN = time(13, 0)
_CLOSE = time(15, 0)

_PRICE_TOL = 0.005   # 半个最小变动单位
_LOOKBACK_DAYS = 30


@dataclass(frozen=True)
class FreshnessContext:
    """一次判定的参照系：现在是哪个时段、此刻应有的报价日是哪天。"""

    session_phase: str
    reference_quote_day: str
    now: str = ""


@dataclass(frozen=True)
class QuoteState:
    status: str
    reason: str
    reference_quote_day: str | None = None
    session_phase: str | None = None

    @property
    def usable_for_valuation(self) -> bool:
        """盘前报价是上一交易日收盘，可以用于估值（报告要注明）。"""
        return self.status in (STATUS_FRESH, STATUS_PRE_OPEN)

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "referenceQuoteDay": self.reference_quote_day,
            "sessionPhase": self.session_phase,
        }


def _iso(day: date) -> str:
    return day.isoformat()


def is_trading_day(day: date, holidays: set[str] | None = None) -> bool:
    if day.weekday() >= 5:
        return False
    return _iso(day) not in (holidays or set())


def previous_trading_day(day: date, holidays: set[str] | None = None) -> date:
    cursor = day - timedelta(days=1)
    for _ in range(_LOOKBACK_DAYS):
        if is_trading_day(cursor, holidays):
            return cursor
        cursor -= timedelta(days=1)
    raise ValueError(f"往前 {_LOOKBACK_DAYS} 天找不到交易日：{day.isoformat()}")


def session_phase(now: datetime, holidays: set[str] | None = None) -> str:
    if not is_trading_day(now.date(), holidays):
        return PHASE_NON_TRADING
    clock = now.time()
    if clock < _OPEN:
        return PHASE_PRE_OPEN
    if clock < _MORNING_CLOSE:
        return PHASE_TRADING
    if clock < _AFTERNOON_OPEN:
        return PHASE_LUNCH
    if clock < _CLOSE:
        return PHASE_TRADING
    return PHASE_POST_CLOSE


def reference_quote_day(now: datetime, holidays: set[str] | None = None) -> date:
    """此刻新鲜报价应有的日期。

    盘前（含休市日）应是上一交易日；开盘后是当天。这个口径用来区分
    「休市 / 盘前」与「个股停牌」——只看价格永远分不出来。
    """
    today = now.date()
    if is_trading_day(today, holidays) and now.time() >= _OPEN:
        return today
    return previous_trading_day(today, holidays)


def build_context(now: datetime, holidays: set[str] | None = None) -> FreshnessContext:
    return FreshnessContext(
        session_phase=session_phase(now, holidays),
        reference_quote_day=_iso(reference_quote_day(now, holidays)),
        now=now.isoformat(timespec="seconds"),
    )


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out:
        return None
    return out


def _quote_date(value: Any) -> str | None:
    if not isinstance(value, str) or len(value) < 10:
        return None
    candidate = value[:10]
    try:
        date.fromisoformat(candidate)
    except ValueError:
        return None
    return candidate


def _state(status: str, reason: str, context: FreshnessContext | None) -> QuoteState:
    return QuoteState(status=status, reason=reason,
                      reference_quote_day=(context.reference_quote_day if context else None),
                      session_phase=(context.session_phase if context else None))


def assess_quote(quote: Mapping[str, Any],
                 context: FreshnessContext | None) -> QuoteState:
    """判定一条行情快照能不能用于估值/盈亏。"""
    price = _num(quote.get("price"))
    if price is None or price <= 0:
        return _state(STATUS_UNKNOWN, "报价缺少有效现价，未判定时效", context)
    if context is None:
        return _state(STATUS_UNKNOWN, "缺少交易日历上下文，未判定时效", context)

    prev_close = _num(quote.get("prev_close"))
    amount = _num(quote.get("amount"))
    volume = _num(quote.get("volume"))
    quote_day = _quote_date(quote.get("quote_date") or quote.get("quoteDate"))
    reference = context.reference_quote_day

    if quote_day is not None and quote_day < reference:
        return _state(STATUS_STALE,
                      f"报价日期 {quote_day} 早于参考交易日 {reference}（个股停牌或数据陈旧）",
                      context)

    phase = context.session_phase
    if phase in (PHASE_POST_CLOSE, PHASE_NON_TRADING):
        no_trade = (amount is not None and amount <= 0
                    and (volume is None or volume <= 0)
                    and prev_close is not None and prev_close > 0
                    and abs(price - prev_close) < _PRICE_TOL)
        if no_trade:
            return _state(STATUS_STALE, "当日无成交（疑似停牌或废码），不能用于估值", context)
        return _state(STATUS_FRESH, "最近一个交易日的有效报价", context)

    if phase == PHASE_PRE_OPEN:
        if prev_close is not None and abs(price - prev_close) < _PRICE_TOL:
            return _state(STATUS_PRE_OPEN, "盘前报价 = 上一交易日收盘", context)
        return _state(STATUS_PRE_OPEN, "盘前集合竞价中，报价尚未成交", context)

    # 盘中（含午间休市）：零成交只标注，不排除——流动性差的票几分钟不成交是常态
    if amount is not None and amount <= 0:
        return _state(STATUS_UNKNOWN, "盘中尚无成交，可能停牌或流动性不足", context)
    return _state(STATUS_FRESH, "盘中有效报价", context)


def attach_freshness(quote: dict[str, Any],
                     context: FreshnessContext | None) -> dict[str, Any]:
    """把判定结果并进快照（不改原对象），供内核 ``apply_quotes`` 直接读取。"""
    if not isinstance(quote, dict):
        return quote
    state = assess_quote(quote, context)
    enriched = dict(quote)
    enriched["quote_status"] = state.status
    enriched["quote_reason"] = state.reason
    if state.reference_quote_day:
        enriched["quote_reference_day"] = state.reference_quote_day
    if context is not None:
        enriched["quote_session_phase"] = context.session_phase
    return enriched
