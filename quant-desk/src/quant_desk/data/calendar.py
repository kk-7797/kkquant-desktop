"""交易日历快照：把网关的交易日历落到本机，离线时也有「哪天该开市」。

网关有 ``/v1/market/calendar/trading-days``（``clients/fqgate.py``），但那是在线接口：
区间缺口判定、跨休市涨跌、回测对齐一旦依赖它，断网或网关没起就退化成本机日线并集——
整段休市期靠并集看不出来（谁都没数据，看着像「没缺」）。

所以这里只做一件事：同步时出网拉一次，落进 ``trading_calendar`` 表；读的时候只读本地。
同步失败不改动已有快照（宁可日历旧几天，也不把日历抹空）。
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..trading_calendar import parse_calendar_dates

__all__ = [
    "CALENDAR_CAPABILITY",
    "DEFAULT_LOOKBACK_DAYS",
    "DEFAULT_LOOKAHEAD_DAYS",
    "sync_calendar",
    "calendar_view",
]

CALENDAR_CAPABILITY = "calendar.trading"

#: 默认同步窗口：往前一年（覆盖回测常用的中长区间）、往后两个月（覆盖已排期休市）。
DEFAULT_LOOKBACK_DAYS = 365
DEFAULT_LOOKAHEAD_DAYS = 60


def _window(start: str | None, end: str | None, today: date | None = None) -> tuple[str, str]:
    anchor = today or date.today()
    begin = start or (anchor - timedelta(days=DEFAULT_LOOKBACK_DAYS)).isoformat()
    finish = end or (anchor + timedelta(days=DEFAULT_LOOKAHEAD_DAYS)).isoformat()
    return str(begin)[:10], str(finish)[:10]


async def sync_calendar(store: Any, client: Any, *, start: str | None = None,
                        end: str | None = None, market: str = "CN",
                        today: date | None = None) -> dict[str, Any]:
    """从网关拉一次交易日历并落库。

    返回值只用于界面提示，不抛异常：取不到就保持现有快照不变，并把原因写进
    ``error``——日历旧几天比日历被清空要好得多。
    """
    begin, finish = _window(start, end, today)
    if client is None or not hasattr(client, "trading_days"):
        return {"ok": False, "start": begin, "end": finish, "written": 0,
                "error": "没有可用的交易日历来源（本地网关未就绪）"}
    try:
        payload = await client.trading_days(begin.replace("-", ""), finish.replace("-", ""))
    except Exception as exc:  # noqa: BLE001 —— 同步失败不影响已有快照
        return {"ok": False, "start": begin, "end": finish, "written": 0,
                "error": f"取交易日历失败（{type(exc).__name__}），保持现有快照不变"}
    days = sorted(day for day in parse_calendar_dates(payload) if begin <= day <= finish)
    if not days:
        return {"ok": False, "start": begin, "end": finish, "written": 0,
                "error": "网关返回里没有可用日期，保持现有快照不变"}
    written = store.upsert_trading_calendar(days, source="fqgate", market=market)
    return {"ok": True, "start": begin, "end": finish, "written": written,
            "firstDay": days[0], "lastDay": days[-1], "error": None}


def calendar_view(store: Any, *, start: str | None = None, end: str | None = None,
                  market: str = "CN") -> dict[str, Any]:
    """只读本地快照。没同步过时 ``days`` 为空——这是真实状态，不是故障。"""
    status = store.trading_calendar_status(market=market)
    days = store.trading_calendar_days(start=start, end=end, market=market)
    # 区间内是否连着：中间缺天说明这段时间没同步过，别当成休市
    gaps: list[list[str]] = []
    for prev, cur in zip(days, days[1:], strict=False):
        if (date.fromisoformat(cur) - date.fromisoformat(prev)).days > 4:
            gaps.append([prev, cur])
    return {
        "capability": CALENDAR_CAPABILITY,
        "market": market,
        "snapshot": status,
        "requested": {"start": start, "end": end},
        "days": days,
        "count": len(days),
        "coverageGaps": gaps,
        "note": ("只读本机快照：没同步过时为空，同步要显式 refresh=1。"
                 "这份日历只回答「哪天开市」，不回答「这只股票停没停牌」。"),
    }
