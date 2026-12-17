"""因子检验三件套：IC/IR、分层回测、滚动样本外（P2 研究工具链）。

三件事都是**纯计算**：输入 K 线 + 因子规格，输出结构化 dict。无 I/O、无网络、不落库，
与 ``calc`` 一样可以被回测页和 agent 共同调用。

三条纪律（对齐项目「失败必须显性」）：

1. **样本不足返回 ``error`` 字段**，不返回 0 或空数组冒充结论——裸 0 会被读成「因子无效」，
   而真实情况是「算不出来」，二者必须分开；
2. **不能前视**：因子值在 bar[i] 只用 close[:i+1]；future return 是 bar[i] → bar[i+h] 的收益，
   这是「用 t 的因子预测 t+h 的收益」，不是前视；
3. **不排序、不标最优**：分层结果按分位顺序原样返回；IC 逐期序列全量保留，
   调用方想怎么解读是调用方的事，引擎不给「最佳因子」这种口径。

Spearman 秩相关用纯 Python 实现，不引入 scipy/numpy 依赖——内核发布物能少一个是一个。
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

from .definitions import FACTORS, FactorSpec, get_factor

__all__ = [
    "future_returns", "spearman", "ic_analysis", "layered_backtest",
    "rolling_oos", "factor_report",
]

_MIN_IC_PAIRS = 8           # IC 至少 8 对有效样本，否则相关系数无统计意义
_MIN_LAYER_SAMPLES = 3      # 每层至少 3 个样本，否则分层收益不可信
_MIN_REL_SPREAD = 1e-6      # 相对极差低于此值判「近乎常数」：秩全由浮点噪声排定，IC 无意义


def _closes(bars: Sequence[dict[str, Any]]) -> list[float | None]:
    out: list[float | None] = []
    for bar in bars:
        value = bar.get("close")
        if value is None:
            out.append(None)
            continue
        try:
            out.append(float(value))
        except (TypeError, ValueError):
            out.append(None)
    return out


def future_returns(bars: Sequence[dict[str, Any]], horizon: int) -> list[float | None]:
    """bar[i] → bar[i+h] 的收益；尾部不足 h 根为 ``None``。

    ``h`` 必须是正整数。价格缺失或 ≤ 0 的那一格也是 ``None``（分母无意义）。
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon <= 0:
        raise ValueError(f"horizon 必须是正整数，收到 {horizon!r}")
    closes = _closes(bars)
    out: list[float | None] = [None] * len(bars)
    for i in range(len(bars) - horizon):
        start, end = closes[i], closes[i + horizon]
        if start is None or end is None or start <= 0:
            continue
        out[i] = end / start - 1.0
    return out


def _rank(values: list[float]) -> list[float]:
    """平均秩（ties 取秩均值），1-based。"""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i + 1
        while j < len(order) and values[order[j]] == values[order[i]]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0  # 秩从 1 到 n
        for k in range(i, j):
            ranks[order[k]] = avg_rank
        i = j
    return ranks


def spearman(x: list[float], y: list[float]) -> float | None:
    """Spearman 秩相关；样本不足或退化（某一列常数）返回 ``None``。

    纯 Python 实现：先算平均秩，再对秩做 Pearson。相关系数不会是 NaN——
    分母为非有限数或 0 时一律返回 ``None``，避免污染下游 IC 序列。
    """
    if len(x) != len(y) or len(x) < 3:
        return None
    # 近乎常数：等比数列的 momentum/收益真值恒定，浮点残差排名是噪声，
    # 出的「相关系数」不可复现也无意义。宁可判不了，不拿噪声冒充结论。
    for col in (x, y):
        lo, hi = min(col), max(col)
        scale = max(abs(lo), abs(hi), 1e-12)
        if (hi - lo) / scale < _MIN_REL_SPREAD:
            return None
    rx, ry = _rank(x), _rank(y)
    n = len(rx)
    mx = sum(rx) / n
    my = sum(ry) / n
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    dx = sum((a - mx) ** 2 for a in rx)
    dy = sum((b - my) ** 2 for b in ry)
    denom = math.sqrt(dx * dy)
    if not math.isfinite(denom) or denom == 0:
        return None
    value = cov / denom
    return value if math.isfinite(value) else None


def _factor_values(bars: Sequence[dict[str, Any]], factor: str | FactorSpec,
                   params: dict[str, Any] | None) -> tuple[list[float | None] | None, str | None]:
    spec = get_factor(factor) if isinstance(factor, str) else factor
    if spec is None:
        return None, f"未知因子：{factor!r}，可选：{list(FACTORS)}"
    reason = spec.validate(bars, params or {})
    if reason:
        return None, reason
    return spec.compute(bars, params), None


