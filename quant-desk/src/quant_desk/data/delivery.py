"""P3b：把本地派生数据投递到策略运行时。

运行时只把一根 K 线交给策略，不开放任意取数。P3b 的投递方式是把
``limit.pool`` / ``profile.security`` 的当日结果展开成数据线上的标量：

- ``limit_up`` / ``limit_down``：当日是否涨停 / 跌停；
- ``limit_streak``：连续涨停天数；
- ``first_board``：是否首板（未知为 NaN）；
- ``limit_broken``：盘中触板但未封住；
- ``limit_pct`` / ``lot_size``：证券画像里的涨跌幅上限与每手股数。

**没有派生结果就是 NaN，不补 0**。``0`` 表示“确认不是涨停”，与“没算过”
不是一回事；策略若把 NaN 当 0 使用，会在回测里自然得到 ``False``，但检查
``math.isnan`` 的代码能区分。必需能力在最新交易日缺结果时直接拒绝运行，
避免拿旧池子做今天的决策。
"""
from __future__ import annotations

import math
from typing import Any

from .bundle import DataBundle

__all__ = [
    "DERIVED_CAPABILITIES", "DERIVED_LINES", "DerivedCoverageError",
    "attach_derived",
]

DERIVED_CAPABILITIES = ("limit.pool", "profile.security")
DERIVED_LINES = ("limit_up", "limit_down", "limit_streak", "first_board",
                 "limit_broken", "limit_pct", "lot_size")

_NAN = float("nan")
# 只有这些状态带确定的涨跌停结论；unknown/suspended/空值都不能假装成 0。
_LIMIT_KINDS = ("up", "down", "broken_up", "broken_down", "none")


class DerivedCoverageError(RuntimeError):
    """必需派生能力没有可用结果，或最新交易日缺结果。"""

    def __init__(self, capability: str, message: str) -> None:
        super().__init__(message)
        self.capability = capability
        self.message = message


def _bar_day(bar: dict[str, Any]) -> str:
    return str(bar.get("date") or bar.get("day") or "")[:10]


def _flag(value: Any) -> float:
    if value is None:
        return _NAN
    return 1.0 if bool(value) else 0.0


def _number(value: Any) -> float:
    if value is None or value == "":
        return _NAN
    try:
        return float(value)
    except (TypeError, ValueError):
        return _NAN


def _limit_fields(payload: dict[str, Any]) -> dict[str, float]:
    kind = str(payload.get("limitType") or "")
    # unknown / suspended / 空值都没有可用收盘结论：整组留 NaN。
    # 尤其不能把 unknown 写成 0——0 表示“确认不是涨停”，会诱导策略当成安全日。
    if kind not in _LIMIT_KINDS:
        return {
            "limit_up": _NAN,
            "limit_down": _NAN,
            "limit_streak": _NAN,
            "first_board": _NAN,
            "limit_broken": _NAN,
        }
    return {
        "limit_up": 1.0 if kind == "up" else 0.0,
        "limit_down": 1.0 if kind == "down" else 0.0,
        "limit_streak": _number(payload.get("streak")) if kind == "up" else 0.0,
        # 非涨停日也是“确认不是首板”，与 limit_up=0 同口径；
        # 首根 K 线不知道前一日时 payload 为 null，仍按 NaN 处理。
        "first_board": _flag(payload.get("firstBoard")),
        "limit_broken": 1.0 if bool(payload.get("broken")) else 0.0,
    }


def _profile_fields(payload: dict[str, Any]) -> dict[str, float]:
    lot = _number(payload.get("lotSize"))
    # 派生层用 0 表示“板块未知、每手数算不出来”，不能当成真的 0 股。
    if lot <= 0:
        lot = _NAN
    return {
        "limit_pct": _number(payload.get("limitPct")),
        "lot_size": lot,
    }


