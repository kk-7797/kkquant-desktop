"""多因子横向对比（P3 深化）：同一标的、同一区间横评内置因子。

回答的问题：同一个标的、同一段行情里，哪个内置因子的 IC / 滚动 IR / 分层单调性
更站得住。与单因子报告同一纪律：

1. **纯计算、无 I/O、不落库**：输入 K 线 + 因子名列表，输出结构化 dict；
2. **不排序、不标「最优因子」**：按请求顺序原样返回，结论交给调用方——
   引擎只给统计量，不给「推荐因子」这种口径；
3. **失败显性**：某个因子算不出来只在自己那一行带 ``errors`` 与 ``status="error"``，
   不影响其他因子；样本不足/参数非法时指标为 ``None``，绝不拿 0 顶替。
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from .analysis import ic_analysis, layered_backtest, rolling_oos
from .definitions import FACTORS, get_factor

__all__ = ["factor_compare"]

_NOTE = ("同一标的同一区间的因子横评：按输入顺序返回，不排序、不标最优；"
         "未扣手续费/滑点，不等于可实现收益")


def _empty_row(name: Any, error_key: str, reason: str) -> dict[str, Any]:
    """算不出来的一行：指标全部 None + 显式原因，绝不拿 0 冒充。"""
    return {
        "factor": name if isinstance(name, str) else str(name),
        "status": "error",
        "ic": None,
        "ic_samples": None,
        "layered_monotone": None,
        "layer_spread": None,
        "oos_ic_mean": None,
        "oos_ir": None,
        "oos_positive_ratio": None,
        "errors": {error_key: reason},
    }


def _compare_row(bars: Sequence[dict[str, Any]], name: str, *,
                 horizon: int, layers: int, oos_window: int, oos_step: int,
                 params: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(name, str) or not name.strip():
        return _empty_row(name, "factor", "因子名必须是非空字符串")
    spec = get_factor(name)
    if spec is None:
        return _empty_row(
            name, "factor", f"未知因子：{name!r}，可选：{list(FACTORS)}")

    ic = ic_analysis(bars, spec, horizon=horizon, params=params)
    layered = layered_backtest(bars, spec, horizon=horizon, layers=layers,
                               params=params)
    oos = rolling_oos(bars, spec, horizon=horizon, window=oos_window,
                      step=oos_step, params=params)

    errors: dict[str, str] = {}
    if "error" in ic:
        errors["ic"] = str(ic["error"])
    if "error" in layered:
        errors["layered"] = str(layered["error"])
    if "error" in oos:
        errors["oos"] = str(oos["error"])

    if len(errors) == 3:
        status = "error"
    elif errors:
        status = "partial"
    else:
        status = "ok"

    ic_ok = "error" not in ic
    layered_ok = "error" not in layered
    oos_ok = "error" not in oos
    return {
        "factor": name,
        "status": status,
        "ic": ic.get("ic") if ic_ok else None,
        "ic_samples": ic.get("samples") if ic_ok else None,
        "layered_monotone": layered.get("monotone_increasing") if layered_ok else None,
        "layer_spread": layered.get("spread") if layered_ok else None,
        "oos_ic_mean": oos.get("ic_mean") if oos_ok else None,
        "oos_ir": oos.get("ir") if oos_ok else None,
        "oos_positive_ratio": oos.get("positive_ratio") if oos_ok else None,
        "errors": errors,
    }


def factor_compare(bars: Sequence[dict[str, Any]],
                   factors: Sequence[str] | str | None = None,
                   *, horizon: int = 5, layers: int = 5,
                   oos_window: int = 60, oos_step: int = 20,
                   params: dict[str, Any] | None = None) -> dict[str, Any]:
    """同一标的横评多个因子：IC、分层单调/价差、滚动 OOS 的 IC 均值与 IR。

    ``factors`` 为空（``None`` / 空列表）时对比全部内置因子；字符串按单个因子处理；
    列表内重复因子去重并保持输入顺序。每个因子独立计算——某个因子未知或
    样本不足只在它那一行报错，不影响其他因子。
    """
    if factors is None:
        names: list[Any] = list(FACTORS)
    elif isinstance(factors, str):
        names = [factors]
    else:
        names = list(factors)
    if not names:
        names = list(FACTORS)

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for name in names:
        if isinstance(name, str):
            key = name.strip()
            if key in seen:
                continue
            seen.add(key)
            rows.append(_compare_row(
                bars, key, horizon=horizon, layers=layers,
                oos_window=oos_window, oos_step=oos_step, params=params))
        else:
            rows.append(_empty_row(name, "factor", "因子名必须是非空字符串"))

    return {
        "horizon": horizon,
        "layers": layers,
        "bars": len(bars),
        "factors": rows,
        "note": _NOTE,
    }
