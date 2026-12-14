"""标量公式：增速、比率、倍数、分位、预期离散度。

纪律：

* 分母 ≤ 0 一律 ``not_meaningful``，不返回 0 或负数冒充；
* 比率一律小数（``0.25`` = 25%），展示层转百分比；传入 25 会被判为百分数误传；
* 金额先按单位归一到「元」再相除，单位未知直接报错。

这些函数都不做 I/O，调用方负责把值取好、把文件身份记进 evidence。
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from .result import CalcError, CalcResult, calc_function, not_meaningful, ok
from .units import EPS_UNITS, as_number, is_money_unit, to_base

__all__ = [
    "growth_rate", "ratio", "pe_ttm_from_parts", "forward_pe", "forward_cagr",
    "percentile_rank", "consensus_dispersion",
]

_MIN_PERCENTILE_SAMPLES = 20
_CAGR_ABS_LIMIT = 5.0       # 500%：CAGR 到这个量级只能是输入错了


@calc_function("growth_rate")
def growth_rate(current: Any, base: Any, *, label: str = "") -> CalcResult:
    """``current / base - 1``。基期 ≤ 0 时增速无意义（扭亏为盈不叫 +300%）。"""
    now = as_number("current", current)
    before = as_number("base", base)
    if before <= 0:
        return not_meaningful("基期 ≤ 0，增速无意义", unit="小数",
                              details={"current": now, "base": before})
    # 增速不设上限：0.01 → 1.0 这种「从极低基数翻百倍」是真实存在的，
    # 卡上限会把真数字判成错。分母 ≤ 0 才是唯一无意义域。
    value = now / before - 1
    return ok(value, "小数", details={"current": now, "base": before,
                                     "label": label or None})


@calc_function("ratio")
def ratio(numerator: Any, denominator: Any, *, label: str = "") -> CalcResult:
    """两个同单位量的比值（毛利率、费用率、占比都用它）。"""
    top = as_number("numerator", numerator)
    bottom = as_number("denominator", denominator)
    if bottom <= 0:
        return not_meaningful("分母 ≤ 0，比率无意义", unit="小数",
                              details={"numerator": top, "denominator": bottom})
    return ok(top / bottom, "小数",
              details={"numerator": top, "denominator": bottom, "label": label or None})


@calc_function("pe_ttm_from_parts")
def pe_ttm_from_parts(total_market_cap: Any, cap_unit: str,
                      ttm_profit: Any, profit_unit: str) -> CalcResult:
    """总市值 ÷ TTM 归母净利。两个金额各自带单位，先归一再到「元」。"""
    cap = to_base("总市值", total_market_cap, cap_unit)
    profit = to_base("TTM 归母净利", ttm_profit, profit_unit)
    details = {"market_cap": cap, "ttm_profit": profit,
               "cap_unit": cap_unit, "profit_unit": profit_unit}
    if cap <= 0:
        return not_meaningful("总市值 ≤ 0，PE 无意义", unit="倍", details=details)
    if profit <= 0:
        return not_meaningful("TTM 净利 ≤ 0（亏损），PE 无意义", unit="倍", details=details)
    return ok(cap / profit, "倍", details=details)


@calc_function("forward_pe")
def forward_pe(price: Any, eps_forecast: Any, *, price_unit: str | None = None,
               eps_unit: str | None = None) -> CalcResult:
    """现价 ÷ 一致预期 EPS。带单位时校验口径，不带则按「元/股」理解。"""
    if (price_unit is None) != (eps_unit is None):
        raise CalcError("price_unit 与 eps_unit 必须同时给或同时不给")
    if price_unit is not None:
        if not is_money_unit(price_unit):
            raise CalcError(f"价格单位未知：{price_unit!r}")
        if eps_unit not in EPS_UNITS:
            raise CalcError(f"EPS 单位未知：{eps_unit!r}")
    px = as_number("现价", price)
    eps = as_number("预期 EPS", eps_forecast)
    details = {"price": px, "eps": eps, "price_unit": price_unit, "eps_unit": eps_unit}
    if px <= 0:
        return not_meaningful("现价 ≤ 0，PE 无意义", unit="倍", details=details)
    if eps <= 0:
        return not_meaningful("预期 EPS ≤ 0，前瞻 PE 无意义", unit="倍", details=details)
    return ok(px / eps, "倍", details=details)


@calc_function("forward_cagr")
def forward_cagr(eps_t: Any, eps_t_plus_n: Any, *, years: int = 2) -> CalcResult:
    """一致预期 EPS 的复合增速：``(EPS_T+n / EPS_T) ** (1/n) - 1``。"""
    if isinstance(years, bool) or not isinstance(years, int):
        raise CalcError("years 必须是整数")
    if not 1 <= years <= 10:
        raise CalcError(f"years 超出范围：{years}")
    start = as_number("EPS_T", eps_t)
    end = as_number("EPS_T+n", eps_t_plus_n)
    details = {"eps_t": start, "eps_t_plus_n": end, "years": years}
    if start <= 0 or end <= 0:
        return not_meaningful("EPS 跨零或为负，CAGR 无意义", unit="小数", details=details)
    value = (end / start) ** (1 / years) - 1
    if abs(value) > _CAGR_ABS_LIMIT:
        raise CalcError(f"CAGR {value:.4f} 超出合理范围，检查 EPS 单位是否一致")
    return ok(value, "小数", details=details)


@calc_function("percentile_rank")
def percentile_rank(history: Iterable[Any], current: Any, *,
                    exclude_nonpositive: bool = True) -> CalcResult:
    """当前值在历史序列中的分位（0–100）。

    跳过非数 / 非有限 / 布尔；``exclude_nonpositive`` 默认剔除 ≤ 0（PE 为负的年份
    不是「低估值」，放进来会把分位压到假低位）。有效样本 < 20 不给结论。
    """
    now = as_number("current", current)
    values: list[float] = []
    skipped = 0
    for raw in history:
        if raw is None or isinstance(raw, (bool, str)):
            skipped += 1
            continue
        try:
            number = float(raw)
        except (TypeError, ValueError):
            skipped += 1
            continue
        if not math.isfinite(number) or (exclude_nonpositive and number <= 0):
            skipped += 1
            continue
        values.append(number)

    details = {"samples": len(values), "skipped": skipped, "current": now}
    if len(values) < _MIN_PERCENTILE_SAMPLES:
        return not_meaningful(f"有效样本 {len(values)} < {_MIN_PERCENTILE_SAMPLES}，不给分位",
                              unit="%", details=details)
    if exclude_nonpositive and now <= 0:
        return not_meaningful("当前值 ≤ 0，分位无意义", unit="%", details=details)
    hit = sum(1 for v in values if v <= now)
    details.update({"min": min(values), "max": max(values)})
    return ok(hit / len(values) * 100, "%", details=details)


@calc_function("consensus_dispersion")
def consensus_dispersion(low: Any, mean: Any, high: Any) -> CalcResult:
    """一致预期离散度：最高 / 最低。必须 low ≤ mean ≤ high 且三者同号为正。"""
    lo = as_number("最低预期", low)
    mid = as_number("一致预期", mean)
    hi = as_number("最高预期", high)
    details = {"low": lo, "mean": mid, "high": hi}
    if lo <= 0 or mid <= 0 or hi <= 0:
        return not_meaningful("预期含非正值，离散度无意义", unit="倍", details=details)
    if not lo <= mid <= hi:
        raise CalcError("预期区间不满足 low ≤ mean ≤ high")
    details.update({"range_over_mean": (hi - lo) / mid, "spread_pct": (hi - lo) / mid})
    return ok(hi / lo, "倍", details=details)
