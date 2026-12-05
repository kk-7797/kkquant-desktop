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

from __future__ import annotations

import asyncio
from pathlib import Path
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
from .backtest import (
    MARKET_SOURCE_OFFLINE,
    STRATEGIES,
    BacktestUnavailable,
    detect_overfitting,
    run_backtest,
    run_backtest_with_factory,
    run_cross_section_backtest,
    run_param_sweep,
    run_portfolio_backtest,
)
from .config import RiskConfig
from .core_transport import call as _core_call
from .core_transport import core_mode as _core_mode
from .core_transport import open_handle as _core_open
from .core_transport import rpc as _core_rpc
from .memory import Memory, MemoryCreate, MemoryService, MemoryStore, MemoryUpdate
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
    TEMPLATES,
    AllocationService,
    DecayService,
    DraftClarifyError,
    DraftRequest,
    DraftSaveRequest,
    StrategyControlError,
    StrategyControlService,
    StrategyCreate,
    StrategyService,
    StrategyStateError,
    StrategyStore,
    StrategyUpdate,
    build_draft,
    build_save_payload,
    check_sandbox,
    generate_from_template,
    make_strategy_factory,
)
from .strategy.allocation import StrategyAllocation
from .strategy.control import ControlCommand
from .strategy.draft import AssumptionsMissing
from .strategy.plaza import PlazaService, PlazaStrategy
from .trading import CONTRACT_GATE_ENFORCED, ChannelRegistry, get_registry
from .trust import TrustService, TrustStatus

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


class _RemoteService:
    """句柄代理基类：首次调用时在 kkcore 打开对应服务。"""

    handle: str

    def __init__(self) -> None:
        self._opened = False

    async def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        # 传输是阻塞的 urllib，放到线程里，避免卡住事件循环
        if not self._opened:
            await asyncio.to_thread(_core_open, self.handle)
            self._opened = True
        return await asyncio.to_thread(_core_rpc, self.handle, method, *args, **kwargs)

    def _sync(self, method: str, *args: Any, **kwargs: Any) -> Any:
        # 同步接口（如广场/分配）沿用原有的同步调用形态
        if not self._opened:
            _core_open(self.handle)
            self._opened = True
        return _core_rpc(self.handle, method, *args, **kwargs)


class _RemoteMemoryService(_RemoteService):
    """memory 服务的句柄代理（仅 http 模式）：签名与 ``MemoryService`` 一致。"""

    handle = "memory"

    async def create(self, req: MemoryCreate, *, owner_scope: str = "GUEST") -> Memory:
        return Memory.model_validate(await self._call("create", req, owner_scope=owner_scope))

    async def get(self, memory_id: str) -> Memory | None:
        data = await self._call("get", memory_id)
        return Memory.model_validate(data) if data else None

    async def list(self, *, category: str | None = None,
                   include_expired: bool = False,
                   owner_scope: str | None = None,
                   all_owners: bool = False) -> list[Memory]:
        data = await self._call(
            "list", category=category, include_expired=include_expired,
            owner_scope=owner_scope, all_owners=all_owners)
        return [Memory.model_validate(item) for item in data or []]

    async def update(self, memory_id: str, req: MemoryUpdate, *,
                     owner_scope: str | None = None) -> Memory | None:
        data = await self._call("update", memory_id, req, owner_scope=owner_scope)
        return Memory.model_validate(data) if data else None

    async def delete(self, memory_id: str, *, owner_scope: str | None = None,
                     all_owners: bool = False) -> bool:
        return bool(await self._call(
            "delete", memory_id, owner_scope=owner_scope, all_owners=all_owners))


def make_memory_service(db_path: Path) -> tuple[Any, MemoryStore | None]:
    """返回 (service, store)。http 模式下库由 kkcore 持有，store 为 None。"""
    if _core_mode() == "http":
        return _RemoteMemoryService(), None
    store = MemoryStore(db_path)
    return MemoryService(store), store


class _RemoteTrustService(_RemoteService):
    """trust 服务的句柄代理（仅 http 模式）。"""

    handle = "trust"

    async def status(self) -> TrustStatus:
        return TrustStatus(**await self._call("status"))


def make_trust_service(risk_cfg: RiskConfig, advice: Any, memory: Any) -> Any:
    """http 模式下 trust 连同它依赖的 advice/memory 一起由 kkcore 持有。"""
    if _core_mode() == "http":
        return _RemoteTrustService()
    return TrustService(risk_cfg, advice, memory)


