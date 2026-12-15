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
from pathlib import Path
from typing import Any

from ..clients.hours import reload_holidays
from ..trading_calendar import (
    CALENDAR_INDEX,
    derive_holidays,
    derive_index_days,
    load_holidays,
    normalize_calendar_day,
    parse_calendar_payload,
    save_holidays,
)

__all__ = [
    "CALENDAR_CAPABILITY",
    "CALENDAR_INDEX",
    "DEFAULT_LOOKBACK_DAYS",
    "DEFAULT_LOOKAHEAD_DAYS",
    "INDEX_SOURCE_PREFIX",
    "apply_holiday_snapshot",
    "sync_calendar",
    "calendar_view",
]

CALENDAR_CAPABILITY = "calendar.trading"

#: 默认同步窗口：往前一年（覆盖回测常用的中长区间）、往后两个月（覆盖已排期休市）。
DEFAULT_LOOKBACK_DAYS = 365
DEFAULT_LOOKAHEAD_DAYS = 60

#: 反推快照的 source 前缀，写在 ``trading_calendar.source`` 里，界面和接口据此区分来源。
INDEX_SOURCE_PREFIX = "index.kline"

GATEWAY_SOURCE = "fqgate"

#: 「放假安排证明会开市」的那部分日子单独标来源：它们不是成交出来的证据，
#: 而是官方放假安排推出来的，混在一起会让「快照里有几天是推断的」说不清。
OFFICIAL_OPEN_SOURCE = "fqgate.open"

#: 窗口开头与第一个交易日之间最多容忍多少天空白（A 股最长连休：春节 / 国庆 9 天）。
#: 超过它就不再是「假期」而是「这份日历没覆盖到这里」。
_MAX_HOLIDAY_GAP_DAYS = 12

#: 交易日序列至少要铺满窗口的一半，才拿它去推断「哪天休市」。
_MIN_COVERAGE_RATIO = 0.5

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
    try:
        days = await derive_index_days(client, begin, finish, market=market)
    except Exception as exc:  # noqa: BLE001 —— 反推也失败时按「没有来源」处理
        return [], "", f"指数日线也取不到（{type(exc).__name__}：{exc}）"
    if not days:
        venue, code = target or ("—", "—")
        return [], "", f"指数 {venue}.{code} 在这个区间没有日线"
    venue, code = target or ("—", "—")
    return days, f"{INDEX_SOURCE_PREFIX}:{venue}.{code}", ""


def _holiday_dir(store: Any, data_dir: str | Path | None) -> Path | None:
    """节假日文件放哪：默认跟数据仓同目录（``settings.data_dir``）。

    显式给了 ``data_dir`` 就用它；否则从 ``store.db_path`` 的父目录推——生产里
    数据仓就是 ``data_dir/quant_desk.sqlite3``，两者天然同一个目录，不必再多传一个
    参数（多传一次就多一处可能传错）。拿不到就返回 ``None``，跳过这一步。
    """
    if data_dir is not None:
        return Path(data_dir)
    db_path = getattr(store, "db_path", None)
    return Path(db_path).parent if db_path is not None else None


def apply_holiday_snapshot(days: list[str], begin: str, finish: str,
                           data_dir: str | Path | None) -> dict[str, Any] | None:
    """把一次刚同步到的交易日序列导成节假日文件（休市日 = 工作日 − 交易日）。

    为什么日历要顺手管节假日：``trading_holidays.json`` 原本只有模拟盘结算
    （``trading_calendar.sync_holidays``）会写，于是在没开过模拟盘的机器上，
    交易时段判定、报价时效判定这些行情侧消费者一直只按周一~周五算，国庆、
    春节照样被当成盘中。日历既然已经算出「哪天开市」，就在同一处把补集写到
    文件里，不必让每个消费者各自去问日历。

    边界与 ``sync_holidays`` 共用同一套（``derive_holidays``）：只判到日历真正
    覆盖到的最后一天、日历疑似不完整就不落盘、区间内**双向**以日历为准。
    ``data_dir`` 为空表示调用方没给落点，直接跳过（保持原有行为）。
    """
    if data_dir is None:
        return None
    lo, hi = date.fromisoformat(begin), date.fromisoformat(finish)
    iso = sorted(day for day in (normalize_calendar_day(v) for v in days or ()) if day)
    if not iso:
        return {"ok": False, "reason": "没有可用交易日，节假日文件保持不变"}
    # 只查开头：结尾本来就会被 derive_holidays 收到「最后一个已收盘交易日」，
    # 而同步窗口有意往后多看 60 天（未来的开市日排不出来，不判）。
    # 开头空太多只有一种解释——这份日历没覆盖到窗口起点，那段没有证据。
    head = date.fromisoformat(iso[0])
    if head - lo > timedelta(days=_MAX_HOLIDAY_GAP_DAYS):
        return {"ok": False, "reason": "日历没覆盖到区间开头，节假日文件保持不变"}
    # 覆盖不到窗口一半时也别动文件：这次同步只拿到零头（源只回几根线），
    # 却会把「零头之外」全判成休市。日历照样落库，只是不据此改节假日。
    span = date.fromisoformat(iso[-1]) - head
    if span < (hi - lo) * _MIN_COVERAGE_RATIO:
        return {"ok": False, "reason": "日历只覆盖了区间的一小部分，节假日文件保持不变"}
    derived = derive_holidays(iso, begin=lo, end=hi)
    if derived is None:
        return {"ok": False, "reason": "交易日历不完整或区间内没有工作日，节假日文件保持不变"}
    old = load_holidays(data_dir)
    merged = (old - derived.judged) | derived.holidays
    if not save_holidays(data_dir, merged):
        return {"ok": False, "reason": "节假日文件写入失败"}
    # 同一进程里的交易时段判定按 mtime 才会重读，这里强制刷一次；别处进程靠 mtime 自愈。
    reload_holidays(force=True)
    return {
        "ok": True,
        "written": len(derived.holidays),
        "added": len(merged - old),
        "removed": len(old - merged),
        "judgedUntil": derived.covered_until,
        "total": len(merged),
    }


