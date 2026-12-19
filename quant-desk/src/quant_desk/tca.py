"""本机 TCA（交易成本分析）：从已成交信号记录拆出可计算的佣金与滑点。

边界（fail-closed，不补 0）：
- 佣金 / 印花税 / 过户费：取信号落库时的真实费用字段；历史行只有 ``total_fee``
  无分项时，佣金列保持 None，但总成本仍计入 ``total_fee``。
- 滑点：按成交价相对 ``price_ref`` 的方向化差额 × 数量计算；缺参考价保持 None。
- 市场冲击、未成交委托机会成本、延迟时间：本机未记录可拆分的数据，统一返回 None，
  不用滑点冒充冲击，也不拿收盘价臆测机会成本。
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out and abs(out) != float("inf") else None


def _round(value: float | None) -> float | None:
    return round(value, 4) if value is not None else None


NOTE = (
    "本机 TCA 基于已成交信号记录：滑点 = 成交价相对参考价的方向化差额 × 数量；"
    "市场冲击、未成交委托机会成本与延迟时间本机未记录，相关字段返回 null，不补 0。"
)


def signal_to_tca_row(signal: Mapping[str, Any]) -> dict[str, Any] | None:
    """单条已成交信号 → TCA 明细行；非已成交或价格/数量不可用返回 None。"""
    if str(signal.get("conflict_status") or "") != "executed":
        return None
    qty = _num(signal.get("qty"))
    if qty is None or qty <= 0:
        return None
    recorded_fill = _num(signal.get("fill_price"))
    price_ref = _num(signal.get("price_ref"))
    # 历史已成交信号可能只有 price_ref：可作成交价参考展示，但没有真实成交价时不臆测滑点
    fill_price = recorded_fill if recorded_fill is not None else price_ref
    if fill_price is None or fill_price <= 0:
        return None
    side = str(signal.get("side") or "").upper()
    qty_int = int(qty)

    commission = _num(signal.get("commission"))
    stamp_duty = _num(signal.get("stamp_duty"))
    transfer_fee = _num(signal.get("transfer_fee"))
    total_fee = _num(signal.get("total_fee"))
    known_parts = [v for v in (commission, stamp_duty, transfer_fee) if v is not None]
    if total_fee is None and known_parts:
        total_fee = sum(known_parts)

    slippage: float | None = None
    if recorded_fill is not None and price_ref is not None and price_ref > 0:
        diff = recorded_fill - price_ref
        if side == "SELL":
            diff = -diff
        slippage = _round(diff * qty)

    observed_cost: float | None = None
    if total_fee is not None or slippage is not None:
        observed_cost = _round((total_fee or 0.0) + (slippage or 0.0))

    notional = fill_price * qty
    cost_bps = _round(observed_cost / notional * 10000) if observed_cost is not None and notional > 0 else None
    return {
        "symbol": signal.get("symbol"),
        "action": side or None,
        "clientOrderId": signal.get("id"),
        "orderQty": qty_int,
        "filledQty": qty_int,
        "avgFillPrice": fill_price,
        "commission": commission,
        "slippageCost": slippage,
        "marketImpact": None,
        "opportunityCost": None,
        "implementationShortfall": observed_cost,
        "totalCost": observed_cost,
        "totalCostBps": cost_bps,
    }


def _sum_known(values: Sequence[float | None]) -> float | None:
    known = [v for v in values if v is not None]
    return round(sum(known), 4) if known else None


def build_local_tca(signals: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    rows = [row for row in (signal_to_tca_row(s) for s in signals) if row is not None]
    count = len(rows)
    total_cost = _sum_known([r["totalCost"] for r in rows])
    total_commission = _sum_known([r["commission"] for r in rows])
    total_slippage = _sum_known([r["slippageCost"] for r in rows])
    total_shortfall = _sum_known([r["implementationShortfall"] for r in rows])
    return {
        "orderCount": count,
        "totalCost": total_cost,
        "totalCommission": total_commission,
        "totalSlippageCost": total_slippage,
        "totalMarketImpact": None,
        "totalOpportunityCost": None,
        "totalImplementationShortfall": total_shortfall,
        "avgCostPerOrder": _round(total_cost / count) if total_cost is not None and count else None,
        "analyses": rows,
        "note": NOTE,
    }