def _rows_by_day(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    stamps: dict[str, str] = {}
    for row in rows:
        day = str(row.get("asOf") or "")[:10]
        payload = row.get("payload")
        if day and isinstance(payload, dict) and payload:
            if str(payload.get("limitType") or "") not in _LIMIT_KINDS:
                continue
            # 规则升级后同一天可能有多版本；取最后生成的那条，不能靠查询顺序。
            stamp = str(row.get("createdAt") or "")
            if day not in out or stamp >= stamps.get(day, ""):
                out[day] = payload
                stamps[day] = stamp
    return out


def attach_derived(bundle: DataBundle, store: Any, symbol: str,
                   *, required: list[str] | tuple[str, ...] | None = None,
                   optional: list[str] | tuple[str, ...] | None = None) -> DataBundle:
    """把本地派生结果写进 ``bundle.bars``，返回同一个 bundle。

    ``required`` 里的能力没有任何结果，或最新一根 K 线当天没有结果，会抛
    :class:`DerivedCoverageError`；``optional`` 缺失只留 NaN 和 quality 提示。
    """
    if not bundle.bars:
        return bundle
    required_set = {str(c) for c in (required or [])}
    optional_set = {str(c) for c in (optional or [])}
    wanted = [c for c in DERIVED_CAPABILITIES
              if c in required_set or c in optional_set]
    if not wanted:
        return bundle
    if store is None:
        missing = [c for c in wanted if c in required_set]
        if missing:
            raise DerivedCoverageError(
                missing[0], f"运行时没有接入本地数据仓，无法投递 {missing[0]}")
        for cap in wanted:
            bundle.quality.append({
                "capability": cap, "level": "warn",
                "message": "运行时没有接入本地数据仓，派生数据线按 NaN 投递",
            })
        return bundle

    days = [_bar_day(b) for b in bundle.bars if _bar_day(b)]
    latest = max(days) if days else ""
    values: dict[str, dict[str, float]] = {}
    quality: list[dict[str, Any]] = []

    if "limit.pool" in wanted:
        rows = store.derived_rows(
            "limit.pool", symbol=symbol,
            since=min(days) if days else None,
            limit=max(1, len(days)) * 3)
        by_day = _rows_by_day(rows)
        if not by_day:
            if "limit.pool" in required_set:
                raise DerivedCoverageError(
                    "limit.pool",
                    f"{symbol} 没有本地涨停池派生结果，请先在设置页生成涨停池")
            quality.append({
                "capability": "limit.pool", "level": "warn",
                "message": "没有本地涨停池派生结果，limit_up/limit_down 按 NaN 投递",
            })
        else:
            if latest and latest not in by_day:
                if "limit.pool" in required_set:
                    raise DerivedCoverageError(
                        "limit.pool",
                        f"{symbol} 最新交易日 {latest} 没有涨停池派生结果，"
                        "请重新生成涨停池")
                quality.append({
                    "capability": "limit.pool", "level": "warn",
                    "message": f"最新交易日 {latest} 无涨停池结果，按缺失处理",
                })
            covered = sum(1 for d in days if d in by_day)
            if covered < len(days):
                quality.append({
                    "capability": "limit.pool", "level": "info",
                    "message": f"涨停池覆盖 {covered}/{len(days)} 根 K 线，"
                               "未覆盖日期按 NaN 投递",
                })
            for day in days:
                payload = by_day.get(day)
                if payload is not None:
                    values.setdefault(day, {}).update(_limit_fields(payload))

    if "profile.security" in wanted:
        rows = store.derived_rows("profile.security", symbol=symbol, limit=1)
        payload = rows[0].get("payload") if rows else None
        if not isinstance(payload, dict) or not payload:
            if "profile.security" in required_set:
                raise DerivedCoverageError(
                    "profile.security",
                    f"{symbol} 没有证券画像派生结果，请先生成证券画像")
            quality.append({
                "capability": "profile.security", "level": "warn",
                "message": "没有可用的证券画像，limit_pct/lot_size 按 NaN 投递",
            })
        else:
            profile = _profile_fields(payload)
            if math.isnan(profile["limit_pct"]) or math.isnan(profile["lot_size"]):
                quality.append({
                    "capability": "profile.security", "level": "warn",
                    "message": "证券画像缺少涨跌幅上限或每手股数，对应数据线按 NaN 投递",
                })
            for day in days:
                values.setdefault(day, {}).update(profile)

    enriched: list[dict[str, Any]] = []
    for bar in bundle.bars:
        row = dict(bar)
        day_values = values.get(_bar_day(bar), {})
        for line in DERIVED_LINES:
            row[line] = day_values.get(line, _NAN)
        enriched.append(row)

    bundle.bars = enriched
    bundle.quality.extend(quality)
    bundle.scalars.setdefault("derived", {})["lines"] = list(DERIVED_LINES)
    return bundle
