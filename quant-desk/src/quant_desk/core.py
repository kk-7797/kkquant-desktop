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
    Advice,
    AdviceCreate,
    AdviceDecide,
    AdviceOutcome,
    AdviceRevise,
    AdviceService,
    AdviceStateError,
    AdviceStats,
    AdviceStore,
    Alert,
    AlertCreate,
    SettleTask,
    StrategySignal,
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
from .core_transport import CoreRpcError as _CoreRpcError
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
    BacktestExplanation,
    DecayService,
    DraftClarifyError,
    DraftRequest,
    DraftSaveRequest,
    ItemRollbackResult,
    Strategy,
    StrategyBacktest,
    StrategyControlError,
    StrategyControlService,
    StrategyCreate,
    StrategyService,
    StrategyStateError,
    StrategyStore,
    StrategyUpdate,
    StrategyVersion,
    VersionDiff,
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


class _RemoteAdviceService(_RemoteService):
    """advice 服务的句柄代理（仅 http 模式）：签名与 ``AdviceService`` 一致。"""

    handle = "advice"

    async def _rpc(self, method: str, *args: Any, **kwargs: Any) -> Any:
        # AdviceStateError 继承 ValueError（状态机 409）。跨进程只剩 ValueError 语义，
        # 这里补回本地异常类，端点里的 except AdviceStateError 才不会漏成 500。
        try:
            return await self._call(method, *args, **kwargs)
        except ValueError as exc:
            raise AdviceStateError(str(exc)) from exc

    # --- advice -----------------------------------------------------------

    async def create(self, req: AdviceCreate, *,
                     owner_scope: str = "GUEST", owner_id: str = "") -> Advice:
        data = await self._rpc("create", req, owner_scope=owner_scope, owner_id=owner_id)
        return Advice.model_validate(data)

    async def get(self, advice_id: str) -> Advice | None:
        data = await self._rpc("get", advice_id)
        return Advice.model_validate(data) if data else None

    async def list(self, *, date: str | None = None,
                   date_from: str | None = None,
                   date_to: str | None = None,
                   status: str | None = None,
                   symbol: str | None = None,
                   reject_reason: str | None = None,
                   owner_scope: str | None = None,
                   owner_id: str | None = None) -> list[Advice]:
        data = await self._rpc(
            "list", date=date, date_from=date_from, date_to=date_to,
            status=status, symbol=symbol, reject_reason=reject_reason,
            owner_scope=owner_scope, owner_id=owner_id)
        return [Advice.model_validate(item) for item in data or []]

    async def decide(self, advice_id: str, req: AdviceDecide, *,
                     owner_scope: str | None = None,
                     owner_id: str | None = None) -> Advice:
        data = await self._rpc(
            "decide", advice_id, req, owner_scope=owner_scope, owner_id=owner_id)
        return Advice.model_validate(data)

    async def revise(self, advice_id: str, req: AdviceRevise, *,
                     owner_scope: str = "GUEST", owner_id: str = "") -> Advice:
        data = await self._rpc(
            "revise", advice_id, req, owner_scope=owner_scope, owner_id=owner_id)
        return Advice.model_validate(data)

    async def mark_executed(self, advice_id: str, order_client_id: str) -> Advice:
        data = await self._rpc("mark_executed", advice_id, order_client_id)
        return Advice.model_validate(data)

    async def expire_stale(self, *, owner_scope: str | None = None,
                           owner_id: str | None = None) -> int:
        return int(await self._rpc(
            "expire_stale", owner_scope=owner_scope, owner_id=owner_id))

    # --- outcome ----------------------------------------------------------

    async def settle(self, advice_id: str, horizon_days: int,
                     price_at_settle: float) -> AdviceOutcome:
        data = await self._rpc("settle", advice_id, horizon_days, price_at_settle)
        return AdviceOutcome.model_validate(data)

    async def get_outcome(self, advice_id: str) -> AdviceOutcome | None:
        data = await self._rpc("get_outcome", advice_id)
        return AdviceOutcome.model_validate(data) if data else None

    async def outcomes_for(self, advice_ids: list[str]) -> dict[str, AdviceOutcome]:
        data = await self._rpc("outcomes_for", advice_ids)
        return {key: AdviceOutcome.model_validate(item)
                for key, item in (data or {}).items()}

    async def list_outcomes(self, *, date_from: str | None = None,
                            date_to: str | None = None) -> list[AdviceOutcome]:
        data = await self._rpc("list_outcomes", date_from=date_from, date_to=date_to)
        return [AdviceOutcome.model_validate(item) for item in data or []]

    # --- stats ------------------------------------------------------------

    async def stats(self, period: str = "week", *,
                    owner_scope: str | None = None,
                    owner_id: str | None = None) -> AdviceStats:
        data = await self._rpc(
            "stats", period, owner_scope=owner_scope, owner_id=owner_id)
        return AdviceStats.model_validate(data)

    # --- alert ------------------------------------------------------------

    async def create_alert(self, req: AlertCreate) -> Alert:
        data = await self._rpc("create_alert", req)
        return Alert.model_validate(data)

    async def list_alerts(self, *, date: str | None = None,
                          level: str | None = None,
                          acked: bool | None = None) -> list[Alert]:
        data = await self._rpc("list_alerts", date=date, level=level, acked=acked)
        return [Alert.model_validate(item) for item in data or []]

    async def ack_alert(self, alert_id: str) -> bool:
        return bool(await self._rpc("ack_alert", alert_id))

    async def ack_alerts_group(self, *, rule_id: str, symbol: str | None = None,
                               level: str | None = None) -> int:
        return int(await self._rpc(
            "ack_alerts_group", rule_id=rule_id, symbol=symbol, level=level))

    async def ack_all_alerts(self, *, before: str | None = None) -> int:
        return int(await self._rpc("ack_all_alerts", before=before))

    async def get_alert(self, alert_id: str) -> Alert | None:
        data = await self._rpc("get_alert", alert_id)
        return Alert.model_validate(data) if data else None

    # --- strategy_signal → advice 闭环 -----------------------------------

    async def create_signal(self, req: StrategySignalCreate, *,
                            owner_scope: str = "GUEST",
                            owner_id: str = "") -> StrategySignal:
        data = await self._rpc(
            "create_signal", req, owner_scope=owner_scope, owner_id=owner_id)
        return StrategySignal.model_validate(data)

    async def list_signals(self, *, strategy_id: str | None = None,
                           symbol: str | None = None,
                           conflict_status: str | None = None,
                           is_paper: bool | None = None,
                           owner_scope: str | None = None,
                           owner_id: str | None = None) -> list[StrategySignal]:
        data = await self._rpc(
            "list_signals", strategy_id=strategy_id, symbol=symbol,
            conflict_status=conflict_status, is_paper=is_paper,
            owner_scope=owner_scope, owner_id=owner_id)
        return [StrategySignal.model_validate(item) for item in data or []]

    async def resolve_conflict(self, signal_id: str, accept: bool, *,
                               owner_scope: str = "GUEST",
                               owner_id: str = "") -> StrategySignal:
        data = await self._rpc(
            "resolve_conflict", signal_id, accept,
            owner_scope=owner_scope, owner_id=owner_id)
        return StrategySignal.model_validate(data)


