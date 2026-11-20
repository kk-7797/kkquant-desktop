"""盘后复盘卡与周报「说过 vs 做过」（W3-3）。

两条硬规则写在这里，不写在界面上：

1. **生成失败必须显式报错**：读不到结算、读不到建议时，卡片给出 ``status=partial``
   与逐条 ``errors``，绝不返回一张看起来正常的空卡。空卡比报错更危险——用户会
   以为"今天真的没发生什么"。
2. **「说过」与「做过」分开算**：建议数是 Agent 说的，委托号与成交才是做的。
   把两者混成一个数字，复盘就变成自我表扬。
"""
from __future__ import annotations

from typing import Any

__all__ = ["build_daily_review", "build_weekly_review"]

_STATUS_TEXT = {
    "proposed": "待处理",
    "accepted": "已确认",
    "rejected": "已拒绝",
    "executed": "已执行",
    "expired": "已过期",
}


def _counts(advices: list[Any]) -> dict[str, int]:
    counts = {key: 0 for key in _STATUS_TEXT}
    for advice in advices:
        status = str(getattr(advice, "status", ""))
        if status in counts:
            counts[status] += 1
    counts["total"] = len(advices)
    return counts


def _pnl(outcome: Any | None) -> float | None:
    if outcome is None:
        return None
    value = getattr(outcome, "pnl_pct", None)
    return float(value) if isinstance(value, (int, float)) else None


def build_daily_review(*, date: str, advices: list[Any],
                       outcomes: dict[str, Any] | None,
                       generated_at: str,
                       errors: list[str] | None = None) -> dict[str, Any]:
    """当日复盘卡。``outcomes`` 为 None 表示结算结果没读到（不是"没有结算"）。"""
    errors = list(errors or [])
    settled_source_missing = outcomes is None
    outcomes = outcomes or {}

    counts = _counts(advices)
    settled = sum(1 for advice in advices if getattr(advice, "id", "") in outcomes)
    notes: list[str] = []
    if not advices:
        notes.append("当日没有产生建议。空不代表没问题——先确认策略与 Agent 是否在运行。")
    if settled_source_missing:
        errors.append("结算结果读取失败：今天对错无法判定，卡片只展示决策记录")
    elif advices and settled == 0:
        notes.append("尚无结算样本：T+5 结算未到，当日不判断对错")

    headline = (
        f"当日 {counts['total']} 条建议：确认 {counts['accepted']}、"
        f"拒绝 {counts['rejected']}、待处理 {counts['proposed']}"
    )
    if settled:
        headline += f"；已结算 {settled} 条"

    rows: list[dict[str, Any]] = []
    for advice in advices:
        outcome = outcomes.get(getattr(advice, "id", ""))
        rows.append({
            "id": getattr(advice, "id", ""),
            "symbol": getattr(advice, "symbol", ""),
            "side": getattr(advice, "side", ""),
            "qty": getattr(advice, "qty", 0),
            "status": getattr(advice, "status", ""),
            "status_text": _STATUS_TEXT.get(str(getattr(advice, "status", "")), ""),
            "reject_reason": getattr(advice, "reject_reason", None),
            "ordered": bool(getattr(advice, "order_client_id", None)),
            "pnl_pct": _pnl(outcome),
            "outcome": getattr(outcome, "outcome", None) if outcome else None,
        })

    return {
        "date": date,
        "generated_at": generated_at,
        "status": "partial" if errors else "ok",
        "errors": errors,
        "headline": headline,
        "counts": counts,
        "settled": settled,
        "notes": notes,
        "rows": rows,
    }


