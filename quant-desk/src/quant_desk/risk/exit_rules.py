"""系统级兜底平仓规则（对齐 Vue 端 PresetExitRuleDefinition）。

客户端单机模式没有云端风控引擎，这里把 Vue 端同一套规则落到本机：默认只启用
硬止损（8%）与单笔最大亏损额（5000），其余规则保留但默认停用，避免一上线就
把用户的模拟持仓全部平掉。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

__all__ = [
    "DEFAULT_RULES",
    "RULE_LABELS",
    "ExitRule",
    "evaluate_rule",
    "merge_rules",
]

RULE_LABELS: dict[str, str] = {
    "STOP_LOSS": "硬止损",
    "MAX_LOSS_AMOUNT": "单笔最大亏损",
    "TAKE_PROFIT": "止盈",
    "MAX_HOLDING_TIME": "持仓超时",
    "TRAILING_STOP": "移动止损",
    "EOD_CLOSE": "尾盘平仓",
}

_DEFAULT_RULE_DICTS: tuple[dict[str, Any], ...] = (
    {"type": "STOP_LOSS", "enabled": True,
     "params": {"stop_loss_pct": 0.08}, "priority": 10, "scope": "POSITION"},
    {"type": "MAX_LOSS_AMOUNT", "enabled": True,
     "params": {"max_loss_amount": 5000.0}, "priority": 20, "scope": "POSITION"},
    {"type": "TAKE_PROFIT", "enabled": False,
     "params": {"take_profit_pct": 0.20}, "priority": 30, "scope": "POSITION"},
    {"type": "MAX_HOLDING_TIME", "enabled": False,
     "params": {"max_holding_minutes": 10080}, "priority": 40, "scope": "POSITION"},
    {"type": "TRAILING_STOP", "enabled": False,
     "params": {"trailing_pct": 0.05}, "priority": 50, "scope": "POSITION"},
    {"type": "EOD_CLOSE", "enabled": False,
     "params": {"eod_close_time": "14:55"}, "priority": 60, "scope": "SYSTEM"},
)


@dataclass
class ExitRule:
    type: str
    enabled: bool = True
    params: dict[str, Any] = field(default_factory=dict)
    priority: int = 50
    scope: str = "POSITION"

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "name": RULE_LABELS.get(self.type, self.type),
            "enabled": self.enabled,
            "params": self.params,
            "priority": self.priority,
            "scope": self.scope,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExitRule":
        rule_type = str(data.get("type") or "").upper()
        if rule_type not in RULE_LABELS:
            raise ValueError(f"未知平仓规则：{rule_type or '空'}")
        return cls(
            type=rule_type,
            enabled=bool(data.get("enabled", True)),
            params=dict(data.get("params") or {}),
            priority=int(data.get("priority", 50)),
            scope=str(data.get("scope") or "POSITION"),
        )


DEFAULT_RULES: tuple[ExitRule, ...] = tuple(
    ExitRule.from_dict(d) for d in _DEFAULT_RULE_DICTS
)


def merge_rules(raw: list[dict[str, Any]] | None) -> list[ExitRule]:
    """把用户保存的规则合并到默认规则上：缺项补默认，未知项忽略。

    不直接采用用户 JSON 的原因：规则表结构升级/字段被手工改坏时，
    风控不能因为一条坏配置整块失效。
    """
    saved = {str(r.get("type") or "").upper(): r for r in (raw or [])}
    merged: list[ExitRule] = []
    for default in DEFAULT_RULES:
        entry = saved.get(default.type)
        if entry is None:
            merged.append(ExitRule(
                type=default.type, enabled=default.enabled,
                params=dict(default.params), priority=default.priority,
                scope=default.scope))
            continue
        params = dict(default.params)
        params.update(entry.get("params") or {})
        merged.append(ExitRule(
            type=default.type,
            enabled=bool(entry.get("enabled", default.enabled)),
            params=params,
            priority=int(entry.get("priority", default.priority)),
            scope=str(entry.get("scope") or default.scope),
        ))
    merged.sort(key=lambda r: r.priority)
    return merged


def _num(value: Any, fallback: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return fallback


def evaluate_rule(rule: ExitRule, *, avg_cost: float, last_price: float,
                  qty: int, highest_price: float = 0.0,
                  holding_minutes: float | None = None,
                  now: datetime | None = None) -> str:
    """命中返回中文原因；未命中返回空字符串。"""
    if not rule.enabled or qty <= 0 or avg_cost <= 0 or last_price <= 0:
        return ""

    pnl_pct = last_price / avg_cost - 1.0
    pnl_amount = (last_price - avg_cost) * qty

    if rule.type == "STOP_LOSS":
        threshold = _num(rule.params.get("stop_loss_pct"), 0.08)
        if pnl_pct <= -threshold:
            return f"触发硬止损：亏损 {pnl_pct * 100:.2f}% ≤ -{threshold * 100:.2f}%"
        return ""

    if rule.type == "MAX_LOSS_AMOUNT":
        threshold = _num(rule.params.get("max_loss_amount"), 5000.0)
        if pnl_amount <= -threshold:
            return f"触发最大亏损额：浮亏 {pnl_amount:.2f} ≤ -{threshold:.2f}"
        return ""

    if rule.type == "TAKE_PROFIT":
        threshold = _num(rule.params.get("take_profit_pct"), 0.20)
        if pnl_pct >= threshold:
            return f"触发止盈：盈利 {pnl_pct * 100:.2f}% ≥ {threshold * 100:.2f}%"
        return ""

    if rule.type == "MAX_HOLDING_TIME":
        if holding_minutes is None:
            return ""
        threshold = _num(rule.params.get("max_holding_minutes"), 10080)
        if holding_minutes >= threshold:
            return f"触发持仓超时：已持有 {holding_minutes:.0f} 分钟 ≥ {threshold:.0f} 分钟"
        return ""

    if rule.type == "TRAILING_STOP":
        threshold = _num(rule.params.get("trailing_pct"), 0.05)
        if highest_price > avg_cost and last_price <= highest_price * (1 - threshold):
            drawdown = 1 - last_price / highest_price
            return f"触发移动止损：从最高价回撤 {drawdown * 100:.2f}% ≥ {threshold * 100:.2f}%"
        return ""

    if rule.type == "EOD_CLOSE":
        raw = str(rule.params.get("eod_close_time") or "14:55")
        try:
            hh, mm = raw.split(":")
            cutoff = (int(hh), int(mm))
        except (ValueError, AttributeError):
            cutoff = (14, 55)
        current = now or datetime.now()
        if (current.hour, current.minute) >= cutoff:
            return f"触发尾盘平仓：当前 {current:%H:%M} ≥ {raw}"
        return ""

    return ""