def _pairs(values: list[float | None], fwd: list[float | None]
           ) -> list[tuple[float, float]]:
    """把因子值与未来收益对齐成有效对，跳过任意一侧的 None。"""
    out: list[tuple[float, float]] = []
    for f, r in zip(values, fwd, strict=True):
        if f is None or r is None:
            continue
        if not math.isfinite(f) or not math.isfinite(r):
            continue
        out.append((f, r))
    return out


def ic_analysis(bars: Sequence[dict[str, Any]], factor: str | FactorSpec = "momentum",
                *, horizon: int = 5, params: dict[str, Any] | None = None,
                sample: int | None = None) -> dict[str, Any]:
    """信息系数：因子值(t) 与未来收益(t+h) 的秩相关。

    返回 ``ic_mean`` / ``ic_std`` / ``ir``（IC 均值÷标准差）/ 逐期 ``series``。
    ``sample`` 给定时只取尾部 ``sample`` 根做检验（滚动样本外的单窗口用）。
    样本不足返回 ``error`` 字段，``ir`` 为 ``None``。
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon <= 0:
        return {"error": f"horizon 必须是正整数，收到 {horizon!r}"}
    if sample is not None and (isinstance(sample, bool) or not isinstance(sample, int) or sample <= 0):
        return {"error": f"sample 必须是正整数，收到 {sample!r}"}
    values, err = _factor_values(bars, factor, params)
    if err:
        return {"error": err}
    if sample is not None and sample < len(bars):
        values = values[-sample:]
        window_bars = bars[-sample:]
    else:
        window_bars = bars
    fwd = future_returns(window_bars, horizon)
    pairs = _pairs(values, fwd)
    if len(pairs) < _MIN_IC_PAIRS:
        return {"error": f"有效样本不足：需要至少 {_MIN_IC_PAIRS} 对（因子值+未来收益），当前 {len(pairs)} 对"}
    ic = spearman([p[0] for p in pairs], [p[1] for p in pairs])
    if ic is None:
        return {"error": "IC 无法计算：因子值或未来收益在样本内为常数或近乎常数，秩相关退化（不拿浮点噪声冒充结论）"}
    return {
        "factor": factor.name if isinstance(factor, FactorSpec) else factor,
        "horizon": horizon,
        "bars": len(window_bars),
        "samples": len(pairs),
        "ic": round(ic, 6),
        "ic_abs": round(abs(ic), 6),
        "note": "IC 是单段秩相关；ir 需多段 IC 序列，见 rolling_oos",
    }


def layered_backtest(bars: Sequence[dict[str, Any]], factor: str | FactorSpec = "momentum",
                     *, horizon: int = 5, layers: int = 5,
                     params: dict[str, Any] | None = None) -> dict[str, Any]:
    """分层回测：按因子值分 ``layers`` 层，看各层未来收益是否单调。

    只做「分组 → 各组未来收益统计」，**不撮合、不算净值**——这是因子有效性检验，
    不是策略回测；想要真实成交走 ``run_backtest``。每层样本 < ``_MIN_LAYER_SAMPLES``
    时该层标 ``error``，整段样本不足直接返回 ``error``。
    """
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon <= 0:
        return {"error": f"horizon 必须是正整数，收到 {horizon!r}"}
    if isinstance(layers, bool) or not isinstance(layers, int) or layers < 2 or layers > 20:
        return {"error": f"layers 必须是 2~20 的整数，收到 {layers!r}"}
    values, err = _factor_values(bars, factor, params)
    if err:
        return {"error": err}
    fwd = future_returns(bars, horizon)
    pairs = _pairs(values, fwd)
    if len(pairs) < layers * _MIN_LAYER_SAMPLES:
        return {"error": f"样本不足：{layers} 层每层至少 {_MIN_LAYER_SAMPLES} 个，当前有效样本 {len(pairs)} 个"}

    ordered = sorted(pairs, key=lambda p: p[0])
    size = len(ordered) / layers
    rows: list[dict[str, Any]] = []
    for k in range(layers):
        chunk = ordered[int(k * size): int((k + 1) * size)]
        if len(chunk) < _MIN_LAYER_SAMPLES:
            rows.append({"layer": k + 1, "error": f"该层仅 {len(chunk)} 个样本，不足 {_MIN_LAYER_SAMPLES} 个"})
            continue
        rets = [p[1] for p in chunk]
        mean = sum(rets) / len(rets)
        var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1) if len(rets) > 1 else 0.0
        rows.append({
            "layer": k + 1,
            "samples": len(chunk),
            "factor_range": [round(chunk[0][0], 6), round(chunk[-1][0], 6)],
            "mean_return": round(mean, 6),
            "std_return": round(var ** 0.5, 6),
            "win_rate": round(sum(1 for r in rets if r > 0) / len(rets), 6),
        })

    means = [r["mean_return"] for r in rows if "mean_return" in r]
    monotone = all(a <= b for a, b in zip(means, means[1:])) if len(means) == layers else None
    return {
        "factor": factor.name if isinstance(factor, FactorSpec) else factor,
        "horizon": horizon,
        "layers": layers,
        "samples": len(pairs),
        "rows": rows,
        "monotone_increasing": monotone,
        "spread": round(means[-1] - means[0], 6) if len(means) == layers else None,
        "note": "分层收益是未来区间的统计，未扣手续费/滑点，不等于可实现收益",
    }


def rolling_oos(bars: Sequence[dict[str, Any]], factor: str | FactorSpec = "momentum",
                *, horizon: int = 5, window: int = 60, step: int = 20,
                params: dict[str, Any] | None = None) -> dict[str, Any]:
    """滚动样本外：每个窗口用历史一段算 IC，逐段看 IC 稳不稳。

    ``window`` 是每段样本长度，``step`` 是滑动步长。这不是训练/测试分割——
    因子检验没有「训练」，滚动是为了回答「IC 是不是只在某一段成立」。
    返回逐段 ``windows``（含每段 ic 或 error）+ ``ic_series`` + ``ir``。
    """
    if any(isinstance(v, bool) or not isinstance(v, int) or v <= 0 for v in (horizon, window, step)):
        return {"error": f"horizon/window/step 都必须是正整数，收到 {horizon}/{window}/{step}"}
    if window < _MIN_IC_PAIRS:
        return {"error": f"window 至少 {_MIN_IC_PAIRS}，收到 {window}"}
    values, err = _factor_values(bars, factor, params)
    if err:
        return {"error": err}

    windows: list[dict[str, Any]] = []
    for end in range(window, len(bars) + 1, step):
        lo = end - window
        sub = ic_analysis(bars[lo:end], factor, horizon=horizon, params=params)
        if "error" in sub:
            windows.append({"start": lo, "end": end, "error": sub["error"]})
        else:
            windows.append({"start": lo, "end": end, "ic": sub["ic"], "samples": sub["samples"]})

    series = [w["ic"] for w in windows if "ic" in w]
    if len(series) < 2:
        return {
            "factor": factor.name if isinstance(factor, FactorSpec) else factor,
            "windows": windows,
            "error": f"有效 IC 窗口不足 2 个（当前 {len(series)}），无法计算 IR",
        }
    mean = sum(series) / len(series)
    var = sum((v - mean) ** 2 for v in series) / (len(series) - 1)
    std = var ** 0.5
    return {
        "factor": factor.name if isinstance(factor, FactorSpec) else factor,
        "horizon": horizon,
        "window": window,
        "step": step,
        "windows": windows,
        "ic_series": series,
        "ic_mean": round(mean, 6),
        "ic_std": round(std, 6),
        "ir": round(mean / std, 6) if std > 0 else None,
        "positive_ratio": round(sum(1 for v in series if v > 0) / len(series), 6),
        "note": "IR = IC 均值 ÷ IC 标准差；std 为 0 判不了（返回 null），不拿除零冒充",
    }


def factor_report(bars: Sequence[dict[str, Any]], factor: str | FactorSpec = "momentum",
                  *, horizon: int = 5, layers: int = 5, oos_window: int = 60,
                  oos_step: int = 20, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """一页式因子报告：IC + 分层 + 滚动 OOS 合并，供回测页直接展示。

    任一项算不出来就带自己的 ``error``，其余项照常返回——不因为一处失败把整份报告
    变成空白（「失败显性」是逐项的，不是一刀切）。
    """
    return {
        "factor": factor.name if isinstance(factor, FactorSpec) else factor,
        "ic": ic_analysis(bars, factor, horizon=horizon, params=params),
        "layered": layered_backtest(bars, factor, horizon=horizon, layers=layers, params=params),
        "oos": rolling_oos(bars, factor, horizon=horizon, window=oos_window,
                           step=oos_step, params=params),
    }
