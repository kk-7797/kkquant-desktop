"""内核门面：api 层访问私有模块的唯一入口。

S3（单仓私有 + 发布物剥离）要求 api 不直接依赖私有模块，否则内核无法整体替换为
独立进程。本模块只做转发，不含业务逻辑；后续批次会把这里的实现改为本地服务调用。

已收敛：
- B2-1（只读）：advice.review、monitor、risk.overview
- B2-2：advice、memory、runner
- B2-3：strategy、strategy.plaza、trading、risk、trust
- B3-2：无状态能力（sample_klines、explain_alert）支持 ``QD_CORE_MODE=http``
  改走 kkcore；其余符号仍为进程内实现，默认 inproc 行为不变
"""

from typing import Any

from .advice import (
    AdviceCreate,
    AdviceDecide,
    AdviceRevise,
    AdviceService,
    AdviceStateError,
    AdviceStore,
    AlertCreate,
    SettleTask,
    StrategySignalCreate,
)
from .advice.review import build_daily_review, build_weekly_review
from .agent import AgentService
from .agent.llm_client import LlmClient
from .ai import AIEngine
from .backtest import MARKET_SOURCE_OFFLINE
from .core_transport import call as _core_call
from .core_transport import core_mode as _core_mode
from .memory import MemoryCreate, MemoryService, MemoryStore, MemoryUpdate
from .monitor import (
    MarketSnapshot,
    MonitorEngine,
    QuoteData,
    Rule,
    RuleEngine,
    ensure_default_rules,
    sync_stop_loss_rules,
)
from .risk import RiskControlService, RiskGate
from .risk.overview import PositionRow, apply_quotes, build_risk_overview, normalize_positions
from .runner import LIVE_CHANNELS, RunManager, RunStore
from .strategy import (
    AllocationService,
    DecayService,
    StrategyControlService,
    StrategyService,
    StrategyStore,
)
from .strategy.plaza import PlazaService
from .trading import CONTRACT_GATE_ENFORCED, ChannelRegistry, get_registry
from .trust import TrustService

# --- 双通道能力（B3）--------------------------------------------------------
#
# 这些是无状态、入参出参可 JSON 化的能力，``QD_CORE_MODE=http`` 时由 kkcore 提供，
# 默认 inproc 仍走本进程实现。有状态服务不在其列——它们需要先按句柄迁移。


def sample_klines(market: str, code: str, count: int = 250) -> list[dict[str, Any]]:
    """确定性样例日线；http 模式由 kkcore 生成。"""
    if _core_mode() == "http":
        bars = _core_call(
            "/v1/backtest/sample-klines",
            {"market": market, "code": code, "count": count},
        )
        return list(bars or [])
    from .backtest import sample_klines as local

    return local(market, code, count)


def explain_alert(
    alert: dict[str, Any],
    rule: dict[str, Any] | None,
    stats: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """告警归因解释；http 模式由 kkcore 计算。"""
    if _core_mode() == "http":
        result = _core_call(
            "/v1/monitor/explain-alert",
            {"alert": alert, "rule": rule, "stats": stats},
        )
        return dict(result or {})
    from .monitor import explain_alert as local

    return local(alert, rule, stats)


__all__ = [
    "AdviceCreate",
    "AdviceDecide",
    "AdviceRevise",
    "AdviceService",
    "AdviceStateError",
    "AdviceStore",
    "AgentService",
    "AIEngine",
    "AlertCreate",
    "AllocationService",
    "CONTRACT_GATE_ENFORCED",
    "ChannelRegistry",
    "DecayService",
    "LIVE_CHANNELS",
    "LlmClient",
    "MARKET_SOURCE_OFFLINE",
    "MemoryCreate",
    "MemoryService",
    "MemoryStore",
    "MemoryUpdate",
    "MarketSnapshot",
    "MonitorEngine",
    "PlazaService",
    "PositionRow",
    "QuoteData",
    "RiskControlService",
    "RiskGate",
    "Rule",
    "RuleEngine",
    "RunManager",
    "RunStore",
    "SettleTask",
    "StrategyControlService",
    "StrategyService",
    "StrategySignalCreate",
    "StrategyStore",
    "TrustService",
    "apply_quotes",
    "build_daily_review",
    "build_risk_overview",
    "build_weekly_review",
    "ensure_default_rules",
    "explain_alert",
    "get_registry",
    "normalize_positions",
    "sample_klines",
    "sync_stop_loss_rules",
]
