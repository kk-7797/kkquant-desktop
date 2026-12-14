"""财报事件：公告日反应与业绩超预期。

这里只做「取好的行情 + 取好的事件」之间的对齐与统计，不取数、不定事件好坏。

公告反应的两条口径（与交易所披露时点绑定，错了会整体偏移一天）：

* ``before_open`` / ``during``：公告后第一个交易日为反应日（盘中披露算当日）；
* ``after_close``：披露当晚，反应日为**下一个**交易日。

同一反应日有多条公告时合并成一条并保留原始 id，避免同一天重复计数把均值拉偏。
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .result import CalcError, CalcResult, calc_function, not_meaningful, ok
from .units import as_number

__all__ = ["earnings_reaction", "earnings_surprise"]

_TIMINGS = ("before_open", "during", "after_close")
_MAX_EVENTS = 40
_MAX_KLINES = 4000


def _klines(rows: Sequence[Mapping[str, Any]]) -> list[tuple[str, float]]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)):
        raise CalcError("klines 必须是序列")
    if not 2 <= len(rows) <= _MAX_KLINES:
        raise CalcError(f"klines 条数 {len(rows)} 超出范围（2–{_MAX_KLINES}）")
    out: list[tuple[str, float]] = []
    previous = ""
    for row in rows:
        if not isinstance(row, Mapping):
            raise CalcError("klines 每项必须是对象")
        day = row.get("date")
        if not isinstance(day, str) or len(day) != 10:
            raise CalcError(f"K 线日期非法：{day!r}")
        if previous and day <= previous:
            raise CalcError("klines 必须按日期升序且不重复")
        previous = day
        close = as_number("收盘价", row.get("close"))
        if close <= 0:
            raise CalcError(f"{day} 收盘价必须为正")
        out.append((day, close))
    return out


def _events(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    if not isinstance(rows, Sequence) or isinstance(rows, (str, bytes)) or not rows:
        raise CalcError("events 为空")
    if len(rows) > _MAX_EVENTS:
        raise CalcError(f"events 超过 {_MAX_EVENTS} 条")
    out: list[dict[str, str]] = []
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            raise CalcError("events 每项必须是对象")
        day = row.get("date")
        if not isinstance(day, str) or len(day) != 10:
            raise CalcError(f"事件日期非法：{day!r}")
        timing = row.get("timing", "before_open")
        if timing not in _TIMINGS:
            raise CalcError(f"事件时点未知：{timing!r}")
        event_id = row.get("id") or f"e{index + 1:02d}"
        out.append({"id": str(event_id), "date": day, "timing": timing})
    out.sort(key=lambda item: item["date"])
    return out


@calc_function("earnings_reaction")
def earnings_reaction(klines: Sequence[Mapping[str, Any]],
                      events: Sequence[Mapping[str, Any]], *,
                      lookback: int = 4) -> CalcResult:
    """公告日涨跌统计：返回最近一次之前、最多 ``lookback`` 次的平均绝对涨跌。"""
    if isinstance(lookback, bool) or not isinstance(lookback, int) or not 1 <= lookback <= 10:
        raise CalcError(f"lookback 必须是 1–10 的整数：{lookback!r}")
    bars = _klines(klines)
    items = _events(events)

    reactions: list[dict[str, Any]] = []
    pending: list[str] = []
    skipped: list[dict[str, str]] = []

    for event in items:
        index = next((i for i, (day, _) in enumerate(bars)
                      if (day >= event["date"] if event["timing"] != "after_close"
                          else day > event["date"])), None)
        if index is None:
            pending.append(event["id"])
            continue
        if index == 0:
            skipped.append({"id": event["id"], "reason": "事件前没有可用行情"})
            continue
        change = bars[index][1] / bars[index - 1][1] - 1
        reactions.append({"id": event["id"], "event_date": event["date"],
                          "reaction_date": bars[index][0], "change": change})

    merged: dict[str, dict[str, Any]] = {}
    for row in reactions:
        slot = merged.get(row["reaction_date"])
        if slot is None:
            merged[row["reaction_date"]] = {"reaction_date": row["reaction_date"],
                                            "ids": [row["id"]], "change": row["change"]}
        else:
            slot["ids"].append(row["id"])
    sequence = [merged[day] for day in sorted(merged)]

    details: dict[str, Any] = {
        "reactions": sequence,
        "pending": pending,
        "skipped": skipped,
        "merged": len(reactions) - len(sequence),
        "lookback": lookback,
    }
    if not sequence:
        return not_meaningful("没有可计算的事件反应", unit="小数", details=details)

    latest = sequence[-1]
    prior = sequence[:-1][-lookback:]
    details["latest"] = latest
    if not prior:
        return not_meaningful("只有一次可算事件，给不出平均反应", unit="小数",
                              details=details)
    mean_abs = sum(abs(row["change"]) for row in prior) / len(prior)
    details["sample"] = len(prior)
    details["latest_abs_over_mean"] = abs(latest["change"]) / mean_abs if mean_abs else None
    return ok(mean_abs, "小数", details=details)


@calc_function("earnings_surprise")
def earnings_surprise(actual: Any, estimate: Any = None, *,
                      low: Any = None, high: Any = None,
                      unit: str = "") -> CalcResult:
    """业绩超预期幅度：``(实际 − 预期) / |预期|``。

    没有一致预期值时，用区间中点代替，并在 ``details`` 里明示
    ``estimate_is_midpoint``——中点不是一致预期，报告里必须这么说。
    """
    real = as_number("实际值", actual)
    midpoint = False
    if estimate is None:
        if low is None or high is None:
            raise CalcError("没有一致预期时，必须同时给区间上下限")
        floor = as_number("区间下限", low)
        ceiling = as_number("区间上限", high)
        if ceiling < floor:
            raise CalcError("区间上限小于下限")
        expected = (floor + ceiling) / 2
        midpoint = True
    else:
        expected = as_number("一致预期", estimate)
        floor = as_number("区间下限", low) if low is not None else None
        ceiling = as_number("区间上限", high) if high is not None else None

    details = {"actual": real, "estimate": expected, "unit": unit or None,
               "estimate_is_midpoint": midpoint,
               "low": floor, "high": ceiling}
    if expected == 0:
        return not_meaningful("预期为 0，超预期幅度无定义", unit="小数", details=details)

    value = (real - expected) / abs(expected)
    if floor is not None and ceiling is not None:
        position = ("below" if real < floor else
                    "above" if real > ceiling else "within")
    else:
        position = "above" if real > expected else "below" if real < expected else "within"
    details["position"] = position
    details["position_label"] = {"below": "低于预期区间",
                                 "within": "落在预期区间内",
                                 "above": "高于预期区间"}[position]
    return ok(value, "小数", details=details)
