"""多标的横截面因子检验（P3 深化）：同一时刻跨标的排序，不混时间维度。

与 :mod:`analysis`（单标的时序 IC）的区别：

* **时序 IC**：一只股票，bar[i] 的因子 vs bar[i+h] 的收益，沿时间积累样本；
* **横截面 IC**：一个交易日，所有标的的因子排名 vs 这些标的未来 h 根的收益排名，
  逐日积累 IC 序列。它回答的是"因子在截面上能否区分强弱"，而非"择时是否有效"。

纪律（与 analysis 一致）：

1. **无前视**：t 日因子只用 t 日及之前的 bar；未来收益取 t → t+h，两者在时间上不交叠；
2. **日期对齐**：按标的的 ``date`` 字段对齐，缺失该日或该日未来收益算不出的标的当日跳过；
3. **失败显性**：标的数不足 / 常数退化 / 日期无法对齐返回 ``error``，不返回 0 冒充结论；
4. **纯计算**：无 I/O、不撮合、不算净值——是因子有效性检验，不是策略回测。

不排序、不给"最优标的"：逐日 IC 序列与分层结果原样返回，解读交给调用方。
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

from .analysis import future_returns, spearman
from .definitions import FACTORS, FactorSpec, get_factor

__all__ = ["cross_sectional_ic", "cross_sectional_layered", "cross_section_report"]

_MIN_CODES = 5          # 横截面至少 5 只标的，否则排名无统计意义
_MIN_DAYS = 3           # 至少 3 个有效截面日才有 IC 序列
_MIN_LAYER_SAMPLES = 3  # 每层至少 3 个标的


def _date_key(bar: dict[str, Any]) -> str | None:
    """取 bar 的日期键；无日期返回 None。"""
    value = bar.get("date") or bar.get("datetime")
    if value is None:
        return None
    stamp = str(value)
    return stamp[:10] if " " in stamp else stamp


def _index_bars(bars: Sequence[dict[str, Any]]) -> dict[str, int]:
    """标的 K 线按日期建索引；重复日期后者覆盖（数据清洗契约由上游负责）。"""
    out: dict[str, int] = {}
    for i, bar in enumerate(bars):
        key = _date_key(bar)
        if key is not None:
            out[key] = i
    return out


def _aligned_values(bars_by_code: Mapping[str, Sequence[dict[str, Any]]],
                    spec: FactorSpec, params: dict[str, Any] | None,
                    horizon: int) -> tuple[dict[str, dict[str, tuple[float, float]]], str | None]:
    """按日期对齐，产出 ``{date: {code: (factor_value, future_return)}}``。

    对每只标的独立算因子序列与未来收益（都用各自完整历史，避免边界处因子退化），
    再按日期取交集。因子值 / 未来收益任一为 None 的标的当日跳过——不补 0。
    """
    # {code: {date: (factor_value, future_return)}}：日期来自 bar 本身，逐位置对齐
    per_code: dict[str, dict[str, tuple[float, float]]] = {}
    for code, bars in bars_by_code.items():
        reason = spec.validate(bars, params or {})
        if reason:
            continue  # 该标的样本不足，不贡献任何截面日；失败在结果里以有效标的数体现
        values = spec.compute(bars, params)
        n = min(len(values), len(bars))
        fwd = future_returns(list(bars[:n]), horizon)
        by_date: dict[str, tuple[float, float]] = {}
        for i in range(n):
            date = _date_key(bars[i])
            f, r = values[i], fwd[i]
            if (date is None or f is None or r is None
                    or not math.isfinite(f) or not math.isfinite(r)):
                continue
            by_date[date] = (f, r)
        per_code[code] = by_date

    aligned: dict[str, dict[str, tuple[float, float]]] = {}
    # 用所有标的日期的交集，确保同一截面日大家都有值（严格对齐，不跨日拼接）
    if not bars_by_code:
        return aligned, None
    valid_codes = [c for c in bars_by_code if per_code.get(c)]
    if not valid_codes:
        return aligned, None
    dates = set(per_code[valid_codes[0]])
    for code in valid_codes[1:]:
        dates &= set(per_code[code])
    for date in dates:
        row = {code: per_code[code][date] for code in valid_codes}
        aligned[date] = row
    return aligned, None


def _resolve(factor: str | FactorSpec, bars_by_code: Mapping[str, Sequence[dict[str, Any]]]
             ) -> tuple[FactorSpec | None, str | None]:
    spec = get_factor(factor) if isinstance(factor, str) else factor
    if spec is None:
        return None, f"未知因子：{factor!r}，可选：{list(FACTORS)}"
    if not bars_by_code:
        return None, "标的集合为空，无法做横截面"
    over = {code: reason for code, bars in bars_by_code.items()
            if (reason := spec.validate(bars, {}))}
    if len(over) == len(bars_by_code):
        return None, f"所有标的样本都不足：{over}"
    return spec, None


def cross_sectional_ic(bars_by_code: Mapping[str, Sequence[dict[str, Any]]],
                       factor: str | FactorSpec = "momentum", *, horizon: int = 5,
                       params: dict[str, Any] | None = None) -> dict[str, Any]:
    """横截面 IC：逐日算"因子截面排名 vs 未来 h 根收益排名"的秩相关。

    返回 ``ic_mean`` / ``ic_std`` / ``ir`` / 逐日 ``series``；有效截面日不足或秩相关退化
    返回 ``error``。不标"最优"，不替调用方解读。
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon <= 0:
        return {"error": f"horizon 必须是正整数，收到 {horizon!r}"}
    spec, err = _resolve(factor, bars_by_code)
    if err:
        return {"error": err}
    aligned, err = _aligned_values(bars_by_code, spec, params, horizon)
    if err:
        return {"error": err}

    series: list[dict[str, Any]] = []
    for date in sorted(aligned):
        row = aligned[date]
        if len(row) < _MIN_CODES:
            continue
        codes = sorted(row)
        fvals = [row[c][0] for c in codes]
        rvals = [row[c][1] for c in codes]
        ic = spearman(fvals, rvals)
        series.append({"date": date, "ic": round(ic, 6), "samples": len(codes)}
                      if ic is not None else
                      {"date": date, "error": "截面秩相关退化（因子或收益近乎常数）", "samples": len(codes)})

    valid = [p["ic"] for p in series if "ic" in p]
    if len(valid) < _MIN_DAYS:
        return {
            "factor": spec.name,
            "horizon": horizon,
            "series": series,
            "error": f"有效截面日不足 {_MIN_DAYS}（当前 {len(valid)}），无法出 IC 结论",
        }
    mean = sum(valid) / len(valid)
    var = sum((v - mean) ** 2 for v in valid) / (len(valid) - 1) if len(valid) > 1 else 0.0
    std = var ** 0.5
    return {
        "factor": spec.name,
        "horizon": horizon,
        "days": len(valid),
        "ic_mean": round(mean, 6),
        "ic_std": round(std, 6),
        "ir": round(mean / std, 6) if std > 0 else None,
        "positive_ratio": round(sum(1 for v in valid if v > 0) / len(valid), 6),
        "series": series,
        "note": "横截面 IC 回答'因子能否区分标的强弱'；不含择时信息，未扣成本",
    }