def build_weekly_review(*, date_from: str, date_to: str, advices: list[Any],
                        outcomes: dict[str, Any] | None,
                        generated_at: str,
                        errors: list[str] | None = None) -> dict[str, Any]:
    """「说过 vs 做过」周报：把建议数和真实委托分开算。"""
    errors = list(errors or [])
    settled_source_missing = outcomes is None
    outcomes = outcomes or {}

    counts = _counts(advices)
    buy = sum(1 for a in advices if getattr(a, "side", "") == "buy")
    sell = sum(1 for a in advices if getattr(a, "side", "") == "sell")
    ordered = [a for a in advices if getattr(a, "order_client_id", None)]
    accepted_no_order = [
        a for a in advices
        if getattr(a, "status", "") == "accepted" and not getattr(a, "order_client_id", None)
    ]
    qty_adjusted = [
        a for a in advices if getattr(a, "reject_reason", None) == "qty_adjusted"
    ]
    rejects: dict[str, int] = {}
    for advice in advices:
        reason = getattr(advice, "reject_reason", None)
        if getattr(advice, "status", "") == "rejected" and reason:
            rejects[reason] = rejects.get(reason, 0) + 1

    settled = [outcomes[a.id] for a in advices if getattr(a, "id", "") in outcomes]
    wins = sum(1 for o in settled if getattr(o, "outcome", "") == "win")
    pnls = [_pnl(o) for o in settled]
    pnls = [p for p in pnls if p is not None]
    win_rate = round(wins / len(settled) * 100, 2) if settled else None
    avg_pnl = round(sum(pnls) / len(pnls), 2) if pnls else None

    gaps: list[dict[str, Any]] = [
        {"key": "accepted_not_ordered", "label": "确认了但没下单",
         "count": len(accepted_no_order)},
        {"key": "qty_adjusted", "label": "改量作废（原建议被推翻）",
         "count": len(qty_adjusted)},
        {"key": "rejected", "label": "拒绝的建议", "count": counts["rejected"]},
    ]

    notes: list[str] = []
    if settled_source_missing:
        errors.append("结算结果读取失败：本周胜率与平均收益无法判定")
    elif not settled:
        notes.append("本周尚无结算样本，胜率不给数字")
    if not ordered and counts["accepted"]:
        notes.append("本周确认过的建议都没有委托号：可能只是没下单，也可能通道没接上")

    headline = (
        f"本周说过 {counts['total']} 条（买 {buy} / 卖 {sell}），"
        f"真下单 {len(ordered)} 条；确认未下单 {len(accepted_no_order)} 条"
    )

    rows: list[dict[str, Any]] = []
    for advice in advices:
        outcome = outcomes.get(getattr(advice, "id", ""))
        rows.append({
            "id": getattr(advice, "id", ""),
            "created_at": getattr(advice, "created_at", ""),
            "trade_date": getattr(advice, "trade_date", ""),
            "symbol": getattr(advice, "symbol", ""),
            "side": getattr(advice, "side", ""),
            "said_qty": getattr(advice, "qty", 0),
            "status": getattr(advice, "status", ""),
            "status_text": _STATUS_TEXT.get(str(getattr(advice, "status", "")), ""),
            "reject_reason": getattr(advice, "reject_reason", None),
            "did": "已下单" if getattr(advice, "order_client_id", None) else "未下单",
            "order_client_id": getattr(advice, "order_client_id", None),
            "pnl_pct": _pnl(outcome),
            "outcome": getattr(outcome, "outcome", None) if outcome else None,
        })

    return {
        "week": {"from": date_from, "to": date_to},
        "generated_at": generated_at,
        "status": "partial" if errors else "ok",
        "errors": errors,
        "headline": headline,
        "said": {"total": counts["total"], "buy": buy, "sell": sell,
                 "accepted": counts["accepted"], "rejected": counts["rejected"],
                 "proposed": counts["proposed"], "expired": counts["expired"]},
        "did": {"ordered": len(ordered), "executed": counts["executed"],
                "accepted_not_ordered": len(accepted_no_order)},
        "gaps": gaps,
        "rejects": rejects,
        "settled": len(settled),
        "win_rate": win_rate,
        "avg_pnl_pct": avg_pnl,
        "notes": notes,
        "rows": rows,
    }
