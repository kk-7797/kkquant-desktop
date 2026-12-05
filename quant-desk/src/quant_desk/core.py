"""内核门面：api 层访问私有模块的唯一入口。

S3（单仓私有 + 发布物剥离）要求 api 不直接依赖私有模块，否则内核无法整体替换为
独立进程。本模块只做转发，不含业务逻辑；后续批次会把这里的实现改为本地服务调用。

已收敛：
- B2-1（只读）：advice.review、monitor、risk.overview
- B2-2：advice、memory、runner
- B2-3：strategy、strategy.plaza、trading、risk、trust
"""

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
from .backtest import MARKET_SOURCE_OFFLINE, sample_klines
from .memory import MemoryCreate, MemoryService, MemoryStore, MemoryUpdate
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
