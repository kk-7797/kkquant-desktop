"""财务序列：累计值 → 单季 → TTM。

A 股财报给的是**报告期累计值（YTD）**：Q1 就是单季，H1 是半年累计，三季报是
前三季累计。直接拿 H1 当「二季度」会高估一倍——这是财务口径最常见的一类错。

本模块只认「累计值进、单季/TTM 出」，并把三条纪律写死在代码里：

* 上一期累计缺 → 该季 ``null``，**不插值、不拿半年报减一季报以外的办法凑**；
* TTM 必须四连续季，缺一季即 ``not_meaningful``，不拿三季冒充；
* ``qoq`` 只作拐点信号，不许当增速分母（季节性会把增长算成负）。

金额单位由调用方给（元 / 万元 / 亿元），这里不做换算，只校验单位合法。
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from .result import CalcError, CalcResult, calc_function, not_meaningful, ok
from .units import is_money_unit

__all__ = [
    "quarterize", "latest_quarter", "ttm_sum", "ttm_yoy", "qoq",
    "ttm_from_ytd", "ttm_yoy_from_ytd",
]

_QUARTER_ENDS = {(3, 31): 1, (6, 30): 2, (9, 30): 3, (12, 31): 4}
_YTD_MONTHS = (3, 6, 9, 12)


class _Missing(Exception):
    """内部信号：数据不够，转成 ``not_meaningful`` 而不是 error。"""

    def __init__(self, reason: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(reason)
        self.details = details or {}


def _parse_date(text: Any, label: str) -> date:
    if not isinstance(text, str) or len(text) != 10:
        raise CalcError(f"{label} 不是 YYYY-MM-DD：{text!r}")
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise CalcError(f"{label} 不是合法日期：{text!r}") from exc


def _quarter_index(period: str) -> tuple[int, int]:
    day = _parse_date(period, "报告期")
    quarter = _QUARTER_ENDS.get((day.month, day.day))
    if quarter is None:
        raise CalcError(f"{period} 不是季末日（只认 03-31 / 06-30 / 09-30 / 12-31）")
    return day.year, quarter


def _period_of(year: int, quarter: int) -> str:
    return {1: f"{year}-03-31", 2: f"{year}-06-30",
            3: f"{year}-09-30", 4: f"{year}-12-31"}[quarter]


def _shift(period: str, quarters: int) -> str:
    year, quarter = _quarter_index(period)
    index = year * 4 + (quarter - 1) + quarters
    return _period_of(index // 4, index % 4 + 1)


def _check_unit(unit: str, money: bool) -> None:
    if not unit:
        raise CalcError("缺少单位")
    if money and not is_money_unit(unit):
        raise CalcError(f"金额单位未知：{unit!r}")


def _points(items: Sequence[Mapping[str, Any]], label: str) -> list[tuple[str, float | None]]:
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)):
        raise CalcError(f"{label} 必须是序列")
    if not items:
        raise CalcError(f"{label} 为空")
    out: list[tuple[str, float | None]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            raise CalcError(f"{label} 每项必须是对象")
        period = item.get("period")
        if not isinstance(period, str):
            raise CalcError(f"{label} 缺少 period")
        _quarter_index(period)
        if period in seen:
            raise CalcError(f"{label} 报告期重复：{period}")
        seen.add(period)
        value = item.get("value")
        if value is None:
            out.append((period, None))
        elif isinstance(value, bool):
            raise CalcError(f"{label} 的 {period} 是布尔值")
        else:
            try:
                out.append((period, float(value)))
            except (TypeError, ValueError) as exc:
                raise CalcError(f"{label} 的 {period} 不是数值：{value!r}") from exc
    out.sort(key=lambda pair: pair[0])
    return out


@calc_function("quarterize")
def quarterize(cumulative: Sequence[Mapping[str, Any]], unit: str,
               *, money: bool = True) -> CalcResult:
    """累计值 → 单季。返回 ``value = 拆出的单季个数``，序列在 ``details.series``。"""
    _check_unit(unit, money)
    points = _points(cumulative, "累计值序列")
    by_year: dict[int, dict[int, tuple[str, float | None]]] = {}
    for period, value in points:
        year, quarter = _quarter_index(period)
        by_year.setdefault(year, {})[quarter] = (period, value)

    series: list[dict[str, Any]] = []
    for period, value in points:
        year, quarter = _quarter_index(period)
        if value is None:
            series.append({"period": period, "quarter": quarter, "value": None,
                           "reason": "当期累计值缺失"})
            continue
        if quarter == 1:
            series.append({"period": period, "quarter": 1, "value": value,
                           "reason": None})
            continue
        previous = by_year.get(year, {}).get(quarter - 1)
        if previous is None:
            series.append({"period": period, "quarter": quarter, "value": None,
                           "reason": f"缺少 {year} 年 Q{quarter - 1} 累计值，无法拆单季"})
            continue
        if previous[1] is None:
            series.append({"period": period, "quarter": quarter, "value": None,
                           "reason": f"{previous[0]} 累计值缺失，无法拆单季"})
            continue
        series.append({"period": period, "quarter": quarter,
                       "value": value - previous[1], "reason": None})

    produced = [row for row in series if row["value"] is not None]
    if not produced:
        return not_meaningful("没有任何一期能拆成单季", unit="期",
                              details={"series": series, "unit": unit})
    return ok(len(produced), "期", details={"series": series, "unit": unit,
                                            "input_periods": len(points)})


@calc_function("latest_quarter")
def latest_quarter(single_quarters: Sequence[Mapping[str, Any]], unit: str,
                   *, money: bool = True) -> CalcResult:
    """最近一期**有值**的单季。缺值的期不参与选择，但会在 details 里列出来。"""
    _check_unit(unit, money)
    points = _points(single_quarters, "单季序列")
    usable = [(p, v) for p, v in points if v is not None]
    if not usable:
        return not_meaningful("最近一期单季值缺失", unit=unit,
                              details={"periods": [p for p, _ in points], "unit": unit})
    period, value = usable[-1]
    return ok(value, unit, details={"period": period, "unit": unit,
                                    "missing": [p for p, v in points if v is None]})


def _quarter_map(single_quarters: Sequence[Mapping[str, Any]]) -> dict[str, float | None]:
    return dict(_points(single_quarters, "单季序列"))


def _window(values: dict[str, float | None], end_period: str, count: int) -> list[float]:
    periods = [_shift(end_period, -offset) for offset in range(count - 1, -1, -1)]
    missing = [p for p in periods if values.get(p) is None]
    if missing:
        raise _Missing(f"缺少 {len(missing)} 季（{', '.join(missing)}），不能算 {count} 季合计",
                       {"missing": missing, "periods": periods})
    return [float(values[p]) for p in periods]  # type: ignore[arg-type]


@calc_function("ttm_sum")
def ttm_sum(single_quarters: Sequence[Mapping[str, Any]], end_period: str,
            unit: str, *, money: bool = True) -> CalcResult:
    """最近四个连续单季之和。缺一季即 ``not_meaningful``。"""
    _check_unit(unit, money)
    _quarter_index(end_period)
    values = _quarter_map(single_quarters)
    try:
        window = _window(values, end_period, 4)
    except _Missing as miss:
        return not_meaningful(str(miss), unit=unit, details=miss.details)
    return ok(sum(window), unit,
              details={"end_period": end_period, "quarters": 4, "components": window})


@calc_function("ttm_yoy")
def ttm_yoy(single_quarters: Sequence[Mapping[str, Any]], end_period: str,
            unit: str, *, money: bool = True) -> CalcResult:
    """TTM 同比。需要 8 个连续单季；基期 TTM ≤ 0 时无意义。"""
    _check_unit(unit, money)
    _quarter_index(end_period)
    values = _quarter_map(single_quarters)
    base_period = _shift(end_period, -4)
    try:
        current = sum(_window(values, end_period, 4))
        base = sum(_window(values, base_period, 4))
    except _Missing as miss:
        return not_meaningful(str(miss), unit=unit, details=miss.details)
    details = {"end_period": end_period, "base_period": base_period,
               "ttm_current": current, "ttm_base": base}
    if base <= 0:
        return not_meaningful("基期 TTM ≤ 0，同比无意义", unit="小数", details=details)
    return ok(current / base - 1, "小数", details=details)


@calc_function("qoq")
def qoq(single_quarters: Sequence[Mapping[str, Any]], end_period: str,
        unit: str, *, money: bool = True) -> CalcResult:
    """单季环比。只作拐点信号：季节性行业（白酒 Q4、空调 Q2）不适用。"""
    _check_unit(unit, money)
    _quarter_index(end_period)
    values = _quarter_map(single_quarters)
    previous_period = _shift(end_period, -1)
    current = values.get(end_period)
    previous = values.get(previous_period)
    details = {"end_period": end_period, "previous_period": previous_period,
               "current": current, "previous": previous}
    if current is None or previous is None:
        return not_meaningful("本期或上期单季值缺失，环比无意义", unit="小数",
                              details=details)
    if previous <= 0:
        return not_meaningful("上期单季 ≤ 0，环比无意义", unit="小数", details=details)
    return ok(current / previous - 1, "小数", details=details)


def _span(period: Any) -> tuple[date, date, int, str]:
    if not isinstance(period, str) or period.count("..") != 1:
        raise CalcError(f"累计区间必须是 start..end：{period!r}")
    start_text, end_text = period.split("..")
    start = _parse_date(start_text, "区间起点")
    end = _parse_date(end_text, "区间终点")
    if end <= start:
        raise CalcError(f"区间终点必须晚于起点：{period!r}")
    months = int(round(((end - start).days + 1) / 30.44))
    if months not in _YTD_MONTHS:
        raise CalcError(f"区间长度 {months} 个月，只认 3 / 6 / 9 / 12 个月：{period!r}")
    return start, end, months, period


def _ytd_entries(items: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(items, Sequence) or isinstance(items, (str, bytes)) or not items:
        raise CalcError("累计区间序列为空")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, Mapping):
            raise CalcError("累计区间每项必须是对象")
        start, end, months, key = _span(item.get("period"))
        if key in seen:
            raise CalcError(f"累计区间重复：{key}")
        seen.add(key)
        value = item.get("value")
        if value is not None and not isinstance(value, bool):
            try:
                value = float(value)
            except (TypeError, ValueError) as exc:
                raise CalcError(f"{key} 的数值非法：{value!r}") from exc
        elif isinstance(value, bool):
            raise CalcError(f"{key} 是布尔值")
        out.append({"start": start, "end": end, "months": months, "key": key,
                    "value": value})
    out.sort(key=lambda row: row["end"])
    return out


def _entry_at(entries: list[dict[str, Any]], ref: str) -> dict[str, Any]:
    """按区间字符串或报告期末日期定位一条累计值。"""
    row = next((item for item in entries if item["key"] == ref), None)
    if row is not None:
        return row
    day = _parse_date(ref, "报告期")
    row = next((item for item in entries if item["end"] == day), None)
    if row is None:
        raise CalcError(f"找不到报告期为 {ref} 的累计值")
    return row


def _ttm_from_entries(entries: list[dict[str, Any]], ref: str) -> tuple[float, dict[str, Any]]:
    current = _entry_at(entries, ref)
    end_period = current["key"]
    if current["value"] is None:
        raise _Missing(f"{end_period} 的累计值缺失", {"end_period": end_period})
    if current["months"] == 12:
        return current["value"], {"method": "full_year", "periods": [end_period],
                                  "components": [current["value"]]}

    prior_fy = next((row for row in entries
                     if row["end"] == current["start"] - timedelta(days=1)
                     and row["months"] == 12), None)
    if prior_fy is None:
        raise _Missing("缺少上一完整年度累计值", {"end_period": end_period,
                                                 "expected_end": str(current["start"] - timedelta(days=1))})
    if prior_fy["value"] is None:
        raise _Missing(f"{prior_fy['key']} 的累计值缺失", {"end_period": end_period})
    prior_same = next((row for row in entries
                       if row["start"] == prior_fy["start"]
                       and row["months"] == current["months"]), None)
    if prior_same is None or prior_same["value"] is None:
        raise _Missing("缺少上年同期累计值", {"end_period": end_period,
                                              "months": current["months"]})
    ttm = current["value"] + prior_fy["value"] - prior_same["value"]
    return ttm, {"method": "ytd_bridge", "periods": [end_period, prior_fy["key"],
                                                     prior_same["key"]],
                 "components": [current["value"], prior_fy["value"], prior_same["value"]]}


@calc_function("ttm_from_ytd")
def ttm_from_ytd(cumulative: Sequence[Mapping[str, Any]], end_period: str,
                 unit: str, *, money: bool = True) -> CalcResult:
    """累计区间推 TTM：当期累计 + 上一完整年度 − 上年同期累计。"""
    _check_unit(unit, money)
    entries = _ytd_entries(cumulative)
    try:
        ttm, details = _ttm_from_entries(entries, end_period)
    except _Missing as miss:
        return not_meaningful(str(miss), unit=unit,
                              details={**miss.details, "unit": unit})
    return ok(ttm, unit, details={**details, "unit": unit, "end_period": end_period})


@calc_function("ttm_yoy_from_ytd")
def ttm_yoy_from_ytd(cumulative: Sequence[Mapping[str, Any]], end_period: str,
                     unit: str, *, money: bool = True) -> CalcResult:
    """TTM 同比（数据源只给累计区间时用）。需要三年同一口径的累计值。"""
    _check_unit(unit, money)
    entries = _ytd_entries(cumulative)
    try:
        current_ttm, current_details = _ttm_from_entries(entries, end_period)
    except _Missing as miss:
        return not_meaningful(str(miss), unit=unit,
                              details={**miss.details, "unit": unit})
    current = _entry_at(entries, end_period)
    end_period = current["key"]
    try:
        base_key = str(current["end"].replace(year=current["end"].year - 1))
    except ValueError:  # 2 月 29 日
        base_key = str(current["end"].replace(year=current["end"].year - 1, day=28))
    try:
        base_ttm, base_details = _ttm_from_entries(entries, base_key)
    except _Missing as miss:
        return not_meaningful(f"上年同期 TTM 不可算：{miss}", unit=unit,
                              details={**miss.details, "unit": unit})
    except CalcError:
        return not_meaningful(f"缺少报告期为 {base_key} 的上年同期累计值", unit=unit,
                              details={"end_period": end_period, "base_period": base_key,
                                       "unit": unit})
    details = {"end_period": end_period, "base_period": base_key,
               "ttm_current": current_ttm, "ttm_base": base_ttm,
               "current_components": current_details, "base_components": base_details,
               "unit": unit}
    if base_ttm <= 0:
        return not_meaningful("基期 TTM ≤ 0，同比无意义", unit="小数", details=details)
    return ok(current_ttm / base_ttm - 1, "小数", details=details)
