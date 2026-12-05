"""内核门面：api 层访问私有模块的唯一入口。

S3（单仓私有 + 发布物剥离）要求 api 不直接依赖私有模块，否则内核无法整体替换为
独立进程。本模块只做转发，不含业务逻辑；后续批次会把这里的实现改为本地服务调用。

已收敛（B2 第一批，只读路径）：
- advice.review  → 日报 / 周报
- monitor        → 监控引擎、规则、快照
- risk.overview  → 风险总览（只读视图）
"""

from .advice.review import build_daily_review, build_weekly_review
from .monitor import (
    MarketSnapshot,
    MonitorEngine,
    QuoteData,
    Rule,
    RuleEngine,
    ensure_default_rules,
    explain_alert,
    sync_stop_loss_rules,
)
from .risk.overview import PositionRow, apply_quotes, build_risk_overview, normalize_positions

__all__ = [
    "build_daily_review",
    "build_weekly_review",
    "MarketSnapshot",
    "MonitorEngine",
    "QuoteData",
    "Rule",
    "RuleEngine",
    "ensure_default_rules",
    "explain_alert",
    "sync_stop_loss_rules",
    "PositionRow",
    "apply_quotes",
    "build_risk_overview",
    "normalize_positions",
]
