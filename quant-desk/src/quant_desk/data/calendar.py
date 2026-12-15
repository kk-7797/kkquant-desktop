"""交易日历快照：把真实的交易日历落到本机，离线时也有「哪天该开市」。

有两条来源，按可信度排序：

1. 网关日历端点 ``/v1/market/calendar/trading-days``（``clients/fqgate.py``）——真正的
   官方日历，一步到位；
2. **指数日线反推**：指数不停牌、每个开市日都有 K 线，所以拿它的日期序列当日历。这不是
   退而求其次的将就——它比「个股日线并集」强的地方在于个股会停牌，指数不会。

两条都拿不到才放弃。为什么要落本机：区间缺口判定、跨休市涨跌、回测对齐一旦依赖在线接口，
断网就退化成本机日线并集，整段休市期靠并集看不出来（谁都没数据，看着像「没缺」）。

读的时候只读本地；同步失败不改动已有快照（宁可日历旧几天，也不把日历抹空）。
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from ..trading_calendar import parse_calendar_dates

__all__ = [
    "CALENDAR_CAPABILITY",
    "CALENDAR_INDEX",
    "DEFAULT_LOOKBACK_DAYS",
    "DEFAULT_LOOKAHEAD_DAYS",
    "INDEX_SOURCE_PREFIX",
    "sync_calendar",
    "calendar_view",
]

CALENDAR_CAPABILITY = "calendar.trading"

#: 默认同步窗口：往前一年（覆盖回测常用的中长区间）、往后两个月（覆盖已排期休市）。
DEFAULT_LOOKBACK_DAYS = 365
DEFAULT_LOOKAHEAD_DAYS = 60

#: 反推用哪个指数：上证指数全市场开市日都在，且成分股停牌不影响它。
CALENDAR_INDEX: dict[str, tuple[str, str]] = {"CN": ("SH", "000001")}

#: 反推快照的 source 前缀，写在 ``trading_calendar.source`` 里，界面和接口据此区分来源。
INDEX_SOURCE_PREFIX = "index.kline"

GATEWAY_SOURCE = "fqgate"

INDEX_NOTE = ("这份日历按上证指数日线反推：节假日自然消失，但指数自己缺一天和休市分不开，"
              "所以它证明「哪天开市」比证明「哪天休市」更可靠。反推只能覆盖到最近一个已收盘"
              "的交易日，未来的开市日排不出来——那段要用网关日历。")


def _window(start: str | None, end: str | None, today: date | None = None) -> tuple[str, str]:
    anchor = today or date.today()
    begin = start or (anchor - timedelta(days=DEFAULT_LOOKBACK_DAYS)).isoformat()
    finish = end or (anchor + timedelta(days=DEFAULT_LOOKAHEAD_DAYS)).isoformat()
    return str(begin)[:10], str(finish)[:10]


def _trim(days: Any, begin: str, finish: str) -> list[str]:
    return sorted({day for day in days if day and begin <= day <= finish})


async def _derive_from_index(client: Any, begin: str, finish: str,
                             market: str) -> tuple[list[str], str, str]:
    """按指数日线反推交易日。返回 ``(days, source, why)``，拿不到时 ``days`` 为空。"""
    target = CALENDAR_INDEX.get(market)
    if not target:
        return [], "", f"没有 {market} 市场的指数日线可用"
    if not hasattr(client, "klines"):
        return [], "", "本地网关不支持日线查询"
    venue, code = target
    try:
        rows = await client.klines(venue, code, start_date=begin, end_date=finish,
                                   interval="day", adjust="none")
    except Exception as exc:  # noqa: BLE001 —— 反推也失败时按「没有来源」处理
        return [], "", f"指数日线也取不到（{type(exc).__name__}：{exc}）"
    days = _trim((str((r or {}).get("date") or "")[:10] for r in rows or []
                  if isinstance(r, dict)), begin, finish)
    if not days:
        return [], "", f"指数 {venue}.{code} 在这个区间没有日线"
    return days, f"{INDEX_SOURCE_PREFIX}:{venue}.{code}", ""


async def sync_calendar(store: Any, client: Any, *, start: str | None = None,
                        end: str | None = None, market: str = "CN",
                        today: date | None = None) -> dict[str, Any]:
    """同步一次交易日历并落库：先问网关日历，退一步按指数日线反推。

    返回值只用于界面提示，不抛异常：两条来源都拿不到就保持现有快照不变，并把两边的
    原因都写进 ``error``——日历旧几天比日历被清空要好得多。
    """
    begin, finish = _window(start, end, today)
    base = {"start": begin, "end": finish, "written": 0, "firstDay": None,
            "lastDay": None, "error": None, "source": None, "derived": False}

    # 1) 网关日历：最可信，直接就是官方口径
    reason = "没有可用的交易日历来源（本地网关未就绪）"
    if client is not None and hasattr(client, "trading_days"):
        try:
            payload = await client.trading_days(begin.replace("-", ""), finish.replace("-", ""))
            days = _trim((day for day in parse_calendar_dates(payload)), begin, finish)
            if days:
                written = store.upsert_trading_calendar(days, source=GATEWAY_SOURCE, market=market)
                return {**base, "ok": True, "written": written, "source": GATEWAY_SOURCE,
                        "firstDay": days[0], "lastDay": days[-1]}
            reason = "网关返回里没有可用日期"
        except Exception as exc:  # noqa: BLE001 —— 同步失败不影响已有快照
            reason = f"网关日历不可用（{type(exc).__name__}：{exc}）"

    # 2) 指数日线反推：指数不停牌，日期序列就是交易日
    days, source, why = await _derive_from_index(client, begin, finish, market)
    if days:
        written = store.upsert_trading_calendar(days, source=source, market=market)
        return {**base, "ok": True, "written": written, "source": source, "derived": True,
                "firstDay": days[0], "lastDay": days[-1], "priorError": reason,
                "note": INDEX_NOTE}

    return {**base, "ok": False,
            "error": f"{reason}；{why or '指数日线也没取到'}，保持现有快照不变"}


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
    sources = [s for s in (status.get("sources") or []) if s.get("source")]
    kinds = {"index" if str(s["source"]).startswith(INDEX_SOURCE_PREFIX) else "gateway"
             for s in sources}
    if not kinds:
        kind = None
        note = ("只读本机快照：没同步过时为空，同步要显式 refresh=1。"
                "这份日历只回答「哪天开市」，不回答「这只股票停没停牌」。")
    elif len(kinds) > 1:
        kind = "mixed"
        listed = "、".join(f"{s['source']}（{s['days']} 天）" for s in sources)
        note = (f"快照里混了两种来源：{listed}。区间不同步会让两侧日期口径不一致，"
                "重新用同一个区间同步一次即可统一。")
    elif "index" in kinds:
        kind = "index"
        note = f"{INDEX_NOTE}来源：{sources[0]['source']}。"
    else:
        kind = "gateway"
        note = "来源：本地网关日历。这份日历只回答「哪天开市」，不回答「这只股票停没停牌」。"
    return {
        "capability": CALENDAR_CAPABILITY,
        "market": market,
        "snapshot": status,
        "requested": {"start": start, "end": end},
        "days": days,
        "count": len(days),
        "coverageGaps": gaps,
        "sourceKind": kind,
        "note": note,
    }
