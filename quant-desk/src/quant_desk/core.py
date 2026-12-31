"""内核门面：api 层访问私有模块的唯一入口。

S3（单仓私有 + 发布物剥离）要求 api 不直接依赖私有模块，否则内核无法整体替换为
独立进程。本模块只做转发，不含业务逻辑；后续批次会把这里的实现改为本地服务调用。

已收敛：
- B2-1（只读）：advice.review、monitor、risk.overview
- B2-2：advice、memory、runner
- B2-3：strategy、strategy.plaza、trading、risk、trust
- B3-2：无状态能力（sample_klines、explain_alert）支持 ``QD_CORE_MODE=http``
  改走 kkcore；其余符号仍为进程内实现，默认 inproc 行为不变
- B3-3：契约（DTO/常量/异常）迁到 public ``contracts``；私有实现只在 inproc
  模式导入，http 模式下客户端产物不需要任何 private 模块
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from .clients.llm import LlmClient
from .clients.market import MarketUnavailable
from .clients.risk_control import RiskControlService
from .clients.risk_gate import RiskGate
from .config import RiskConfig
from .contracts.advice import (
    Advice,
    AdviceCreate,
    AdviceDecide,
    AdviceOutcome,
    AdviceRevise,
    AdviceStateError,
    AdviceStats,
    Alert,
    AlertCreate,
    StrategySignal,
    StrategySignalCreate,
)
from .contracts.agent import ChatResponse, ToolCall
from .contracts.backtest import MARKET_SOURCE_OFFLINE, BacktestUnavailable
from .contracts.memory import Memory, MemoryCreate, MemoryUpdate
from .contracts.monitor import (
    TICK_INTERVAL_SECS,
    AlertTrigger,
    MarketSnapshot,
    QuoteData,
    RiskScoreCache,
    Rule,
)
from .contracts.risk import PositionRow
from .contracts.runner import LIVE_CHANNELS, RunInstance
from .contracts.strategy import (
    TEMPLATES,
    AssumptionsMissing,
    BacktestExplanation,
    ControlCommand,
    DecayMetric,
    DecayStatus,
    DraftClarifyError,
    DraftRequest,
    DraftResponse,
    DraftSavePayload,
    DraftSaveRequest,
    ItemRollbackResult,
    PlazaStrategy,
    SandboxCheckResult,
    Strategy,
    StrategyAllocation,
    StrategyBacktest,
    StrategyControlError,
    StrategyCreate,
    StrategyStateError,
    StrategyUpdate,
    StrategyVersion,
    VersionDiff,
)
from .contracts.trust import TrustStatus
from .core_transport import CoreRpcError as _CoreRpcError
from .core_transport import _jsonable
from .core_transport import call as _core_call
from .core_transport import core_mode as _core_mode
from .core_transport import open_handle as _core_open
from .core_transport import rpc as _core_rpc
from .trading import CONTRACT_GATE_ENFORCED, ChannelRegistry, get_registry

# 私有实现只在 inproc 模式导入：http 模式下客户端产物不含这些模块，
# 上面的 contracts / clients 已足够完成代理与请求校验。
if _core_mode() == "inproc":  # noqa: SIM102
    from .advice import AdviceService, AdviceStore, SettleTask
    from .advice.review import build_daily_review as _impl_daily_review
    from .advice.review import build_weekly_review as _impl_weekly_review
    from .agent import AgentService
    from .ai import AIEngine
    from .backtest.service import BacktestService
    from .memory import MemoryService, MemoryStore
    from .monitor import (
        MonitorEngine,
        MonitorService,
        RuleEngine,
        ensure_default_rules,
        sync_stop_loss_rules,
    )
    from .monitor.engine import is_trading_hours
    from .risk.overview import apply_quotes, build_risk_overview, normalize_positions
    from .risk.service import RiskService, row_from_dict
    from .runner import RunManager, RunStore
    from .strategy import (
        AllocationService,
        DecayService,
        StrategyControlService,
        StrategyService,
        StrategyStore,
    )
    from .strategy import (
        build_draft as _impl_build_draft,
    )
    from .strategy import (
        build_save_payload as _impl_build_save_payload,
    )
    from .strategy import (
        check_sandbox as _impl_check_sandbox,
    )
    from .strategy import (
        generate_from_template as _impl_generate_from_template,
    )
    from .strategy.plaza import PlazaService
    from .trust import TrustService

logger = logging.getLogger(__name__)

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


def check_sandbox(code: str) -> SandboxCheckResult:
    """沙箱校验；http 模式由 kkcore 执行（含 AST 检查与禁用符号清单）。"""
    if _core_mode() == "http":
        data = _core_call("/v1/strategy/sandbox", {"code": code})
        return SandboxCheckResult.model_validate(data)
    return _impl_check_sandbox(code)


def generate_from_template(template_name: str,
                           params: dict[str, Any] | None = None) -> tuple[str, str]:
    """按模板生成策略代码；http 模式由 kkcore 生成。返回 ``(code, explanation)``。"""
    if _core_mode() == "http":
        data = _core_call(
            "/v1/strategy/template",
            {"template": template_name, "params": params or {}},
        ) or {}
        return str(data.get("code") or ""), str(data.get("explanation") or "")
    return _impl_generate_from_template(template_name, params)


def build_draft(req: DraftRequest) -> DraftResponse:
    """把自然语言转成策略草稿；http 模式由 kkcore 解析。"""
    if _core_mode() == "http":
        data = _core_call("/v1/strategy/draft", req.model_dump(mode="json"))
        return DraftResponse.model_validate(data)
    return _impl_build_draft(req)


def build_save_payload(req: DraftSaveRequest) -> DraftSavePayload:
    """保存草稿前的两道闸门（沙箱 + 假设）；http 模式由 kkcore 判定。"""
    if _core_mode() == "http":
        data = _core_call("/v1/strategy/draft-save", req.model_dump(mode="json"))
        return DraftSavePayload.model_validate(data)
    return _impl_build_save_payload(req)


def build_daily_review(*, date: str, advices: list[Any],
                       outcomes: dict[str, Any] | None,
                       generated_at: str,
                       errors: list[str] | None = None) -> dict[str, Any]:
    """当日复盘卡；http 模式由 kkcore 生成（建议/结算都已在库侧）。"""
    if _core_mode() == "http":
        payload = {
            "date": date,
            "advices": [_jsonable(item) for item in advices],
            "outcomes": (None if outcomes is None
                         else {key: _jsonable(value) for key, value in outcomes.items()}),
            "generated_at": generated_at,
            "errors": list(errors or []),
        }
        return dict(_core_call("/v1/advice/review/daily", payload) or {})
    return _impl_daily_review(
        date=date, advices=advices, outcomes=outcomes,
        generated_at=generated_at, errors=errors)


def build_weekly_review(*, date_from: str, date_to: str, advices: list[Any],
                        outcomes: dict[str, Any] | None,
                        generated_at: str,
                        errors: list[str] | None = None) -> dict[str, Any]:
    """周报；http 模式由 kkcore 生成。"""
    if _core_mode() == "http":
        payload = {
            "date_from": date_from,
            "date_to": date_to,
            "advices": [_jsonable(item) for item in advices],
            "outcomes": (None if outcomes is None
                         else {key: _jsonable(value) for key, value in outcomes.items()}),
            "generated_at": generated_at,
            "errors": list(errors or []),
        }
        return dict(_core_call("/v1/advice/review/weekly", payload) or {})
    return _impl_weekly_review(
        date_from=date_from, date_to=date_to, advices=advices,
        outcomes=outcomes, generated_at=generated_at, errors=errors)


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


def _decay_status(data: Any) -> DecayStatus:
    payload = dict(data or {})
    metrics = [DecayMetric(**dict(item)) for item in payload.pop("metrics", None) or []]
    return DecayStatus(metrics=metrics, **payload)


class _RemoteDecayService(_RemoteService):
    """decay 服务的句柄代理（仅 http 模式）：衰减判定在内核，阈值不随客户端分发。"""

    handle = "decay"

    async def evaluate(self, strategy_id: str) -> DecayStatus:
        return _decay_status(await self._call("evaluate", strategy_id))

    async def apply_action(self, status: DecayStatus) -> str:
        return str(await self._call("apply_action", status) or "")


def make_decay_service(advice: Any, strategy: Any) -> Any:
    """衰减服务：http 模式由 kkcore 评估，inproc 行为不变。"""
    if _core_mode() == "http":
        return _RemoteDecayService()
    return DecayService(advice, strategy)


class _RemoteSettleTask:
    """T+N 结算的客户端编排：状态与落库在内核，取价（行情 I/O）留在客户端。"""

    def __init__(self, service: Any, price_fetcher: Any) -> None:
        self.service = service
        self.price_fetcher = price_fetcher

    async def run(self, horizon_days: int = 5) -> list[AdviceOutcome]:
        return await self._settle("executed", horizon_days)

    async def run_rejected(self, horizon_days: int = 5) -> list[AdviceOutcome]:
        return await self._settle("rejected", horizon_days)

    async def _settle(self, status: str, horizon_days: int) -> list[AdviceOutcome]:
        advices = await self.service.list(status=status)
        existing = {item.advice_id for item in await self.service.list_outcomes()}
        today = datetime.now().date()
        results: list[AdviceOutcome] = []
        for advice in advices:
            if advice.id in existing:
                continue
            created = datetime.fromisoformat(advice.created_at).date()
            settle_date = created + timedelta(days=horizon_days)
            if settle_date >= today:
                continue
            try:
                price = await self.price_fetcher(
                    advice.symbol, advice.market, settle_date)
            except Exception as exc:  # noqa: BLE001
                logger.warning("获取 %s 结算价失败：%s", advice.symbol, exc)
                continue
            if price is None or price <= 0:
                continue
            try:
                results.append(await self.service.settle(
                    advice.id, horizon_days, price))
            except Exception as exc:  # noqa: BLE001
                logger.warning("结算建议 %s 失败：%s", advice.id, exc)
        return results


def make_settle_task(service: Any, price_fetcher: Any) -> Any:
    """结算任务：http 模式用代理编排，inproc 仍用原 ``SettleTask``。"""
    if _core_mode() == "http":
        return _RemoteSettleTask(service, price_fetcher)
    return SettleTask(service, price_fetcher)


class _RemoteMonitorService(_RemoteService):
    """monitor 的句柄代理（仅 http 模式）。

    引擎面契约：规则台账（规则文件、防骚扰冷却/每日上限）与巡检评估归 kkcore；
    行情采集、AI 风险分、事件推送留在这里——它们依赖行情客户端与 WebSocket hub，
    内核不能反连客户端。
    """

    handle = "monitor"

    def __init__(self) -> None:
        super().__init__()
        self.event_pusher: Any = None
        self.tick_interval = TICK_INTERVAL_SECS
        self._collector: Any = None
        self._risk_provider: Any = None
        self._risks = RiskScoreCache()
        self._task: asyncio.Task | None = None

    # --- 客户端接线 ---------------------------------------------------------

    def set_collector(self, collector: Any) -> None:
        self._collector = collector

    def set_risk_provider(self, provider: Any) -> None:
        self._risk_provider = provider

    def set_event_pusher(self, pusher: Any) -> None:
        self.event_pusher = pusher

    async def collect_snapshot(self) -> MarketSnapshot:
        """采集一次快照；失败按「行情/受控端都不在线」处理，与 inproc 口径一致。"""
        if self._collector is None:
            return MarketSnapshot()
        try:
            return await self._collector()
        except Exception as exc:
            logger.warning("采集行情快照失败：%s", exc)
            return MarketSnapshot(market_online=False, trader_online=False)

    async def tick(self) -> list[AlertTrigger]:
        """一轮完整巡检：采集 → AI 风险分 → 交给内核评估落库 → 推送。"""
        snap = await self.collect_snapshot()
        if snap.quotes:
            snap.ai_risks = await self._risks.refresh(
                self._risk_provider, list(snap.quotes.keys()))
        return await self._evaluate_and_push(snap)

    async def _evaluate_and_push(
        self, snap: MarketSnapshot, types: tuple[str, ...] | None = None
    ) -> list[AlertTrigger]:
        rows = await self._call("evaluate", snap, types=types) or []
        triggers: list[AlertTrigger] = []
        for row in rows:
            trigger = AlertTrigger(
                rule_id=str(row.get("rule_id") or ""),
                symbol=str(row.get("symbol") or ""),
                level=str(row.get("level") or ""),
                message=str(row.get("message") or ""),
                trigger_value=str(row.get("trigger_value") or ""),
                channels=list(row.get("channels") or []),
            )
            triggers.append(trigger)
            self._push(row)
        return triggers

    def _push(self, row: dict[str, Any]) -> None:
        if self.event_pusher is None:
            return
        try:
            self.event_pusher({
                "type": "alert", "level": row.get("level"),
                "rule_id": row.get("rule_id"), "symbol": row.get("symbol"),
                "message": row.get("message"), "alert_id": row.get("alert_id"),
                "triggered_at": row.get("triggered_at"),
            })
        except Exception as exc:
            logger.debug("告警推送失败：%s", exc)

    async def start(self) -> None:
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._run_loop())
        logger.info("巡检引擎已启动（内核远端），间隔 %ss", self.tick_interval)

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _run_loop(self) -> None:
        while True:
            try:
                await asyncio.sleep(self.tick_interval)
                if is_trading_hours():
                    triggers = await self.tick()
                    if triggers:
                        logger.info("巡检触发 %d 条告警", len(triggers))
                else:
                    # 非交易时段只检查 system_degraded（拿不到本地规则就先都评估一遍，
                    # 规则不在本进程，按类型过滤在 kkcore 侧完成）
                    snap = await self.collect_snapshot()
                    await self._evaluate_and_push(snap, types=("system_degraded",))
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.exception("巡检循环异常：%s", exc)

    # --- 规则台账 -----------------------------------------------------------

    def list_rules(self) -> list[Rule]:
        return [Rule.model_validate(row) for row in self._sync("list_rules") or []]

    def get_rule(self, rule_id: str) -> Rule | None:
        row = self._sync("get_rule", rule_id)
        return Rule.model_validate(row) if row else None

    def add_rule(self, rule: Rule) -> Rule:
        return Rule.model_validate(self._sync("add_rule", rule))

    def remove_rule(self, rule_id: str) -> None:
        self._sync("remove_rule", rule_id)

    def stats(self, rule_id: str, symbol: str = "") -> dict[str, Any]:
        return dict(self._sync("stats", rule_id, symbol) or {})

    def reset_daily(self) -> None:
        self._sync("reset_daily")

    def sync_stop_loss(self, stop_losses: dict[str, float]) -> list[Rule]:
        rows = self._sync("sync_stop_loss", stop_losses) or []
        return [Rule.model_validate(row) for row in rows]

    def close(self) -> None:
        """规则文件与库都在 kkcore 侧，这里无需回收。"""


def make_monitor_service(advice: Any, rules_path: Path) -> Any:
    """返回巡检引擎（引擎面）。

    inproc 模式返回本进程的 ``MonitorService``（行为与拆分前一致）；http 模式返回
    句柄代理，规则与评估走 kkcore，采集与推送仍在本进程。
    """
    if _core_mode() == "http":
        return _RemoteMonitorService()
    return MonitorService(advice, rules_path)


class _RemoteRunStore:
    """运行台账的读代理（仅 http 模式）：接口与 ``RunStore`` 的读方法一致。"""

    def __init__(self, service: _RemoteRunService) -> None:
        self._service = service

    def get(self, run_id: str) -> RunInstance | None:
        row = self._service._sync("get", run_id)
        return RunInstance(**row) if row else None

    def list(self, *, owner_scope: str = "", owner_id: str = "",
             status: str = "") -> list[RunInstance]:
        rows = self._service._sync(
            "list", status=status, owner_scope=owner_scope,
            owner_id=owner_id) or []
        return [RunInstance(**row) for row in rows]

    def list_open_orders(self, run_id: str) -> list[dict[str, Any]]:
        return list(self._service._sync("list_open_orders", run_id) or [])

    def list_orders(self, run_ids: list[str], *,
                    since: str = "") -> list[dict[str, Any]]:
        return list(self._service._sync(
            "list_orders", list(run_ids), since=since) or [])

    def list_events(self, run_id: str, limit: int = 50,
                    kind: str = "") -> list[dict[str, Any]]:
        return list(self._service._sync(
            "list_events", run_id, limit=limit, kind=kind) or [])


class _RemoteRunService(_RemoteService):
    """run 的句柄代理（仅 http 模式）。

    引擎面契约：运行实例台账、tick 编排、策略实例与风控闸门归 kkcore；
    行情、通道、模拟盘账本、交易/风控规则留在这里——内核不能反连 api。
    内核把要做的 I/O 挂在作业上，本代理 ``pump`` 取走、执行完 ``resume`` 回填。
    """

    handle = "run"

    # 单个动作失败时的兜底返回值（跨进程只能把异常当数据回填）
    _FALLBACK = {
        "paper": {"cash": 0.0, "positions": {}},
        "paper_buy": {"ok": False, "reason": "模拟盘账本不可用"},
        "paper_sell": {"ok": False, "reason": "模拟盘账本不可用"},
        "paper_total": 0.0,
        "fee_profile": {},
        "estimate_fee": {"commission": 0.0, "stamp_duty": 0.0,
                         "transfer_fee": 0.0, "total": 0.0},
        "account": {"name": ""},
        "rule_config": {"present": False, "price_limit": False},
        # 交易规则读不到时 fail-closed：宁可拒单，不能绕过风控下单
        "rule_check": {"ok": False, "reason": "交易规则不可用"},
        "risk_rules": {"enabled": False, "rules": []},
        "catalog": [],
        "quotes": [],
    }

    def __init__(self, *, market: Any, paper_account: Any, paper_book: Any,
                 kktrade_trade: Any, trader: Any, registry: Any,
                 trading_rules: Any, risk_control: Any,
                 accounts: Any) -> None:
        super().__init__()
        self.market = market
        self.paper = paper_account
        self.paper_book = paper_book
        self.kktrade_trade = kktrade_trade
        self.fqgate_trade = kktrade_trade  # 兼容旧读取点
        self.trader = trader
        self.registry = registry
        self.trading_rules = trading_rules
        self.risk_control = risk_control
        self.accounts = accounts
        self._store = _RemoteRunStore(self)
        self._drivers: dict[str, asyncio.Task] = {}

    @property
    def store(self) -> _RemoteRunStore:
        return self._store

    # --- 生命周期 -----------------------------------------------------------

    async def start_run(self, *, strategy_id: str, mode: str,
                        channel: str = "", symbols: list[str],
                        capital: float = 100_000.0,
                        tick_interval: int = 60,
                        owner_scope: str = "GUEST",
                        owner_id: str = "",
                        account_slot: int = 0) -> RunInstance:
        data = await self._call(
            "start_run", strategy_id=strategy_id, mode=mode, channel=channel,
            symbols=symbols, capital=capital, tick_interval=tick_interval,
            owner_scope=owner_scope, owner_id=owner_id,
            account_slot=account_slot)
        run = RunInstance(**data)
        self._spawn_driver(run.id)
        return run

    async def stop_run(self, run_id: str) -> RunInstance:
        data = await self._call("stop_run", run_id)
        self._drop_driver(run_id)
        return RunInstance(**data)

    async def delete_run(self, run_id: str) -> None:
        await self._call("delete_run", run_id)
        self._drop_driver(run_id)

    async def recover(self) -> int:
        count = int(await self._call("recover") or 0)
        # 恢复出来的实例由本进程接上驱动，内核侧的 tick 循环才会被喂 I/O
        for row in await self._call("list", status="running") or []:
            self._spawn_driver(str((row or {}).get("id") or ""))
        return count

    async def channel_readiness(self, channel: str) -> dict[str, Any]:
        data = await self._call("channel_readiness", channel) or {}
        return dict(await self._drive_job(str(data.get("job") or "")) or {})

    # --- 作业 ---------------------------------------------------------------

    async def manual_tick(self, run_id: str) -> dict[str, Any]:
        data = await self._call("manual_tick", run_id)
        return await self._drive_job(str((data or {}).get("job") or "")) or {}

    async def reconcile_live(self, run_id: str) -> RunInstance | None:
        data = await self._call("reconcile_live", run_id) or {}
        job = str(data.get("job") or "")
        if not job:
            return RunInstance(**data["result"]) if data.get("result") else None
        row = await self._drive_job(job)
        return RunInstance(**row) if row else None

    async def live_force_exit(self, run_id: str, symbol: str, qty: int,
                              price: float, *, reason: str) -> dict[str, Any]:
        data = await self._call("live_force_exit", run_id, symbol, qty,
                                price, reason=reason)
        return await self._drive_job(str((data or {}).get("job") or "")) or {}

    async def _drive_job(self, job_id: str) -> Any:
        if not job_id:
            return None
        return await self._drive(job_id)

    def _spawn_driver(self, run_id: str) -> None:
        if not run_id:
            return
        task = self._drivers.get(run_id)
        if task is not None and not task.done():
            return
        self._drivers[run_id] = asyncio.create_task(self._drive(run_id))

    def _drop_driver(self, run_id: str) -> None:
        task = self._drivers.pop(run_id, None)
        if task is not None and not task.done():
            task.cancel()

    async def _drive(self, job_id: str) -> Any:
        """驱动一个内核作业：取动作 → 本地执行 → 回填，直到作业结束。"""
        try:
            while True:
                msg = await self._call("pump", job_id) or {}
                kind = str(msg.get("kind") or "")
                if kind == "op":
                    reply = await self._op(
                        str(msg.get("op") or ""), dict(msg.get("payload") or {}))
                    if not await self._call("resume", job_id, reply):
                        return None
                elif kind == "done":
                    return msg.get("result")
                else:
                    await asyncio.sleep(float(msg.get("retry") or 0.2))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 驱动中断只影响本实例
            logger.warning("运行引擎驱动中断（%s）：%s", job_id, exc)
            return None
        finally:
            self._drivers.pop(job_id, None)

    # --- 客户端 I/O 动作 -----------------------------------------------------

    async def _op(self, op: str, payload: dict[str, Any]) -> Any:
        handler = getattr(self, f"_op_{op}", None)
        if handler is None:
            raise _CoreRpcError("UnknownRunOp", f"未知的运行引擎 I/O 动作：{op}")
        try:
            return await handler(payload)
        except Exception as exc:  # noqa: BLE001 - 异常只能当数据回填给内核
            logger.warning("运行引擎 I/O 动作 %s 失败：%s", op, exc)
            return self._FALLBACK.get(op, {})

    async def _op_klines(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            source, bars = await self.market.klines(
                payload["market"], payload["code"],
                count=int(payload.get("count") or 0),
                interval=str(payload.get("interval") or "day"))
        except MarketUnavailable as exc:
            return {"unavailable": True, "error": str(exc)}
        return {"source": source, "bars": list(bars or [])}

    async def _op_catalog(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        return list(await self.market.catalog_cn(
            max_items=int(payload.get("max_items") or 6000)) or [])

    async def _op_quotes(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        return list(await self.market.quote_snapshots(
            list(payload.get("symbols") or [])) or [])

    async def _op_probe(self, payload: dict[str, Any]) -> dict[str, Any]:
        entry = self.registry.get(payload["channel"])
        if entry is None:
            return {"registered": False}
        result = await entry.probe()
        return {
            "registered": True,
            "status": str(getattr(result, "status", "") or ""),
            "live_allowed": bool(getattr(result, "live_allowed", False)),
            "block_reason": str(getattr(result, "block_reason", "") or ""),
        }

    async def _op_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self.kktrade_trade.summary()
        return {
            "ok": bool(getattr(result, "ok", False)),
            "data": dict(result.data) if isinstance(getattr(result, "data", None), dict) else {},
            "message": str(getattr(result, "message", "") or ""),
        }

    async def _op_balance(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self.trader.balance()
        return {
            "ok": bool(getattr(result, "ok", False)),
            "data": dict(result.data) if isinstance(getattr(result, "data", None), dict) else {},
            "message": str(getattr(result, "message", "") or ""),
        }

    async def _op_submit(self, payload: dict[str, Any]) -> dict[str, Any]:
        channel = str(payload["channel"])
        client = self.kktrade_trade if channel == "kktrade" else self.trader
        kwargs = dict(stock_no=payload["code"], amount=int(payload["qty"]),
                      price=round(float(payload["price"]), 2),
                      order_type="LIMIT",
                      client_order_id=str(payload.get("client_order_id") or ""))
        result = (await client.buy(**kwargs) if payload["side"] == "buy"
                  else await client.sell(**kwargs))
        return {
            "ok": bool(getattr(result, "ok", False)),
            "error": str(getattr(result, "error", "") or ""),
            "message": str(getattr(result, "message", "") or ""),
            "entrustNo": _entrust_no(result),
        }

    async def _op_orders(self, payload: dict[str, Any]) -> dict[str, Any]:
        channel = str(payload["channel"])
        client = self.kktrade_trade if channel == "kktrade" else self.trader
        result = (await client.orders_filled()
                  if payload.get("kind") == "filled"
                  else await client.orders_active())
        return {
            "ok": bool(getattr(result, "ok", False)),
            "rows": list(_collect_dicts(
                result.data if getattr(result, "ok", False) else None)),
        }

    async def _op_paper(self, payload: dict[str, Any]) -> dict[str, Any]:
        acct = self._paper_for(payload.get("run") or {})
        return {
            "cash": float(acct.cash),
            "positions": {
                str(symbol): {
                    "qty": int(pos.qty),
                    "available_qty": int(pos.available_qty),
                    "avg_cost": float(pos.avg_cost or 0.0),
                    "highest_price": float(pos.highest_price or 0.0),
                    "opened_at": str(pos.opened_at or ""),
                }
                for symbol, pos in dict(acct.positions).items()
            },
        }

    async def _op_paper_buy(self, payload: dict[str, Any]) -> dict[str, Any]:
        run = payload.get("run") or {}
        acct = self._paper_for(run)
        result = acct.buy(str(payload["symbol"]), int(payload["qty"]),
                          float(payload["price"]),
                          fee_profile=self._fee_profile_for(run))
        return _fee_fields(result)

    async def _op_paper_sell(self, payload: dict[str, Any]) -> dict[str, Any]:
        run = payload.get("run") or {}
        acct = self._paper_for(run)
        result = acct.sell(str(payload["symbol"]), int(payload["qty"]),
                           float(payload["price"]),
                           fee_profile=self._fee_profile_for(run))
        return _fee_fields(result)

    async def _op_paper_total(self, payload: dict[str, Any]) -> float:
        acct = self._paper_for(payload.get("run") or {})
        return float(acct.total_asset(dict(payload.get("prices") or {})))

    async def _op_fee_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        profile = self._fee_profile_for(payload.get("run") or {})
        return dict(profile.to_dict())

    async def _op_estimate_fee(self, payload: dict[str, Any]) -> dict[str, Any]:
        fee = self._fee_profile_for(payload.get("run") or {}).compute(
            float(payload.get("amount") or 0.0),
            str(payload.get("side") or "buy"))
        return {"commission": fee.commission, "stamp_duty": fee.stamp_duty,
                "transfer_fee": fee.transfer_fee, "total": fee.total}

    async def _op_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        slot = int((payload.get("run") or {}).get("account_slot") or 0)
        if slot <= 0 or self.accounts is None:
            return {"name": ""}
        account = self.accounts.get(slot)
        return {"name": str(getattr(account, "name", "") or "")}

    async def _op_rule_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        rules = self.trading_rules
        return {
            "present": rules is not None,
            "price_limit": bool(getattr(rules, "enable_price_limit", False)),
        }

    async def _op_rule_check(self, payload: dict[str, Any]) -> dict[str, Any]:
        rules = self.trading_rules
        if rules is None:
            return {"ok": True, "reason": ""}
        bar = payload.get("bar") or None
        name = str(payload.get("name") or "")
        if payload.get("side") == "buy":
            result = rules.can_buy(str(payload["code"]), float(payload["price"]),
                                   int(payload["qty"]), bar=bar, name=name)
        else:
            result = rules.can_sell(
                str(payload["code"]), float(payload["price"]),
                int(payload["qty"]),
                position={"available_qty": int(payload.get("available") or 0)},
                bar=bar, name=name)
        return {"ok": bool(result.ok), "reason": str(result.reason or "")}

    async def _op_risk_rules(self, payload: dict[str, Any]) -> dict[str, Any]:
        service = self.risk_control
        if service is None or not getattr(service, "enabled", False):
            return {"enabled": False, "rules": []}
        rules = await service.ensure_rules()
        rows: list[dict[str, Any]] = []
        for rule in rules:
            if not rule.get("enabled", True):
                continue
            rows.append({
                "type": str(rule.get("type") or ""),
                "enabled": True,
                "params": dict(rule.get("params") or {}),
                "priority": int(rule.get("priority", 50) or 50),
                "scope": str(rule.get("scope") or ""),
            })
        return {"enabled": True, "rules": rows}

    async def _op_sleep(self, payload: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(float(payload.get("secs") or 0.0))
        return {"ok": True}

    # --- 模拟盘归属与费率（与 RunManager 同口径）-----------------------------

    def _paper_for(self, run: dict[str, Any]):
        from .paper_trading import owner_key_for

        scope = str(run.get("owner_scope") or "GUEST")
        owner_id = str(run.get("owner_id") or "")
        if self.paper_book is None or owner_key_for(scope, owner_id) == "GUEST":
            return self.paper
        return self.paper_book.get(scope, owner_id)

    def _account_for(self, run: dict[str, Any]):
        slot = int(run.get("account_slot") or 0)
        if slot <= 0 or self.accounts is None:
            return None
        try:
            return self.accounts.get(slot)
        except Exception:  # noqa: BLE001 - 账户读取失败不阻断交易
            return None

    def _fee_profile_for(self, run: dict[str, Any]):
        account = self._account_for(run)
        if account is not None and hasattr(account, "fee_profile"):
            return account.fee_profile()
        return self._paper_for(run).fee_profile()

    def shutdown(self) -> None:
        for run_id in list(self._drivers):
            self._drop_driver(run_id)
        try:
            self._sync("shutdown")
        except Exception as exc:  # noqa: BLE001 - 内核已断开时不必再喊停
            logger.debug("内核运行引擎关闭失败：%s", exc)


def _collect_dicts(node: Any):
    """递归收集响应里的字典行（各通道回报结构不统一）。"""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _collect_dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from _collect_dicts(value)


def _entrust_no(result: Any) -> str:
    for row in _collect_dicts(getattr(result, "data", None)):
        for key in ("entrustNo", "entrust_no", "委托编号", "orderId",
                    "order_id", "entrustId"):
            value = row.get(key)
            if value:
                return str(value)
    return ""


def _fee_fields(result: dict[str, Any]) -> dict[str, Any]:
    return {key: result.get(key) for key in
            ("ok", "reason", "value", "commission", "stamp_duty",
             "transfer_fee", "total_fee")}


def make_run_service(db_path: Path, **deps: Any) -> tuple[Any, Any]:
    """返回 ``(运行引擎, 台账)``。

    inproc 模式返回本进程的 ``RunManager``/``RunStore``（行为与拆分前一致）；
    http 模式返回句柄代理：台账与 tick 编排在 kkcore，行情/通道/模拟盘留在本进程。
    http 模式下第二个返回值是只读台账代理，端点与风控读取口径不变。
    """
    if _core_mode() == "http":
        service = _RemoteRunService(
            market=deps.get("market"),
            paper_account=deps.get("paper_account"),
            paper_book=deps.get("paper_book"),
            kktrade_trade=deps.get("kktrade_trade") or deps.get("fqgate_trade"),
            trader=deps.get("trader"),
            registry=deps.get("registry"),
            trading_rules=deps.get("trading_rules"),
            risk_control=deps.get("risk_control"),
            accounts=deps.get("accounts"))
        return service, service.store
    store = RunStore(db_path)
    manager = RunManager(store=store, **deps)
    return manager, store


class _RemoteAgentService(_RemoteService):
    """agent 的句柄代理（仅 http 模式）。

    引擎面契约：对话编排（技能路由 / ReAct 循环 / 建议卡片组装）与建议落库在 kkcore；
    行情、受控端查询、风控核对、回测、模型调用留在这里——内核不能反连 api。
    内核把要做的 I/O 挂在作业上，本代理 ``pump`` 取走、执行完 ``resume`` 回填。
    """

    handle = "agent"

    # 单个动作失败时的兜底形状（跨进程只能把异常当数据回填）
    _FALLBACK = {
        "quote": {},
        "klines": {},
        "gate_health": {"online": False},
        "trader": {},
        "risk_check": {},
        "backtest": {"ok": False},
        "llm_ready": {"ready": False},
        "llm_chat": {"ok": False},
    }

    def __init__(self, *, market: Any, trader: Any, risk: Any, llm: Any) -> None:
        super().__init__()
        self.market = market
        self.trader = trader
        self.risk = risk
        self.llm = llm

    # --- 对话 ---------------------------------------------------------------

    async def chat(self, message: str) -> ChatResponse:
        return await self._chat_result(await self._call("chat", message))

    async def chat_guest(self, message: str) -> ChatResponse:
        return await self._chat_result(await self._call("chat_guest", message))

    async def _chat_result(self, data: Any) -> ChatResponse:
        job = str((data or {}).get("job") or "")
        row = await self._drive(job) or {}
        return ChatResponse(
            reply=str(row.get("reply") or ""),
            tool_calls=[
                ToolCall(name=str(item.get("name") or ""),
                         args=dict(item.get("args") or {}),
                         result=str(item.get("result") or ""),
                         ok=bool(item.get("ok")),
                         duration_ms=int(item.get("duration_ms") or 0),
                         evidence=dict(item.get("evidence") or {}))
                for item in row.get("tool_calls") or []
            ],
            advice_card=row.get("advice_card"),
        )

    async def _drive(self, job_id: str) -> Any:
        """驱动一个对话作业：取动作 → 本地执行 → 回填，直到作业结束。"""
        if not job_id:
            return None
        while True:
            msg = await self._call("pump", job_id) or {}
            kind = str(msg.get("kind") or "")
            if kind == "op":
                reply = await self._op(
                    str(msg.get("op") or ""), dict(msg.get("payload") or {}))
                if not await self._call("resume", job_id, reply):
                    return None
            elif kind == "done":
                return msg.get("result")
            else:
                await asyncio.sleep(float(msg.get("retry") or 0.2))

    # --- 客户端 I/O 动作 -----------------------------------------------------

    async def _op(self, op: str, payload: dict[str, Any]) -> Any:
        handler = getattr(self, f"_op_{op}", None)
        if handler is None:
            return {"error": f"未知的 Agent I/O 动作：{op}"}
        try:
            return await handler(payload)
        except Exception as exc:  # noqa: BLE001 - 异常只能当数据回填给内核
            logger.warning("Agent I/O 动作 %s 失败：%s", op, exc)
            fallback = dict(self._FALLBACK.get(op) or {})
            fallback["error"] = str(exc)
            return fallback

    async def _op_quote(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            source, data = await self.market.quote(list(payload.get("securities") or []))
        except MarketUnavailable as exc:
            return {"unavailable": True, "error": str(exc)}
        return {"source": source, "data": data}

    async def _op_klines(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            source, bars = await self.market.klines(
                str(payload["market"]), str(payload["code"]),
                count=int(payload.get("count") or 0))
        except MarketUnavailable as exc:
            return {"unavailable": True, "error": str(exc)}
        return {"source": source, "bars": list(bars or [])}

    async def _op_gate_health(self, payload: dict[str, Any]) -> dict[str, Any]:
        gate = getattr(self.market, "kkdate", None) or getattr(self.market, "fqgate", None)
        if gate is None:
            return {"online": False, "error": "行情网关客户端未注入"}
        try:
            await gate.health()
        except Exception as exc:  # 防御：探测本身异常也按离线处理，但要带上原因
            return {"online": False, "error": str(exc)}
        return {"online": True, "error": ""}

    async def _op_trader(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = await getattr(self.trader, str(payload["kind"]))()
        if isinstance(result, dict):
            return {"raw": result}
        return {"ok": bool(getattr(result, "ok", False)),
                "envelope": dict(getattr(result, "envelope", {}) or {})}

    async def _op_risk_check(self, payload: dict[str, Any]) -> dict[str, Any]:
        verdict = self.risk.check(
            side=str(payload["side"]), symbol=str(payload["symbol"]),
            amount=int(payload["amount"]), price=float(payload["price"]))
        return {"allowed": bool(getattr(verdict, "allowed", False)),
                "code": str(getattr(verdict, "code", "") or ""),
                "reason": str(getattr(verdict, "reason", "") or "")}

    async def _op_backtest(self, payload: dict[str, Any]) -> dict[str, Any]:
        # 行情在客户端、撮合在内核：先按 payload 取 K 线，再交给回测句柄算
        _source, bars = await self.market.klines(
            "USHA", str(payload["code"]), count=int(payload.get("count") or 250))
        result = await make_backtest_service().run(
            bars, strategy=str(payload.get("strategy") or "sma_cross"), cash=100000)
        return {"ok": True, "result": result}

    async def _op_llm_ready(self, payload: dict[str, Any]) -> dict[str, Any]:
        return {"ready": bool(self.llm is not None and self.llm.is_ready())}

    async def _op_llm_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        completion = await self.llm.chat(
            list(payload.get("messages") or []), tools=payload.get("tools"))
        return {
            "ok": True,
            "content": completion.content,
            "finish_reason": completion.finish_reason,
            "usage": dict(completion.usage or {}),
            "tool_calls": [
                {"id": item.id, "name": item.name, "arguments": item.arguments}
                for item in completion.tool_calls
            ],
        }


def make_agent_service(*, market: Any = None, trader: Any = None,
                       advice: Any = None, backtest: Any = None,
                       risk: Any = None, strategy: Any = None,
                       llm: Any = None) -> Any:
    """返回 Agent 对话服务。

    inproc 返回本进程的 ``AgentService``（行为与拆分前一致）；
    http 模式返回句柄代理：对话编排与建议落库在 kkcore，I/O 留在本进程。
    """
    if _core_mode() == "http":
        return _RemoteAgentService(
            market=market, trader=trader, risk=risk, llm=llm)
    return AgentService(market=market, trader=trader, advice=advice,
                        backtest=backtest, risk=risk, strategy=strategy, llm=llm)


class _RemoteAIEngine(_RemoteService):
    """AI 推理引擎的句柄代理（仅 http 模式）。

    模型加载与预测缓存在 kkcore；K 线仍由本进程拉取，再送进内核做纯计算——
    内核不反连行情网关，与 inproc 走同一条「按 plan 取数 → predict_rows」路径。
    """

    handle = "ai"

    def __init__(self, *, market: Any) -> None:
        super().__init__()
        self.market = market
        # 模型是否启用是启动期的静态事实：问一次就够，巡检每 tick 都要判断
        self._risk_enabled: bool | None = None

    async def risk_enabled(self) -> bool:
        if self._risk_enabled is None:
            self._risk_enabled = bool(await self._call("risk_enabled"))
        return self._risk_enabled

    async def predict(self, market: str, code: str, *,
                      count: int | None = None, horizon: int | None = None,
                      base_pct: float = 100.0) -> dict[str, Any]:
        plan = dict(await self._call(
            "plan", count=count, horizon=horizon) or {})
        source, rows = await self.market.klines(
            market, code, count=int(plan.get("need") or 0), interval="day")
        return dict(await self._call(
            "predict_rows", list(rows), market, code, source=source,
            horizon=plan.get("horizon"), base_pct=base_pct) or {})


def make_ai_service(settings: Any, market: Any = None) -> Any:
    """返回 AI 推理引擎。

    inproc 返回本进程 ``AIEngine``（行为与拆分前一致）；
    http 模式返回句柄代理：模型与预测缓存在 kkcore，行情由本进程拉取。
    """
    if _core_mode() == "http":
        return _RemoteAIEngine(market=market)
    engine = AIEngine(settings.ai, market)
    if settings.ai.enabled:
        engine.load_default_model()
    else:
        logger.info("AI 推理已通过 QD_AI_ENABLED=false 关闭")
    return engine


class _RemoteRiskService(_RemoteService):
    """风险纯计算句柄代理（仅 http 模式）。

    持仓与行情快照都送进 kkcore，贴行情与三指标在同一侧一次算完——避免
    「集中度按甲快照、今日盈亏按乙快照」这类跨进程拼装误差。
    """

    handle = "risk"

    async def positions(self, payload: Any) -> list[PositionRow]:
        data = await self._call("positions", payload)
        return [row_from_dict(item) for item in data or []]

    async def overview(self, rows: list[PositionRow], quotes: Any = None, *,
                       source: str, quotes_online: bool,
                       quotes_error: str | None = None,
                       risk_summary: dict[str, Any] | None = None,
                       extras: dict[str, Any] | None = None,
                       now: Any = None) -> dict[str, Any]:
        result = await self._call(
            "overview", list(rows), list(quotes or []), source=source,
            quotes_online=quotes_online, quotes_error=quotes_error,
            risk_summary=risk_summary, extras=extras, now=now)
        return dict(result or {})

    async def evaluate_rule(self, rule: dict[str, Any], **params: Any) -> str:
        return str(await self._call("evaluate_rule", rule, **params) or "")

    async def merge_rules(self, raw: Any = None) -> list[dict[str, Any]]:
        """用户配置 → 合并后的规则清单（默认值/优先级/坏配置纠正在内核）。"""
        data = await self._call("merge_rules", list(raw or []))
        return [dict(item) for item in data or []]

    async def decide(self, rows: Any, rules: Any, *,
                     now: Any = None) -> list[dict[str, Any]]:
        """批量判定：每个持仓的首个命中规则与原因。"""
        data = await self._call("decide", list(rows), list(rules), now=now)
        return [dict(item) for item in data or []]


def make_risk_service() -> Any:
    """返回风险纯计算服务（持仓归一 / 三指标 / 平仓规则）。

    inproc 直接返回内核同一份 ``RiskService``（纯计算，无需代理）；
    http 模式返回句柄代理：计算发生在 kkcore，客户端只负责取持仓与行情。
    """
    if _core_mode() == "http":
        return _RemoteRiskService()
    return RiskService()


class _RemoteBacktestService(_RemoteService):
    """回测句柄代理（仅 http 模式）：K 线由客户端取，撮合与统计在 kkcore。

    自定义策略工厂不在此列——factory 是执行用户策略代码的闭包，跨界无法还原。
    """

    handle = "backtest"

    def __init__(self) -> None:
        super().__init__()
        # 策略清单是静态事实：问一次就够，端点每次校验不必都过一次网络
        self._strategies: list[str] | None = None

    async def _rpc(self, method: str, *args: Any, **kwargs: Any) -> Any:
        try:
            return await self._call(method, *args, **kwargs)
        except _CoreRpcError as exc:
            # 回测后端缺失（未装 backtrader/pandas）要还原成 501，不能落成 500
            if exc.type_name == "BacktestUnavailable":
                raise BacktestUnavailable(exc.message) from exc
            raise

    async def strategies(self) -> list[str]:
        if self._strategies is None:
            data = await self._rpc("strategies")
            self._strategies = [str(name) for name in data or []]
        return list(self._strategies)

    async def run(self, klines: Any, *, strategy: str = "sma_cross",
                  cash: float = 1_000_000.0, commission: float = 0.0003,
                  **params: Any) -> dict[str, Any]:
        return dict(await self._rpc(
            "run", list(klines), strategy=strategy, cash=cash,
            commission=commission, **params) or {})

    async def portfolio(self, klines_by_symbol: Any, weights: Any, *,
                        strategy: str = "sma_cross", cash: float = 1_000_000.0,
                        commission: float = 0.0003,
                        **params: Any) -> dict[str, Any]:
        return dict(await self._rpc(
            "portfolio", dict(klines_by_symbol), dict(weights), strategy=strategy,
            cash=cash, commission=commission, **params) or {})

    async def sweep(self, klines: Any, *, strategy: str = "sma_cross",
                    cash: float = 1_000_000.0, commission: float = 0.0003,
                    param_grid: dict[str, list[Any]] | None = None,
                    ) -> dict[str, Any]:
        data = await self._rpc(
            "sweep", list(klines), strategy=strategy, cash=cash,
            commission=commission, param_grid=param_grid)
        return dict(data or {})

    async def cost_drag(self, klines: Any, *, strategy: str = "sma_cross",
                        cash: float = 1_000_000.0, commission: float = 0.0003,
                        **params: Any) -> dict[str, Any]:
        return dict(await self._rpc(
            "cost_drag", list(klines), strategy=strategy, cash=cash,
            commission=commission, **params) or {})

    async def overfit(self, klines: Any, *, strategy: str = "sma_cross",
                      cash: float = 1_000_000.0, commission: float = 0.0003,
                      split_ratio: float = 0.7,
                      **params: Any) -> dict[str, Any]:
        return dict(await self._rpc(
            "overfit", list(klines), strategy=strategy, cash=cash,
            commission=commission, split_ratio=split_ratio, **params) or {})

    async def run_code(self, klines: Any, code: str, *,
                       strategy_name: str = "custom",
                       cash: float = 1_000_000.0, commission: float = 0.0003,
                       **params: Any) -> dict[str, Any]:
        """用户策略代码回测：源码送内核加载执行（与实盘运行同一执行方）。"""
        return dict(await self._rpc(
            "run_code", list(klines), code, strategy_name=strategy_name,
            cash=cash, commission=commission, **params) or {})

    async def cross_section(self, frames: Any, code: str, *,
                            strategy_name: str = "custom",
                            cash: float = 1_000_000.0,
                            commission: float = 0.0003,
                            **params: Any) -> dict[str, Any]:
        return dict(await self._rpc(
            "cross_section", dict(frames), code, strategy_name=strategy_name,
            cash=cash, commission=commission, **params) or {})


def make_backtest_service() -> Any:
    """返回回测服务（内置策略的撮合与绩效）。

    inproc 直接返回内核同一份 ``BacktestService``；
    http 模式返回句柄代理：计算发生在 kkcore，客户端只负责取 K 线。
    """
    if _core_mode() == "http":
        return _RemoteBacktestService()
    return BacktestService()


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
    "MonitorService",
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
    "ensure_default_rules",
    "explain_alert",
    "generate_from_template",
    "get_registry",
    "make_advice_service",
    "make_agent_service",
    "make_ai_service",
    "make_allocation_service",
    "make_backtest_service",
    "make_memory_service",
    "make_monitor_service",
    "make_plaza_service",
    "make_risk_service",
    "make_run_service",
    "make_strategy_control_service",
    "make_strategy_service",
    "make_trust_service",
    "normalize_positions",
    "sample_klines",
    "sync_stop_loss_rules",
]
