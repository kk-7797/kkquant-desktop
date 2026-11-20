"""主动监控与告警（产品设计方案 4.1）。

把 agent 从「问答工具」变成「助手」——按规则巡检、结构化推送、防骚扰。
"""
from .defaults import DEFAULT_RULES, ensure_default_rules, sync_stop_loss_rules
from .engine import MonitorEngine, is_trading_hours, is_weekday
from .rules import RULE_TYPES, AlertTrigger, MarketSnapshot, QuoteData, Rule, RuleEngine
from .why import LEVEL_REASON, RULE_TYPE_LABEL, explain_alert

__all__ = [
    "MonitorEngine", "is_trading_hours", "is_weekday",
    "Rule", "RuleEngine", "MarketSnapshot", "QuoteData", "AlertTrigger",
    "RULE_TYPES",
    "DEFAULT_RULES", "ensure_default_rules", "sync_stop_loss_rules",
    "explain_alert", "RULE_TYPE_LABEL", "LEVEL_REASON",
]