def make_advice_service(db_path: Path) -> tuple[Any, AdviceStore | None]:
    """返回 (service, store)。http 模式下库由 kkcore 持有，store 为 None。

    ``store`` 只用于接云端同步钩子与关库；http 模式下这两件事都在 kkcore 侧完成。
    """
    if _core_mode() == "http":
        return _RemoteAdviceService(), None
    store = AdviceStore(db_path)
    return AdviceService(store), store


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


class _RemoteStrategyService(_RemoteService):
    """strategy 服务的句柄代理（仅 http 模式）：签名与 ``StrategyService`` 一致。"""

    handle = "strategy"

    async def _rpc(self, method: str, *args: Any, **kwargs: Any) -> Any:
        # StrategyStateError 继承 ValueError（非法状态流转 409）：跨进程只剩 ValueError 语义，
        # 这里补回本地异常类，路由里的 except StrategyStateError 才不会漏成 500。
        try:
            return await self._call(method, *args, **kwargs)
        except ValueError as exc:
            raise StrategyStateError(str(exc)) from exc

    async def create(self, req: StrategyCreate, *,
                     owner_scope: str = "GUEST", owner_id: str = "") -> Strategy:
        data = await self._rpc("create", req, owner_scope=owner_scope, owner_id=owner_id)
        return Strategy.model_validate(data)

    async def get(self, strategy_id: str) -> Strategy | None:
        data = await self._rpc("get", strategy_id)
        return Strategy.model_validate(data) if data else None

    async def get_owner(self, strategy_id: str) -> tuple[str, str] | None:
        data = await self._rpc("get_owner", strategy_id)
        return (str(data[0]), str(data[1])) if data else None

    async def list(self, *, status: str | None = None,
                   tag: str | None = None,
                   owner_scope: str | None = None,
                   owner_id: str | None = None) -> list[Strategy]:
        data = await self._rpc(
            "list", status=status, tag=tag,
            owner_scope=owner_scope, owner_id=owner_id)
        return [Strategy.model_validate(item) for item in data or []]

    async def update(self, strategy_id: str, req: StrategyUpdate) -> Strategy | None:
        data = await self._rpc("update", strategy_id, req)
        return Strategy.model_validate(data) if data else None

    async def link_to_cloud(self, strategy_id: str, cloud_id: str,
                            rev: int = 1) -> Strategy | None:
        data = await self._rpc("link_to_cloud", strategy_id, cloud_id, rev)
        return Strategy.model_validate(data) if data else None

    async def unlink_from_cloud(self, strategy_id: str) -> Strategy | None:
        data = await self._rpc("unlink_from_cloud", strategy_id)
        return Strategy.model_validate(data) if data else None

    async def delete(self, strategy_id: str) -> bool:
        return bool(await self._rpc("delete", strategy_id))

    async def transition_status(self, strategy_id: str, new_status: str) -> Strategy:
        data = await self._rpc("transition_status", strategy_id, new_status)
        return Strategy.model_validate(data)

    async def list_versions(self, strategy_id: str) -> list[StrategyVersion]:
        data = await self._rpc("list_versions", strategy_id)
        return [StrategyVersion.model_validate(item) for item in data or []]

    async def get_version(self, strategy_id: str,
                          version: int) -> StrategyVersion | None:
        data = await self._rpc("get_version", strategy_id, version)
        return StrategyVersion.model_validate(data) if data else None

    async def diff_versions(self, strategy_id: str, from_version: int,
                            to_version: int | None = None) -> VersionDiff | None:
        data = await self._rpc("diff_versions", strategy_id, from_version, to_version)
        return VersionDiff.model_validate(data) if data else None

    async def rollback_items(self, strategy_id: str, from_version: int,
                             keys: list[str]) -> ItemRollbackResult:
        data = await self._rpc("rollback_items", strategy_id, from_version, keys)
        return ItemRollbackResult.model_validate(data)

    async def rollback(self, strategy_id: str, version: int) -> Strategy | None:
        data = await self._rpc("rollback", strategy_id, version)
        return Strategy.model_validate(data) if data else None

    async def save_backtest(self, strategy_id: str, market: str, code: str,
                            count: int, result: dict,
                            *, owner_scope: str = "GUEST") -> StrategyBacktest:
        data = await self._rpc(
            "save_backtest", strategy_id, market, code, count, result,
            owner_scope=owner_scope)
        return StrategyBacktest.model_validate(data)

    async def list_backtests(self, strategy_id: str) -> list[StrategyBacktest]:
        data = await self._rpc("list_backtests", strategy_id)
        return [StrategyBacktest.model_validate(item) for item in data or []]

    async def explain_backtest(self, strategy_id: str,
                               backtest_id: str | None = None
                               ) -> BacktestExplanation | None:
        data = await self._rpc("explain_backtest", strategy_id, backtest_id)
        return BacktestExplanation.model_validate(data) if data else None