def _plaza_from_row(data: dict[str, Any]) -> PlazaStrategy:
    return PlazaStrategy(
        id=data["id"], name=data["name"], description=data.get("description") or "",
        code=data["code"], author=data["author"], tags=list(data.get("tags") or []),
        source=data["source"], created_at=data["created_at"],
        downloads=int(data.get("downloads") or 0),
        explanation=data.get("explanation") or "",
        data_requirements=data.get("dataRequirements"))


class _RemotePlazaService(_RemoteService):
    """plaza 服务的句柄代理（仅 http 模式）：同步接口与 PlazaService 一致。"""

    handle = "plaza"

    def list(self, *, source: str | None = None, tag: str | None = None) -> list[PlazaStrategy]:
        rows = self._sync("list", source=source, tag=tag) or []
        return [_plaza_from_row(row) for row in rows]

    def get(self, plaza_id: str) -> PlazaStrategy | None:
        row = self._sync("get", plaza_id)
        return _plaza_from_row(row) if row else None

    def publish(self, name: str, description: str, code: str, author: str,
                tags: list[str], explanation: str,
                data_requirements: dict[str, Any] | None = None) -> PlazaStrategy:
        row = self._sync(
            "publish", name, description, code, author, tags, explanation,
            data_requirements=data_requirements)
        return _plaza_from_row(row)

    def increment_download(self, plaza_id: str) -> None:
        self._sync("increment_download", plaza_id)

    def close(self) -> None:
        """库由 kkcore 持有，这里无需回收。"""


def make_plaza_service(db_path: Path) -> Any:
    if _core_mode() == "http":
        return _RemotePlazaService()
    return PlazaService(db_path)


class _RemoteAllocationService(_RemoteService):
    """allocation 服务的句柄代理（仅 http 模式）：同步接口一致。"""

    handle = "allocation"

    def summary(self) -> dict[str, Any]:
        return dict(self._sync("summary") or {})

    def get_allocation(self, strategy_id: str) -> StrategyAllocation | None:
        data = self._sync("get_allocation", strategy_id)
        return StrategyAllocation(**data) if data else None

    def set_strategy_allocation(self, strategy_id: str, method: str,
                                fixed_capital: float = 0.0,
                                weight: float = 1.0) -> StrategyAllocation:
        data = self._sync(
            "set_strategy_allocation", strategy_id, method, fixed_capital, weight)
        return StrategyAllocation(**data)

    def get_available_capital(self, strategy_id: str) -> float:
        return float(self._sync("get_available_capital", strategy_id))

    def reset_daily_usage(self) -> None:
        self._sync("reset_daily_usage")


def make_allocation_service(config_path: Path) -> Any:
    if _core_mode() == "http":
        return _RemoteAllocationService()
    return AllocationService(config_path)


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
    "AssumptionsMissing",
    "BacktestUnavailable",
    "CONTRACT_GATE_ENFORCED",
    "ChannelRegistry",
    "ControlCommand",
    "DecayService",
    "DraftClarifyError",
    "DraftRequest",
    "DraftSaveRequest",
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
    "PlazaStrategy",
    "PositionRow",
    "QuoteData",
    "RiskControlService",
    "RiskGate",
    "Rule",
    "RuleEngine",
    "RunManager",
    "RunStore",
    "STRATEGIES",
    "SettleTask",
    "StrategyControlError",
    "StrategyControlService",
    "StrategyCreate",
    "StrategyService",
    "StrategySignalCreate",
    "StrategyStateError",
    "StrategyStore",
    "StrategyUpdate",
    "StrategyAllocation",
    "TEMPLATES",
    "TrustService",
    "apply_quotes",
    "build_daily_review",
    "build_draft",
    "build_risk_overview",
    "build_save_payload",
    "build_weekly_review",
    "check_sandbox",
    "detect_overfitting",
    "ensure_default_rules",
    "explain_alert",
    "generate_from_template",
    "get_registry",
    "make_allocation_service",
    "make_memory_service",
    "make_plaza_service",
    "make_strategy_factory",
    "make_trust_service",
    "normalize_positions",
    "run_backtest",
    "run_backtest_with_factory",
    "run_cross_section_backtest",
    "run_param_sweep",
    "run_portfolio_backtest",
    "sample_klines",
    "sync_stop_loss_rules",
]