async def sync_calendar(store: Any, client: Any, *, start: str | None = None,
                        end: str | None = None, market: str = "CN",
                        today: date | None = None,
                        data_dir: str | Path | None = None) -> dict[str, Any]:
    """同步一次交易日历并落库：先问网关日历，退一步按指数日线反推。

    返回值只用于界面提示，不抛异常：两条来源都拿不到就保持现有快照不变，并把两边的
    原因都写进 ``error``——日历旧几天比日历被清空要好得多。落库成功后顺带把休市日
    导进节假日文件（见 ``apply_holiday_snapshot``），``data_dir`` 缺省跟数据仓同目录。
    """
    begin, finish = _window(start, end, today)
    target_dir = _holiday_dir(store, data_dir)
    base = {"start": begin, "end": finish, "written": 0, "firstDay": None,
            "lastDay": None, "error": None, "source": None, "derived": False,
            "holidays": None, "openDays": 0, "holidayCoveredUntil": None}

    # 1) 网关日历：最可信，直接就是官方口径
    reason = "没有可用的交易日历来源（本地网关未就绪）"
    if client is not None and hasattr(client, "trading_days"):
        try:
            payload = await client.trading_days(begin.replace("-", ""), finish.replace("-", ""))
            # 认「摘要式」（kkdate 2.0.14：data[0].trading_days）与「行式」两种形状
            calendar = parse_calendar_payload(payload)
            days = _trim(calendar.days, begin, finish)
            # 放假安排给的未来开市日：指数反推永远排不出来，却正是「明天开不开市」
            # 唯一能有的答案。只收窗口内、且不与已证实交易日重复的部分。
            upcoming = sorted(set(_trim(calendar.open_days, begin, finish)) - set(days))
            if days:
                written = store.upsert_trading_calendar(days, source=GATEWAY_SOURCE, market=market)
                if upcoming:
                    written += store.upsert_trading_calendar(
                        upcoming, source=OFFICIAL_OPEN_SOURCE, market=market)
                horizon = [day for day in (*days, *upcoming) if day <= finish]
                return {**base, "ok": True, "written": written, "source": GATEWAY_SOURCE,
                        "firstDay": min(horizon), "lastDay": max(horizon),
                        "openDays": len(upcoming),
                        "holidayCoveredUntil": calendar.holiday_covered_until or None,
                        # 节假日文件也用「已证实 + 放假安排」的并集来算：这样 2027 年元旦、
                        # 春节这些还没到的休市日，交易时段判定当天就能认出来。
                        "holidays": apply_holiday_snapshot(
                            sorted({*days, *upcoming}), begin, finish, target_dir)}
            reason = "网关返回里没有可用日期"
        except Exception as exc:  # noqa: BLE001 —— 同步失败不影响已有快照
            reason = f"网关日历不可用（{type(exc).__name__}：{exc}）"

    # 2) 指数日线反推：指数不停牌，日期序列就是交易日
    days, source, why = await _derive_from_index(client, begin, finish, market)
    if days:
        written = store.upsert_trading_calendar(days, source=source, market=market)
        return {**base, "ok": True, "written": written, "source": source, "derived": True,
                "firstDay": days[0], "lastDay": days[-1], "priorError": reason,
                "holidays": apply_holiday_snapshot(days, begin, finish, target_dir),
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
