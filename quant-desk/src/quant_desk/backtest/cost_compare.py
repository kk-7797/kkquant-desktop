"""扣费前后对照：同一套信号把佣金归零再跑一遍，看佣金吃掉多少收益。

⚠️ 这台引擎里**只有佣金是真扣进净值的**（backtrader broker 双边扣）；印花税与滑点
在 ``cost_stats`` 里只是估算，不进净值。所以这个对照的量词必须是「佣金吃掉多少」，
不能叫「成本吃掉多少」——把估算项也当成真扣，会把拖累说大。

不计佣金那次不代表能做到的收益：现实里不可能是零成本，它只是用来量佣金有多重。
整手取整会让两次成交笔数略有不同，也要如实说出来。
"""
from __future__ import annotations

from typing import Any

from .engine import run_backtest

COST_DRAG_NOTE = (
    "不计佣金：同一套信号把佣金设为零再跑一遍，两次的差就是佣金吃掉的部分。"
    "现实里没有零成本，这一跑不代表能做到的收益。"
    "账上真扣的只有佣金；印花税与滑点在成本构成里是估算、没进净值，所以不并入这个差，单独列出。"
)

#: 对照只对得上「佣金」这一项；成本构成里 source=broker 的项才算真扣。
_BROKER_KEYS = ("commission",)


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _trade_count(result: dict[str, Any]) -> int:
    return int((result.get("trades") or {}).get("total") or 0)


def compare_cost_drag(
    klines: list[dict[str, Any]],
    *,
    strategy: str = "sma_cross",
    cash: float = 1_000_000.0,
    commission: float = 0.0003,
    **params: Any,
) -> dict[str, Any]:
    """跑两次同一套信号，给出「佣金吃掉多少」。

    对照不成立时返回 ``{"error": ...}``，主回测的数照常可用。
    """
    actual = run_backtest(klines, strategy=strategy, cash=cash,
                          commission=commission, **params)
    try:
        free = run_backtest(klines, strategy=strategy, cash=cash,
                            commission=0.0, **params)
    except Exception as exc:  # noqa: BLE001 —— 对照跑不出来不影响主结果
        return {"error": f"不计佣金那次没有跑出来（{type(exc).__name__}），只看实际扣费后的结果"}

    free_stats = free.get("cost_stats") or {}
    leftover = _num(free_stats.get("fee")) or 0.0
    if leftover:
        # 去成本那次仍扣了费，说明还有 broker 侧的费用没归零：宁可不给对照，也不给偏小的数
        return {"error": f"不计佣金那次仍扣了 {leftover:.2f} 的佣金，对照不成立，没有给出"}

    actual_stats = actual.get("cost_stats") or {}
    actual_return = _num(actual.get("return_pct"))
    free_return = _num(free.get("return_pct"))
    if actual_return is None or free_return is None:
        return {"error": "两次回测有一次没算出收益率，对照不成立，没有给出"}

    initial = _num(actual_stats.get("initial_cash")) or float(cash)
    stamp = _num(actual_stats.get("stamp_tax")) or 0.0
    slippage = _num(actual_stats.get("slippage")) or 0.0
    estimated_total = stamp + slippage

    return {
        "strategy": strategy,
        "commission": commission,
        "actual": {
            "return_pct": round(actual_return, 4),
            "final_value": _num(actual.get("final_value")),
            "fee": _num(actual_stats.get("fee")),
            "trades": _trade_count(actual),
        },
        "cost_free": {
            "return_pct": round(free_return, 4),
            "final_value": _num(free.get("final_value")),
            "fee": 0.0,
            "trades": _trade_count(free),
        },
        "commission_drag": {
            "return_pct": round(free_return - actual_return, 4),
            "amount": round((_num(free.get("final_value")) or 0.0)
                            - (_num(actual.get("final_value")) or 0.0), 2),
        },
        "estimated_only": {
            "stamp_tax": stamp,
            "slippage": slippage,
            "total": round(estimated_total, 2),
            "pct_of_cash": round(estimated_total / initial * 100, 4) if initial else None,
        },
        "trades_differ": _trade_count(actual) != _trade_count(free),
        "note": COST_DRAG_NOTE,
    }