def cross_sectional_layered(bars_by_code: Mapping[str, Sequence[dict[str, Any]]],
                            factor: str | FactorSpec = "momentum", *, horizon: int = 5,
                            layers: int = 5, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """横截面分层：每个交易日按因子排名分 ``layers`` 层，统计各层未来收益。

    与时序分层不同，这里的"层"是**当天全标的的分位组**，收益是这些标的未来 h 根的平均。
    每层样本 < ``_MIN_LAYER_SAMPLES`` 的截面日跳过；有效日不足返回 ``error``。
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon <= 0:
        return {"error": f"horizon 必须是正整数，收到 {horizon!r}"}
    if isinstance(layers, bool) or not isinstance(layers, int) or layers < 2 or layers > 20:
        return {"error": f"layers 必须是 2~20 的整数，收到 {layers!r}"}
    spec, err = _resolve(factor, bars_by_code)
    if err:
        return {"error": err}
    aligned, err = _aligned_values(bars_by_code, spec, params, horizon)
    if err:
        return {"error": err}

    per_day: dict[str, dict[int, float]] = {}
    for date in sorted(aligned):
        row = aligned[date]
        if len(row) < layers * _MIN_LAYER_SAMPLES:
            continue
        codes = sorted(row, key=lambda c: row[c][0])
        size = len(codes) / layers
        per_day[date] = {}
        for k in range(layers):
            chunk = [row[c][1] for c in codes[int(k * size): int((k + 1) * size)]]
            per_day[date][k + 1] = sum(chunk) / len(chunk)

    if len(per_day) < _MIN_DAYS:
        return {"error": f"有效分层截面日不足 {_MIN_DAYS}（当前 {len(per_day)}），无法出分层结论"}

    rows: list[dict[str, Any]] = []
    for k in range(1, layers + 1):
        rets = [per_day[d][k] for d in sorted(per_day)]
        mean = sum(rets) / len(rets)
        rows.append({
            "layer": k,
            "days": len(rets),
            "mean_return": round(mean, 6),
            "win_rate": round(sum(1 for r in rets if r > 0) / len(rets), 6),
        })
    means = [r["mean_return"] for r in rows]
    return {
        "factor": spec.name,
        "horizon": horizon,
        "layers": layers,
        "days": len(per_day),
        "rows": rows,
        "monotone_increasing": all(a <= b for a, b in zip(means, means[1:])),
        "spread": round(means[-1] - means[0], 6),
        "note": "层内收益是未来区间统计、未扣成本；横截面分层不含择时信息",
    }


def cross_section_report(bars_by_code: Mapping[str, Sequence[dict[str, Any]]],
                         factor: str | FactorSpec = "momentum", *, horizon: int = 5,
                         layers: int = 5, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """一页式横截面报告：IC + 分层合并；各自带 error，不因一处失败清空整份。"""
    return {
        "factor": factor.name if isinstance(factor, FactorSpec) else factor,
        "codes": len(bars_by_code),
        "ic": cross_sectional_ic(bars_by_code, factor, horizon=horizon, params=params),
        "layered": cross_sectional_layered(bars_by_code, factor, horizon=horizon,
                                           layers=layers, params=params),
    }
