"""风险三指标与本机系统级平仓规则。

两个执行面已搬到公开客户端模块，因为它们是「随客户端分发的 I/O 与编排」：
- 下单前的风控闸门 ``RiskGate`` → ``quant_desk.clients.risk_gate``；
- 本机风控执行壳 ``RiskControlService`` → ``quant_desk.clients.risk_control``
  （规则合并与判定仍在内核 ``risk`` 句柄，客户端不持阈值逻辑）。

留在本包的是纯计算：三指标、平仓规则默认值与判定。
"""
from .exit_rules import DEFAULT_RULES, RULE_LABELS, ExitRule, evaluate_rule
from .overview import PositionRow, apply_quotes, build_risk_overview, normalize_positions

__all__ = [
    "PositionRow",
    "normalize_positions",
    "apply_quotes",
    "build_risk_overview",
    "ExitRule",
    "DEFAULT_RULES",
    "RULE_LABELS",
    "evaluate_rule",
]