def make_strategy_service(db_path: Path) -> tuple[Any, StrategyStore | None]:
    """返回 (service, store)。http 模式下库由 kkcore 持有，store 为 None。"""
    if _core_mode() == "http":
        return _RemoteStrategyService(), None
    store = StrategyStore(db_path)
    return StrategyService(store), store


class _RemoteStrategyControlService(_RemoteService):
    """strategy_control 服务的句柄代理（仅 http 模式）：同步接口一致。"""

    handle = "strategy_control"

    def control(self, strategy_id: str, cmd: ControlCommand, *,
                owner_scope: str, owner_id: str,
                trust_level: str = "L2", risk_blocked: bool = True) -> dict[str, Any]:
        try:
            data = self._sync(
                "control", strategy_id, cmd, owner_scope=owner_scope, owner_id=owner_id,
                trust_level=trust_level, risk_blocked=risk_blocked)
        except _CoreRpcError as exc:
            # 端点按 code/status 回 403/404/409/429：错误码必须原样还回来
            raise StrategyControlError(
                str(exc.extra.get("code") or "CORE_ERROR"), exc.message,
                int(exc.extra.get("status") or 409)) from exc
        return dict(data or {})


def make_strategy_control_service(store: StrategyStore | None) -> Any:
    """http 模式下控制服务与策略服务同库，由 kkcore 持有。"""
    if _core_mode() == "http":
        return _RemoteStrategyControlService()
    assert store is not None
    return StrategyControlService(store)


__all__ = [
    "Advice",
    "AdviceCreate",
    "AdviceDecide",
    "AdviceOutcome",
    "AdviceRevise",
    "AdviceService",
    "AdviceStateError",
    "AdviceStats",
    "AdviceStore",
    "AgentService",
    "AIEngine",
    "Alert",
    "AlertCreate",
    "AllocationService",
    "AssumptionsMissing",
    "BacktestExplanation",
    "BacktestUnavailable",
    "CONTRACT_GATE_ENFORCED",
    "ChannelRegistry",
    "ControlCommand",
    "DecayService",
    "DraftClarifyError",
    "DraftRequest",
    "DraftSaveRequest",
    "ItemRollbackResult",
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
    "Strategy",
    "StrategyBacktest",
    "StrategyControlError",
    "StrategyControlService",
    "StrategyCreate",
    "StrategyService",
    "StrategySignal",
    "StrategySignalCreate",
    "StrategyStateError",
    "StrategyStore",
    "StrategyUpdate",
    "StrategyVersion",
    "StrategyAllocation",
    "TEMPLATES",
    "TrustService",
    "VersionDiff",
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
    "make_advice_service",
    "make_allocation_service",
    "make_memory_service",
    "make_plaza_service",
    "make_strategy_control_service",
    "make_strategy_factory",
    "make_strategy_service",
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
