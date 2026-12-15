"""前复权价与复权因子的一致性校验。

引擎里有两份关于「除权」的事实：``adj_factor`` 表（按除权除息事件推的累计因子）
和来源直接给的前复权价（``bar_daily.adjust='forward'``）。两份都可能出问题——
因子表漏记一次除权，或来源前复权价没跟着更新（分红之后没重算）——而它们各自
看起来都「有数」。这里只用一条与基准无关的恒等式来对账：

    相邻两日的比值应满足   P_fwd(t)/P_fwd(t-1) = [P_raw(t)/P_raw(t-1)] × [F(t-1)/F(t)]

（``F`` 为累计因子，除权后 F 变小，所以过去的价格要乘上 F(t-1)/F(t) 才与今天同口径）。
于是「价格跳变 ÷ 原始涨跌」得到的隐含换算系数，应当等于因子表给的 F(t-1)/F(t)——
前复权的基准（以哪天为 1.0）在两边相除时消掉了，不需要假设来源用哪种锚点。

三种不一致分开报，因为处理方式不同：
- ``price_only``：来源价里有除权，因子表没记 → 补事件或补因子；
- ``factor_only``：因子表记了除权，前复权价没体现 → 来源的前复权序列没更新；
- ``mismatch``：两边都有除权但幅度不同 → 事件口径（含税/不含税、送转比例）不一致。

不一致不等于算错：这只是「两份事实打架」，具体以哪个为准要人看日期判断。
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

__all__ = ["ADJUST_CHECK_NOTE", "DEFAULT_TOLERANCE", "check_forward_consistency"]

#: 相对容差。0.5% 以内当噪声：四舍五入到分、来源保留位数不同都会带来千分之几。
DEFAULT_TOLERANCE = 0.005

ADJUST_CHECK_NOTE = (
    "用「相邻两日隐含除权系数」对账，与复权基准无关。不一致只说明来源前复权价与"
    "因子表对同一次除权看法不同，不代表哪边一定错；按日期逐条看再决定以谁为准。"
)


def _closes(rows: Iterable[Mapping[str, Any]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        day = str(row.get("date") or "")[:10]
        try:
            close = float(row.get("close"))
        except (TypeError, ValueError):
            continue
        if day and close > 0:
            out[day] = close
    return out


def _factor_lookup(factors: Iterable[Mapping[str, Any]]) -> list[tuple[str, float]]:
    pairs: list[tuple[str, float]] = []
    for row in factors:
        if not isinstance(row, Mapping):
            continue
        day = str(row.get("date") or "")[:10]
        value = row.get("cumulative") if row.get("cumulative") is not None \
            else row.get("factor")
        try:
            factor = float(value)
        except (TypeError, ValueError):
            continue
        if day and factor > 0:
            pairs.append((day, factor))
    pairs.sort()
    return pairs


def _factor_as_of(pairs: list[tuple[str, float]], day: str) -> float:
    """最近一次除权日（含当天）的累计因子；在首个事件之前视为 1.0。"""
    factor = 1.0
    for event_day, value in pairs:
        if event_day > day:
            break
        factor = value
    return factor


def check_forward_consistency(raw_bars: Iterable[Mapping[str, Any]],
                              forward_bars: Iterable[Mapping[str, Any]],
                              factors: Iterable[Mapping[str, Any]] = (),
                              *, tolerance: float = DEFAULT_TOLERANCE,
                              max_items: int = 20) -> dict[str, Any]:
    """对账原始价、前复权价与因子表。只读输入，不写任何东西。

    返回 ``status``（``consistent``/``differs``/``insufficient``）与 ``jumps``
    明细；两种价格没有同日交集时给 ``insufficient``，不拿「都没数据」当一致。
    """
    tol = abs(float(tolerance)) or DEFAULT_TOLERANCE
    raw = _closes(raw_bars)
    fwd = _closes(forward_bars)
    days = sorted(set(raw) & set(fwd))
    pairs = _factor_lookup(factors)
    base: dict[str, Any] = {
        "days": len(days),
        "checked": 0,
        "jumps": [],
        "maxDeviationPct": None,
        "tolerancePct": round(tol * 100, 3),
        "note": ADJUST_CHECK_NOTE,
    }
    if len(days) < 2:
        return {**base, "status": "insufficient",
                "reason": "原始价与前复权价没有足够的同日交集，先同步日线再来校验"}

    jumps: list[dict[str, Any]] = []
    checked = 0
    max_dev = 0.0
    for prev, cur in zip(days, days[1:], strict=False):
        raw_prev, raw_cur = raw[prev], raw[cur]
        fwd_prev, fwd_cur = fwd[prev], fwd[cur]
        raw_ret = raw_cur / raw_prev
        fwd_ret = fwd_cur / fwd_prev
        if raw_ret <= 0 or fwd_ret <= 0:
            continue
        price_ratio = fwd_ret / raw_ret
        # 因子表给的换算系数：昨天价格 × factor_ratio = 今天同口径
        factor_ratio = _factor_as_of(pairs, prev) / _factor_as_of(pairs, cur)
        if factor_ratio <= 0:
            continue
        checked += 1
        deviation = price_ratio / factor_ratio - 1.0
        max_dev = max(max_dev, abs(deviation))
        if abs(deviation) <= tol:
            continue
        price_moved = abs(price_ratio - 1.0) > tol
        factor_moved = abs(factor_ratio - 1.0) > tol
        if price_moved and not factor_moved:
            kind = "price_only"
        elif factor_moved and not price_moved:
            kind = "factor_only"
        else:
            kind = "mismatch"
        jumps.append({
            "date": cur,
            "prevDate": prev,
            "kind": kind,
            "priceRatio": round(price_ratio, 6),
            "factorRatio": round(factor_ratio, 6),
            "deviationPct": round(deviation * 100, 3),
        })

    status = "differs" if jumps else "consistent"
    return {
        **base,
        "checked": checked,
        "jumps": jumps[:max(1, int(max_items))],
        "jumpCount": len(jumps),
        "maxDeviationPct": round(max_dev * 100, 3) if checked else None,
        "status": status,
    }
