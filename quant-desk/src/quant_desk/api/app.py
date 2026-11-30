"""QuantDesk 后端：一个进程同时提供

1. 内嵌 mini-relay（``/api/trader-tunnel``）—— guling-trader 连进来
2. 工作台 REST/WS（``/api/*``）—— Vue3 前端的行情/交易/风控/回测接口
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import math
import os
import re
import time
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from datetime import date as _date
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from ..accounts import Account, AccountService, SwitchBlockedError
from ..advice import (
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
from ..advice.review import build_daily_review, build_weekly_review
from ..agent import AgentService
from ..agent.llm_client import LlmClient
from ..ai import AIEngine
from ..backtest import (
    MARKET_SOURCE_OFFLINE,
    STRATEGIES,
    BacktestUnavailable,
    detect_overfitting,
    run_backtest,
    run_backtest_with_factory,
    run_cross_section_backtest,
    run_param_sweep,
    run_portfolio_backtest,
    sample_klines,
)
from ..clients import (
    FQGateClient,
    FQGateTradeClient,
    FQGateUnavailable,
    MarketService,
    MarketUnavailable,
    TraderClient,
    new_client_order_id,
)
from ..clients.fqgate_trade import infer_market, security_from_order_row
from ..config import get_settings
from ..data import (
    DataRegistry, DataResolver, DataStore, DerivedCoverageError,
    attach_derived, probe_fqgate,
)
from ..data.bundle import build_bundle
from ..data.store import canonical_symbol
from ..data.derive import (
    LIMIT_RULE_VERSION,
    SecurityProfile,
    derive_adj_factors,
    derive_limit_pool,
    derive_profile,
)
from ..data.gate import check_manifest, gate_enabled
from ..data.importer import (
    FileImporter,
    FileImportError,
    supported_import_capabilities,
)
from ..data.manifest import ManifestError, normalize_manifest
from ..data.registry import PROBE_REUSE_SECS
from ..emergency import EmergencyCooldownError, EmergencyService
from ..llm_config import LlmConfigService
from ..local import sync_pull
from ..local.adopt import AdoptError, adopt_guest_data, preview_guest_data
from ..local.business_sync import BusinessSyncBridge
from ..local.confirm import ConfirmError, ConfirmGuard
from ..local.guest_profile import audit as write_audit
from ..local.ops import ops_report, purge_data_history, purge_synced
from ..local.order_gate import audit_actor, check_channel_order_access, check_order_source
from ..local.receipt import (
    ReceiptStore,
    build_receipt,
    find_in_rows,
    position_view,
    resolve_order_truth,
)
from ..local.scope import sanitize_owner_id, storage_scope
from ..local.settings_store import (
    SettingsValidationError,
    default_settings,
    mark_synced,
    read_cache,
    reset_settings,
    save_from_cloud,
    save_local,
    whitelist_keys,
)
from ..local.sync_outbox import EVENT_ORDER_CANCELLED, EVENT_ORDER_PLACED, SyncOutboxStore
from ..memory import MemoryCreate, MemoryService, MemoryStore, MemoryUpdate
from ..monitor import (
    MonitorEngine,
    Rule,
    RuleEngine,
    ensure_default_rules,
    explain_alert,
    sync_stop_loss_rules,
)
from ..paper_trading import PaperAccountBook, PaperTradingAccount
from ..relay import READONLY_METHODS, TraderHub, ws_router
from ..relay import local_fqgate as lf
from ..relay import local_trader as lt
from ..relay.hub import TraderOffline, TraderTimeout
from ..rewards import RewardError, RewardStore
from ..risk import RiskControlService, RiskGate
from ..risk.overview import PositionRow, apply_quotes, build_risk_overview, normalize_positions
from ..runner import LIVE_CHANNELS, RunManager, RunStore
from ..strategy import (
    TEMPLATES,
    AllocationService,
    AssumptionsMissing,
    ControlCommand,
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
from ..strategy.plaza import PlazaService
from ..strategy_risk import StrategyRiskConfig, StrategyRiskGate
from ..trading import CONTRACT_GATE_ENFORCED, ChannelRegistry, get_registry
from ..trading_calendar import sync_holidays
from ..trading_rules import TradingRules
from ..trust import TrustService

logger = logging.getLogger(__name__)


# --- 请求模型 ---------------------------------------------------------------

class QuoteRequest(BaseModel):
    securities: list[str] = Field(..., min_length=1, max_length=100)
    market_group: str = "cn"


class KlinesRequest(BaseModel):
    market: str = "USHA"
    code: str
    count: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    interval: str = "day"
    adjust: str = ""


class AIPredictRequest(BaseModel):
    market: str = "USHA"
    code: str
    count: int | None = None
    horizon: int | None = None
    # 该标的在无风险预警时的基准仓位（%），用于换算建议仓位
    base_pct: float = 100.0


class AIRiskScanRequest(BaseModel):
    """批量风险扫描：对一组标的（通常是持仓）取风险分 + 仓位建议。"""

    symbols: list[str] = Field(default_factory=list,
                               description="标的代码，如 USHA600000 或 600000")
    base_pct: float = 100.0
    max_symbols: int = 20


class StrategyControlRequest(BaseModel):
    """移动端/桌面代理的启停请求（路径 B）。"""

    action: Literal["start", "stop"]
    idempotency_key: str = Field(..., alias="idempotencyKey",
                                 min_length=1, max_length=128)
    source: str = Field("REMOTE_MOBILE", max_length=32)
    device_id: str | None = Field(None, alias="deviceId", max_length=128)


class RunCreateRequest(BaseModel):
    """启动策略运行实例（单机模式闭环：sim=模拟盘 / live=实盘通道）。"""

    strategyId: str = Field(..., min_length=1, max_length=64)
    mode: Literal["sim", "live"]
    channel: str = Field("", max_length=32)
    # 允许留空：策略自带标的优先；都没有则进入自动选股（开盘扫全A成交额前 50）
    symbols: list[str] = Field(default_factory=list, max_length=60)
    capital: float = Field(100_000.0, gt=0)
    tickInterval: int = Field(60, ge=15, le=3600)
    # 执行账户（本机 accounts 的 slot）：启动时就记在实例上，后面能回答
    # "这个策略跑在哪个账户、分配了多少钱"
    accountSlot: int | None = Field(None, ge=1)


class RewardRedeemRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=64)


class RiskControlUpdateRequest(BaseModel):
    enabled: bool | None = None
    # 实盘兜底强平独立开关：默认关闭，避免打开模拟盘风控就自动卖真实持仓。
    # 字段名跟随响应/前端 camelCase（此前写成 live_enabled，前端提交被静默忽略）。
    liveEnabled: bool | None = None
    rules: list[dict[str, Any]] | None = None


class TradingStatusRequest(BaseModel):
    market: str = "USHA"
    code: str


class DepthRequest(BaseModel):
    securities: list[Any] = Field(..., min_length=1)


class SecurityRequest(BaseModel):
    market: str = "USHA"
    code: str


class TradingDaysRequest(BaseModel):
    start_date: str
    end_date: str


class SearchSymbolsRequest(BaseModel):
    pattern: str
    need_market: str | None = None


class CompleteCodeRequest(BaseModel):
    code: str | None = None
    codes: list[str] | None = None


class CatalogPageRequest(BaseModel):
    limit: int = Field(50, gt=0)
    offset: int = Field(0, ge=0)


class LoginRequest(BaseModel):
    username: str
    password: str


class CachedLoginRequest(BaseModel):
    client_path: str


class QrPollRequest(BaseModel):
    flow_id: int


class OrderRequest(BaseModel):
    side: str = Field(..., pattern="^(buy|sell)$")
    stock_no: str
    amount: int = Field(..., gt=0)
    price: float | None = None
    order_type: str = "LIMIT"
    client_order_id: str | None = None
    device_id: str | None = None
    advice_id: str | None = Field(None, description="关联建议 id；下单成功后自动标记 executed")
    channel: str = Field("guling",
                         description="目标通道；默认 guling(relay) 保持既有行为。"
                                     "fqgate 只支持限价单、必须带 price，且必过契约校验")


class ChannelOrderRequest(BaseModel):
    """程序化（Java 自动信号）下单请求。没有 advice_id——见 /api/order/channel 说明。"""

    side: str = Field(..., pattern="^(buy|sell)$")
    stock_no: str
    amount: int = Field(..., gt=0)
    price: float | None = None
    order_type: str = "LIMIT"
    client_order_id: str | None = None
    device_id: str | None = None
    channel: str = Field("fqgate", description="目标通道协议；Phase D 仅支持 fqgate")
    strategy_id: str | None = Field(
        None, description="产生该信号的本机策略 id（补传门控用；不传则回执按仅本机处理）")


class CancelRequest(BaseModel):
    entrust_no: str
    client_order_id: str | None = None
    device_id: str | None = None
    channel: str = Field("guling", description="目标通道：默认 guling(relay)，保持既有行为不变")
    market: str | None = Field(None, description="fqgate 必带：XSHG / XSHE / XBSE")
    code: str | None = Field(None, description="fqgate 必带：6 位证券代码")


class QueryOrderRequest(BaseModel):
    client_order_id: str | None = None
    entrust_no: str | None = None
    device_id: str | None = None


class ConfirmExternalCancelRequest(BaseModel):
    confirmation_token: str
    entrust_no: str | None = None
    client_order_id: str | None = None
    device_id: str | None = None


class SwitchAccountRequest(BaseModel):
    slot: int = Field(..., ge=1)
    device_id: str | None = None


class BacktestRequest(BaseModel):
    market: str = "USHA"
    code: str
    strategy: str = "sma_cross"
    count: int = 500
    interval: str = "day"
    adjust: str = "forward"
    cash: float = 1_000_000.0
    commission: float = 0.0003
    params: dict[str, Any] = Field(default_factory=dict)


class PortfolioSymbol(BaseModel):
    market: str = "USHA"
    code: str
    weight: float = Field(..., gt=0)


class PortfolioBacktestRequest(BaseModel):
    symbols: list[PortfolioSymbol] = Field(..., min_length=1)
    strategy: str = "sma_cross"
    count: int = 500
    interval: str = "day"
    adjust: str = "forward"
    cash: float = 1_000_000.0
    commission: float = 0.0003
    params: dict[str, Any] = Field(default_factory=dict)


class StrategyGenerateRequest(BaseModel):
    """AI 生成策略入参（方案 4.5.1）。

    mode=template：用内置模板 + params 生成代码
    mode=free：直接使用传入的 code（通常由 Octop 生成）
    两种模式都会：沙箱校验 → 自动回测 → 保存。
    """
    mode: Literal["template", "free"] = "template"
    name: str = Field(..., min_length=1, max_length=100)
    description: str = ""
    template: str | None = Field(None, description="template 模式下的模板名")
    params: dict[str, Any] = Field(default_factory=dict)
    code: str | None = Field(None, description="free 模式下的策略代码")
    explanation: str = Field("", description="这条策略在赌什么")
    tags: list[str] = Field(default_factory=list)
    auto_backtest: bool = Field(True, description="是否自动跑回测")
    backtest_market: str = "USHA"
    backtest_code: str = "600000"
    backtest_count: int = 500
    source: Literal["octop", "web", "cli"] = "octop"


# --- 应用 -------------------------------------------------------------------

def _state(app: FastAPI, key: str) -> Any:
    return getattr(app.state, key)


def _data_gate_on(app: FastAPI) -> bool:
    """读门禁开关；未跑 lifespan 的测试/极早期请求按关闭处理，不抛 500。"""
    try:
        return gate_enabled(_state(app, "settings"))
    except AttributeError:
        return False


_TRUE_TOKENS = {"1", "true", "on", "yes", "y"}


def _truthy(value: Any, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return str(value).strip().lower() in _TRUE_TOKENS


def _apply_cached_switches(settings: Any, cache: dict[str, Any] | None) -> None:
    """把本机设置缓存里的数据层开关同步到进程配置。

    口径与 trade_config.json 的 allow_live 一致：**env 显式设置时 env 优先**，
    运维可用 ``QD_DATA_GATE=1`` 强行开启；否则以用户在设置页保存的值为准，
    因此关掉/打开门禁后当次请求就生效，重启后由 lifespan 回读恢复。
    """
    values = (cache or {}).get("settings") or {}
    data = getattr(settings, "data", None)
    if data is None or not isinstance(values, dict):
        return
    if os.environ.get("QD_DATA_GATE") is None:
        data.gate = _truthy(values.get("data.gate"), bool(getattr(data, "gate", False)))


def _probe_auto_enabled(settings: Any) -> bool:
    """启动预热探测开关：env 显式设置优先，否则读设置页保存的 data.probe.auto。"""
    env = os.environ.get("QD_DATA_PROBE_AUTO")
    if env is not None:
        return env not in ("0", "false", "False")
    try:
        cached = read_cache(Path(getattr(settings, "data_dir")) / "quant_desk.sqlite3")
    except Exception:  # noqa: BLE001 - 缓存读失败按默认开，不能让启动预热静默消失
        return True
    return _truthy((cached.get("settings") or {}).get("data.probe.auto"), True)


# 回测必需的组件。缺了不是"少个可选依赖"，是核心闭环断掉，health 要说清缺哪些。
_RUNTIME_DEPS = ("backtrader", "pandas")


def _runtime_info() -> dict[str, Any]:
    """当前解释器与回测组件状态。

    桌面壳用它在两处判事：
    1. 端口上那个实例是不是"该复用的那个"（python 路径对不上就说明跑的是回退解释器）；
    2. 回测组件在不在（缺了前端直接给「一键修复」，而不是等用户点回测才报错）。
    只查 spec 不 import，代价接近零；health 本身有 5 秒缓存。
    """
    import importlib.util  # noqa: PLC0415
    import sys  # noqa: PLC0415

    missing = [m for m in _RUNTIME_DEPS if importlib.util.find_spec(m) is None]
    return {
        "python": sys.executable,
        "python_version": f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        "backtest_ready": not missing,
        "missing": missing,
    }


def _enqueue_sync_order(
    app: FastAPI, *, owner: Any, client_order_id: str,
    symbol: str, side: str, qty: int, price: Any, channel: str,
    advice_id: str = "", state: str = "submitted_unconfirmed",
    source: str = "web", event_type: str = EVENT_ORDER_PLACED,
    strategy_id: str = "",
) -> None:
    """把已发出的单写入本地 outbox，联网后补传 Java 账本。

    fail-safe：入队失败只记 warning，绝不影响已成功的下单结果。归属值在此
    统一从对外 scope 转成存储值（GUEST/PERSON），与 advice 台账口径一致。

    ``strategy_id`` 是数据域归属键（v11）：补传前按策略的 storage_state 裁决
    能否上传。拿不到策略（程序化单没带、历史数据没有对应信号）就留空，
    这类回执只会留在本机，不会因为"不知道归属"而被上传。
    """
    try:
        # 账户归因：补传回执必须能回答"这笔属于哪个资金账户、模拟还是实盘"。
        # 桌面端本机下单走的是真实券商通道，账户性质固定 LIVE / 执行模式 BROKER；
        # 模拟盘（paper）不进 outbox，天然不会被标成实盘。
        acct = None
        try:
            acct = _state(app, "accounts").current
        except Exception:  # noqa: BLE001 - 账户读取失败不阻断入队
            acct = None
        _state(app, "sync_outbox").enqueue(
            client_order_id=client_order_id,
            payload={
                "symbol": symbol, "side": side, "qty": qty,
                "price": str(price) if price is not None else None,
                "channel": channel, "advice_id": advice_id,
                "state": state, "source": source,
                "placed_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                "account_no": getattr(acct, "account_no", "") or "",
                "account_slot": getattr(acct, "slot", None),
                "account_name": getattr(acct, "name", "") or "",
                "account_type": "LIVE",
                "exec_mode": "BROKER",
                "strategy_id": strategy_id or "",
            },
            event_type=event_type,
            channel=channel,
            owner_scope=storage_scope(getattr(owner, "owner_scope", None)),
            owner_id=sanitize_owner_id(getattr(owner, "owner_id", None)),
            strategy_id=strategy_id,
        )
    except Exception as exc:  # noqa: BLE001 - 账本同步不能影响下单主链路
        logger.warning("成交回执入 outbox 失败（%s）：%s", client_order_id, exc)


def _strategy_id_of_advice(app: FastAPI, advice_id: str) -> str:
    """按建议记录反查产生它的本机策略（strategy_signal.advice_id）。

    查不到就返回空串——补传门控会把空归属当成"仅本机"，宁可不上传，
    也不能因为归属不清把别的策略的成交写进云端账本。
    """
    aid = (advice_id or "").strip()
    if not aid:
        return ""
    try:
        import sqlite3  # noqa: PLC0415

        settings = _state(app, "settings")
        db = Path(getattr(settings, "data_dir", "")) / "quant_desk.sqlite3"
        conn = sqlite3.connect(str(db), timeout=5.0)
        try:
            row = conn.execute(
                "SELECT strategy_id FROM strategy_signal WHERE advice_id = ?"
                " ORDER BY created_at DESC LIMIT 1", (aid,)
            ).fetchone()
            return str(row[0] or "") if row else ""
        finally:
            conn.close()
    except Exception:  # noqa: BLE001 - 归属查询失败不能阻断下单/入队
        logger.debug("按 advice 反查策略失败（%s）", advice_id, exc_info=True)
        return ""


def _rows_of(data: Any) -> list[dict[str, Any]]:
    """把受控端/插件返回的持仓明细归一成「行列表」。

    各端字段层级不统一（``positions`` / ``rows`` / ``list`` / ``items`` / 直接数组），
    只挑第一个数组型字段，挑不到就当没数据——不猜、不拼。
    """
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if not isinstance(data, dict):
        return []
    for key in ("positions", "rows", "list", "items", "records", "data"):
        rows = data.get(key)
        if isinstance(rows, list):
            return [r for r in rows if isinstance(r, dict)]
    return []


def _norm_guling_position(row: dict[str, Any]) -> dict[str, Any]:
    """受控端持仓 → 与 FQGate 快照同名的只读行（前端两种通道共用一套展示）。

    字段全部「有则取、无则 None」：宁可显示"—（券商未提供）"，也不补 0。
    """
    def pick(*names: str) -> Any:
        for n in names:
            if row.get(n) is not None:
                return row.get(n)
        return None

    return {
        "symbol": pick("symbol", "stock_no", "stockNo", "code", "sec_code"),
        "name": pick("name", "stock_name", "stockName"),
        "qty": pick("quantity", "qty", "volume", "hold_qty", "holdQty"),
        "available": pick("available", "available_qty", "availableQty", "can_use_qty"),
        "avgCost": pick("avg_cost", "avgCost", "cost_price", "costPrice"),
        "marketValue": pick("market_value", "marketValue"),
        "pnl": pick("pnl", "profit", "unrealized_pnl", "unrealizedPnl"),
    }


def _read_client(app: FastAPI, channel: str | None) -> Any:
    """按通道解析**只读**客户端（资金 / 持仓 / 委托查询 / 回执对账）。

    ``fqgate`` → ``FQGateTradeClient``（已实现 TraderClient 兼容只读接口
    ``balance/position/orders_active/orders_filled/settlement/query_order``）；
    ``guling`` / ``relay`` / 空 → ``TraderClient``（relay 通道）。

    未知或尚未实现只读的通道直接 400：宁可报"这接口不支持该通道"，
    也不要拿 relay 的持仓去冒充 fqgate 的持仓。
    """
    code = (channel or "guling").strip().lower()
    if code == "fqgate":
        return _state(app, "fqgate_trade")
    if code in ("guling", "relay"):
        return _state(app, "trader")
    registry = getattr(app.state, "channel_registry", None)
    if registry is not None and registry.get(code) is not None:
        raise HTTPException(400, f"通道 {code} 暂未实现只读查询（资金/持仓/委托）")
    raise HTTPException(400, f"未知通道 {channel!r}")


# 全平取价时「最新价」可能出现的键（与 emergency._LAST_PRICE_KEYS 保持同口径）
_LAST_PRICE_KEYS = ("last", "price", "close", "最新价", "现价", "收盘价")

# 6 位 A 股代码（relay 侧的「证券代码」列按这个校验，避免把合同编号当代码）
_SIX_DIGITS = re.compile(r"\d{6}")


def _last_price_of(rows: list[dict[str, Any]], symbol: str) -> float | None:
    """从归一化行情行里取某标的的最新价；取不到返回 None（不猜）。"""
    want = (symbol or "").strip()
    for row in rows:
        sym = str(row.get("symbol") or row.get("code") or row.get("stock_no")
                  or row.get("代码") or "").strip()
        # 行情源可能给 USHA600000 / XSHG600000，只比 6 位代码
        if sym and len(sym) > 6 and not sym.isdigit():
            sym = sym[-6:]
        if sym != want:
            continue
        for key in _LAST_PRICE_KEYS:
            value = row.get(key)
            if value is None:
                continue
            try:
                price = float(value)
            except (TypeError, ValueError):
                continue
            if price > 0:
                return price
    return None


async def _quote_last_price(app: FastAPI, symbol: str) -> float | None:
    """全平取价：行情最新价。行情不可用/没有该标的时返回 None，由调用方拒发。"""
    market: MarketService = _state(app, "market")
    try:
        _src, data = await market.quote([symbol], "cn")
    except Exception as exc:  # noqa: BLE001 - 取价失败只导致该标的跳过，不中断全平
        logger.warning("全平取价失败（%s）：%s", symbol, exc)
        return None
    return _last_price_of(_quote_rows(data), symbol)


def _security_of_order(order: dict[str, Any]) -> dict[str, str] | None:
    """从委托行推 fqgate 撤单需要的 security{market,code}；推不出返回 None。

    插件行的字段口径**只认** ``fqgate_trade.security_from_order_row``（含
    ``stockCode`` / ``securityCode`` / 嵌套 ``security``）；relay 的 ``证券代码``
    作为兜底。推不出就返回 None，由调用方计入 ``no_security``，绝不按猜的代码发撤单。
    """
    sec = order.get("security")
    if isinstance(sec, dict) and sec.get("market") and sec.get("code"):
        return {"market": str(sec["market"]), "code": str(sec["code"])}
    found = security_from_order_row(order)
    if found:
        return found
    code = ""
    for key in ("证券代码", "合同编号"):
        value = order.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text and _SIX_DIGITS.fullmatch(text):
            code = text
            break
    if not code:
        return None
    market = infer_market(code)
    return {"market": market, "code": code} if market else None


# --- fqgate 实盘发包开关（运行时交易配置）-----------------------------------
# 存 settings.data_dir/trade_config.json。为什么不用 env：QD_FQGATE_TRADE_ALLOW_LIVE
# 对桌面终端用户不可达（要改环境变量），UI 开关写入文件、启动时恢复才能闭环。

TRADE_CONFIG_FILE = "trade_config.json"


def _trade_config_path(settings: Any) -> Path:
    return settings.data_dir / TRADE_CONFIG_FILE


def _load_trade_config(settings: Any) -> dict[str, Any]:
    try:
        return json.loads(_trade_config_path(settings).read_text(encoding="utf-8"))
    except Exception:   # noqa: BLE001  缺文件/坏文件都按默认（关）处理
        return {}


def _save_trade_config(settings: Any, data: dict[str, Any]) -> None:
    path = _trade_config_path(settings)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _channel_enablement(settings: Any, fqgate_trade: Any | None,
                        ch: dict[str, Any]) -> dict[str, Any]:
    """算一条通道「要真正启用还差什么」。

    只列**闸门性**前置（缺一项就不能安全启用），与建议性提示分开放：
    ``blockers`` 非空即 ``ready=False``；``warnings`` 只提示风险，不阻断。

    这么做是因为「通道状态」页以前只报 PreGate 与 ContractGate 两个字段，
    看不出令牌没配、allow_live 没开、或风控仍在 dry-run —— 那种"看起来全绿"最危险。
    """
    code = str((ch.get("spec") or {}).get("code") or "")
    pregate = ch.get("pregate") or {}
    blockers: list[str] = []
    # 与 blockers 一一对应的机器可读码。前端据此区分「硬阻塞」（连单都发不出去）
    # 与「预演态」（能启动、能下单但不发真实包），避免把 dry-run 通道一刀切禁用。
    codes: list[str] = []
    warnings: list[str] = []

    if code == "fqgate":
        token = str(getattr(getattr(settings, "api", None), "channel_token", "") or "").strip()
        if not token:
            # 只影响程序化入口；人工 /api/order 走 advice 门禁 + 登录态，不依赖该令牌
            blockers.append("QD_CHANNEL_TOKEN 未配置：程序化下单入口 /api/order/channel 会 fail-closed（503）；人工下单不受影响")
            codes.append("token_missing")
        cfg = getattr(fqgate_trade, "cfg", None)
        if cfg is not None and not bool(getattr(cfg, "allow_live", False)):
            blockers.append("QD_FQGATE_TRADE_ALLOW_LIVE=false：只预演不发包")
            codes.append("allow_live_off")
        if pregate.get("status") != "ready":
            reason = pregate.get("block_reason") or "PreGate 未就绪"
            blockers.append(f"PreGate 未就绪：{reason}")
            codes.append("pregate_blocked")
        if not ch.get("contract_gate_enforced"):
            warnings.append("ContractGate 尚未在该通道下单路径强制生效")
        if bool(getattr(getattr(settings, "risk", None), "dry_run", True)):
            warnings.append("QD_RISK_DRY_RUN=true：风控只判定不拦截")
    else:
        if pregate.get("status") != "ready":
            blockers.append(f"PreGate 未就绪：{pregate.get('block_reason') or '未知原因'}")
            codes.append("pregate_blocked")

    return {"ready": not blockers, "blockers": blockers,
            "blocker_codes": codes, "warnings": warnings}


async def _backtest_klines(app: FastAPI, market: str, code: str,
                           count: int, **kw: Any) -> tuple[str, list[dict[str, Any]]]:
    """回测取历史 K 线：本地仓优先，其次网关，全不可用退回随包样例。

    只给**回测/研究**用，不给 quote/depth/tick。返回值第一项是来源，
    ``local_store`` / ``local_store_fallback`` 表示用了本地缓存，
    ``offline_sample`` 必须一路带到接口返回与解释文案里
    （PA-02：可离线，但不许伪装成真实行情）。
    """
    adjust = str(kw.get("adjust") or "none")
    try:
        resolver: DataResolver = _state(app, "data_resolver")
        resolution = await resolver.resolve_bars(
            market, code, count=count, mode="backtest", adjust=adjust)
        return resolution.source, resolution.rows
    except MarketUnavailable as exc:
        logger.warning("行情不可用，回测改用内置样例日线（%s %s）：%s", market, code, exc)
        return MARKET_SOURCE_OFFLINE, sample_klines(market, code, count=count)


async def _strict_backtest_klines(app: FastAPI, market: str, code: str,
                                  count: int, *, interval: str = "day",
                                  adjust: str = "none") -> list[dict[str, Any]]:
    """回测「只能真数据」的取数：本地仓优先，网关兜底，不塞样例。

    分钟线暂不进本地仓（P3 再扩）；非日线仍直连网关。
    """
    resolver = getattr(app.state, "data_resolver", None)
    if interval == "day" and resolver is not None:
        resolution = await resolver.resolve_bars(
            market, code, count=count, mode="backtest", adjust=adjust)
        return resolution.rows
    _source, rows = await _state(app, "market").klines(
        market, code, count=count, interval=interval, adjust=adjust)
    return rows


def _cross_section_frames(app: FastAPI, manifest: dict[str, Any],
                          count: int, *, code: str = ""
                          ) -> tuple[dict[str, list[dict[str, Any]]], str]:
    """从本地仓拼横截面回测帧；返回 ``({symbol: bars}, adjust)``。

    只读本地仓，不逐标的打网关：横截面一次要几十只，走网关既慢又容易
    拿到不同时点的数据。``universe.symbols`` 为空时自动取本地已覆盖标的。
    """
    store = _state(app, "data_store")
    manifest = manifest or {}
    universe = manifest.get("universe") or {}
    wanted = [canonical_symbol(str(s)) for s in universe.get("symbols") or []]
    wanted = [s for s in dict.fromkeys(wanted) if s]
    limit = max(2, min(int(universe.get("limit") or 50), 50))
    required = list(manifest.get("required") or [])
    optional = list(manifest.get("optional") or [])

    def build(adjust: str) -> dict[str, list[dict[str, Any]]]:
        symbols = wanted[:limit] if wanted else [
            str(c["symbol"]) for c in store.coverage(adjust=adjust)
            if int(c.get("bars") or 0) >= 2][:limit]
        out: dict[str, list[dict[str, Any]]] = {}
        for symbol in symbols:
            rows = store.bars(symbol, count=count, adjust=adjust)
            if len(rows) < 2:
                continue
            bundle = attach_derived(
                build_bundle(manifest, rows, source="local_store"), store, symbol,
                required=required, optional=optional)
            out[symbol] = bundle.bars
        return out

    adjust = str(manifest.get("adjust") or "none")
    frames = build(adjust)
    # 现有回测默认前复权，本地同步也写 forward；契约写 none 但本地只有
    # forward 时，回退到 forward 再拼一次，避免「有数据却因口径名读不到」。
    if adjust == "none" and len(frames) < 2:
        forward = build("forward")
        if len(forward) > len(frames):
            frames, adjust = forward, "forward"
    return frames, adjust


def _require_confirm(app: FastAPI, nonce: str | None, pin: str | None) -> None:
    """确认动作的二次校验；失败按原因码返回，前端据此决定"重发 nonce"还是"提示输错"。"""
    try:
        _state(app, "confirm").verify(nonce, pin)
    except ConfirmError as exc:
        raise HTTPException(status_code=exc.status, detail=exc.to_detail()) from exc


class ConfirmPinSet(BaseModel):
    pin: str = Field(..., description="6 位数字 PIN")


@dataclass
class OwnerContext:
    owner_scope: str = "GUEST"
    owner_id: str = ""


def get_owner_context(request: Request) -> OwnerContext:
    """从请求 header 提取 owner 身份，用于「单机 / 账号」数据隔离。

    - ``X-Owner-Scope`` + ``X-Owner-Id``：在线模式（登录态）由客户端注入，值为
      ``ACCOUNT``；旧客户端仍可能发 ``PERSON``，两者都认
    - ``X-KK-Local-Token``：单机模式本地请求
    - 默认：单机模式（安全默认）

    对外值域 ``STANDALONE/ACCOUNT`` 在这里一次性映射成存储值
    ``GUEST/PERSON``，下游 190 处 SQL 字面量不用动（见 ``local/scope.py``）。
    """
    scope = request.headers.get("X-Owner-Scope", "")
    if scope:
        stored = storage_scope(scope)
        owner_id = sanitize_owner_id(request.headers.get("X-Owner-Id", ""))
        # 安全修复(P1)：fail-closed。声明了账号态（PERSON）却不带有效 owner_id 时，
        # 若放行会落成 PERSON/owner_id='' 行——_owner_clause 对空 id 的兼容口子会让
        # 该行对所有账号可见。宁可拒绝请求，也不制造无主行。
        if stored == "PERSON" and not owner_id:
            raise HTTPException(
                400, "账号态请求缺少有效的 X-Owner-Id（拒绝创建对所有账号可见的无主数据）")
        return OwnerContext(owner_scope=stored, owner_id=owner_id)
    if request.headers.get("X-KK-Local-Token"):
        return OwnerContext(owner_scope=storage_scope("STANDALONE"))
    return OwnerContext()


def require_run_owned(store: RunStore, run_id: str, owner: OwnerContext):
    """取运行实例并校验归属（运行实例的明细/停止/删除/手动触发都走它）。

    越权一律按 404 处理：既要挡住「拿别人的 run_id 停实例、看持仓」，
    又不能通过 403/404 的差异泄露这个实例是否存在。
    """
    run = store.get(run_id)
    if run is None:
        raise HTTPException(404, f"运行实例 {run_id} 不存在")
    if run.owner_scope != owner.owner_scope or (
            run.owner_scope == "PERSON" and run.owner_id != owner.owner_id):
        raise HTTPException(404, f"运行实例 {run_id} 不存在")
    return run


def _split_symbol(symbol: str) -> tuple[str, str] | None:
    """标的统一写法 → (market, code)。

    台账/行情里 symbol 可能是 ``USHA600000`` 也可能是纯数字 ``600000``，
    这里两种都认；认不出来返回 None（调用方跳过）。
    """
    s = (symbol or "").strip()
    if len(s) > 6 and s[:4] in ("USHA", "USZA", "USHB", "USZB"):
        return s[:4], s[4:]
    if s.isdigit() and len(s) == 6:
        # 6/9 开头沪市，5 开头沪市基金，0/3/4/8 深市/北交所
        return ("USHA" if s[0] in ("5", "6", "9") else "USZA"), s
    return None


def _bar_day(row: dict[str, Any]) -> str:
    return str(row.get("date") or row.get("day") or row.get("time") or "")[:10]


# T+N 结算任务的节奏：每 30 分钟扫一遍到期建议；5 个自然日对应台账上的 T+5 列。
# 取 250 根日线（约一年）只为了能按 settle_date 定位到「那一天」的收盘价。
_SETTLE_TICK_SECS = 1800
_SETTLE_HORIZON_DAYS = 5
_SETTLE_LOOKBACK_BARS = 250


async def _settle_price_from_market(market: MarketService, symbol: str,
                                    market_name: str,
                                    settle_date: _date) -> float | None:
    """T+N 结算价：``settle_date`` 当天（当天无 bar 则取其后的第一根）日线收盘价。

    为什么不取最新价：结算任务停摆几天后补结算时，用今天的价去结两周前的建议，
    等于把「当时的结论」按现在的行情记盈亏。行情不可用、或 ``settle_date`` 比
    取回的窗口还早（无法确认当日收盘）时返回 None，由 SettleTask 跳过并下次重试。
    """
    parts = _split_symbol(symbol)
    if parts is not None:
        market_code, code = parts
    else:
        code = (symbol or "").strip()
        market_code = (market_name or "").strip().upper()
        if not code or not market_code:
            return None
    try:
        _source, rows = await market.klines(
            market_code, code, count=_SETTLE_LOOKBACK_BARS, interval="day")
    except Exception as exc:  # noqa: BLE001 - 单个标的取价失败只跳过该条
        logger.info("结算取价失败（%s）：%s", symbol, exc)
        return None

    bars = sorted((r for r in rows if _bar_day(r)),
                  key=_bar_day)
    if not bars:
        return None
    target = settle_date.isoformat()
    if _bar_day(bars[0]) > target:
        # 建议比取回窗口还老：窗口里第一根 bar 已经不是结算日，账算不准就不算
        logger.info("结算取价跳过 %s：结算日 %s 早于行情窗口起点 %s",
                    symbol, target, _bar_day(bars[0]))
        return None
    for row in bars:
        if _bar_day(row) < target:
            continue
        for key in ("close", "收盘", "price", "c"):
            try:
                value = float(row.get(key) or 0)
            except (TypeError, ValueError):
                continue
            if value > 0:
                return value
        break
    return None


def _quote_rows(data: Any) -> list[dict[str, Any]]:
    """把行情返回归一化成 list[dict]（FQGate 与受控端兜底的形状不一致）。"""
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("quotes", "data", "items", "rows", "result", "list"):
            value = data.get(key)
            if isinstance(value, list):
                return [r for r in value if isinstance(r, dict)]
            if isinstance(value, dict) and value:
                return [
                    {"symbol": k, **v} if isinstance(v, dict) else {"symbol": k, "price": v}
                    for k, v in value.items()
                ]
        if any(k in data for k in ("price", "现价", "symbol", "code", "stock_no")):
            return [data]
        return [
            {"symbol": k, **v} if isinstance(v, dict) else {"symbol": k, "price": v}
            for k, v in data.items() if isinstance(v, (dict, int, float))
        ]
    return []


def _load_rules(engine: RuleEngine, path) -> None:
    import json
    from pathlib import Path
    p = Path(path)
    if not p.exists():
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        for item in data.get("rules", []):
            engine.add(Rule(**item))
    except Exception as exc:
        logger.warning("监控规则加载失败：%s", exc)


def _save_rules(engine: RuleEngine, path) -> None:
    import json
    from pathlib import Path
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"rules": [r.model_dump() for r in engine.get_all()]}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


async def _warm_market_route(market: MarketService) -> None:
    """启动时后台撞一次行情，把「当前不可用」的结论写进行情层的短期缓存。

    风控两个接口（overview/control）都要读行情：FQGate 没启动时一次调用要等受控端
    回「方法不支持」约 2 秒。预热一次后用户第一次刷新就走缓存，不再先空等。
    失败一律吞掉——预热不许影响启动。
    """
    try:
        await asyncio.wait_for(market.klines("USHA", "600519", count=1), timeout=15)
    except Exception:   # noqa: BLE001
        return


async def _warm_data_capabilities(registry: DataRegistry, client: FQGateClient) -> None:
    """启动时后台探一遍 FQGate 能力，让设置页首屏直接有结论。

    与行情预热同理：探测本身有 8 秒总预算，不能挡在 lifespan 里；失败吞掉，
    ``data_probe_run`` 里会留下逐项结果，用户点「重新探测」可再来一次。
    """
    try:
        results = await probe_fqgate(client)
        registry.save_results("fqgate", results)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - 探测故障不允许拖垮引擎
        logger.warning("数据能力预热探测失败：%s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    hub = TraderHub(
        call_timeout_secs=settings.relay.call_timeout_secs,
        pair_code_ttl_secs=settings.relay.pair_code_ttl_secs,
    )
    fqgate = FQGateClient(settings.fqgate.base_url, settings.fqgate.timeout_secs)
    risk = RiskGate(settings.risk, settings.data_dir / "risk_state.json")
    trader = TraderClient(hub, risk)
    market = MarketService(fqgate, trader)
    ai_engine = AIEngine(settings.ai, market)
    if settings.ai.enabled:
        ai_engine.load_default_model()
    else:
        logger.info("AI 推理已通过 QD_AI_ENABLED=false 关闭")
    advice_store = AdviceStore(settings.data_dir / "quant_desk.sqlite3")
    advice_service = AdviceService(advice_store)
    memory_store = MemoryStore(settings.data_dir / "quant_desk.sqlite3")
    memory_service = MemoryService(memory_store)
    trust_service = TrustService(settings.risk, advice_service, memory_service)
    strategy_store = StrategyStore(settings.data_dir / "quant_desk.sqlite3")
    strategy_service = StrategyService(strategy_store)
    strategy_control_service = StrategyControlService(strategy_store)
    decay_service = DecayService(advice_service, strategy_service)
    account_service = AccountService(settings.data_dir / "accounts.json")
    plaza_service = PlazaService(settings.data_dir / "quant_desk.sqlite3")
    # PA-02 本地库迁移：owner_scope 加列 + local_profile/sync_outbox/local_audit 三张新表
    from ..local.migration import run_migration
    run_migration(settings.data_dir / "quant_desk.sqlite3")
    # 数据能力层开关（data.gate / data.probe.auto）要跨重启生效：设置页把它们
    # 写进本机缓存，这里在建数据层之前回读一次（env 显式设置时 env 优先）。
    try:
        _apply_cached_switches(
            settings, read_cache(settings.data_dir / "quant_desk.sqlite3"))
    except Exception as exc:  # noqa: BLE001 - 缓存损坏只降级，不能拦住引擎启动
        logger.warning("读取本机设置缓存失败，数据层开关按默认值：%s", exc)
    # P0 数据能力层：能力矩阵要复用主库（v15 由上面的迁移建表）。
    # 只做注册与读取，探测在后台任务里跑（见 lifespan 末尾）。
    data_store = DataStore(settings.data_dir / "quant_desk.sqlite3")
    data_registry = DataRegistry(settings.data_dir / "quant_desk.sqlite3",
                                 store=data_store)
    # 数据层历史保留（表已建好后再清）：探测 30 天 / 质量事件 90 天，幂等。
    try:
        purged_history = purge_data_history(settings.data_dir / "quant_desk.sqlite3")
        if purged_history["probeRuns"] or purged_history["qualityEvents"]:
            logger.info("数据层历史清理：探测 %d 条 / 质量事件 %d 条",
                        purged_history["probeRuns"], purged_history["qualityEvents"])
    except Exception as exc:  # noqa: BLE001 - 清理失败不影响启动
        logger.warning("数据层历史清理失败：%s", exc)
    data_resolver = DataResolver(data_store, market)
    # P2b：CSV/Parquet 导入。文件解析在 to_thread 里跑，写库用导入锁串行。
    data_importer = FileImporter(data_store)
    # W2-3：确认动作的二次校验（PIN + 一次性 nonce），状态落在 data_dir/confirm.json
    confirm_guard = ConfirmGuard(settings.data_dir)
    # W2-4：下单时刻的仓位快照，回执用它算"持仓变化"
    receipt_store = ReceiptStore(settings.data_dir)
    # 双模式账本同步：本机下单事件入队，联网后补传 Java 账本（本组件只写不发）
    sync_outbox = SyncOutboxStore(settings.data_dir / "quant_desk.sqlite3")
    # 业务事件上云（P3）：建议等本机业务行的变更也进同一张 outbox。
    # 只推登录态（PERSON）行——单机/游客零出网；预警不进这条通道：预警是设备级
    # 提醒、本机权威，alert 表也没有归属列，推上去只会让云端存一堆分不清是谁的行。
    advice_store.on_change = BusinessSyncBridge(sync_outbox).emit_row
    allocation_service = AllocationService(settings.data_dir / "allocation.json")
    emergency_service = EmergencyService()
    trading_rules = TradingRules()
    paper_book = PaperAccountBook(settings.data_dir)
    paper_account = paper_book.default
    llm_service = LlmConfigService(settings.data_dir / "llm_config.json")
    # P0：把 LLM 客户端注入 Agent。LlmClient 持有 llm_service 的同一个 config 对象引用，
    # 因此用户在 /api/llm/config 热更新 Key/模型后，无需重启即刻生效；未配置时 is_ready()=False，
    # chat() 自动降级到关键词技能路由。
    agent_service = AgentService(
        market=market, trader=trader, advice=advice_service,
        backtest=None, risk=risk, strategy=strategy_service,
        llm=LlmClient(llm_service.get()))
    strategy_risk_gates: dict[str, StrategyRiskGate] = {}
    rule_engine = RuleEngine()
    _load_rules(rule_engine, settings.data_dir / "monitor_rules.json")
    # W4-2：通道掉线 / 额度耗尽两条 P0 开箱即用，写进规则文件供用户查看与改阈值
    if ensure_default_rules(rule_engine):
        _save_rules(rule_engine, settings.data_dir / "monitor_rules.json")

    async def _collect_snapshot():
        from ..monitor import MarketSnapshot, QuoteData
        snap = MarketSnapshot()
        snap.trader_online = hub.online
        # 单机模式不接实盘执行端：此时受控端离线属常态，不按 P0「通道掉线」告警。
        # 只有真正绑定过的实盘账户 / 有本地交易端 exe / 当前有会话，才期望它在线。
        # 注意不能用 account_service.list() 判空：新建账户默认 enabled、account_no
        # 为空，占位账户会让纯模拟的机器永久被判成"应该有受控端"。
        lt_status = lt.get_status()
        snap.trader_expected = bool(
            hub.sessions or account_service.has_live_account() or lt_status.exe_path)
        try:
            await fqgate.health()
            snap.market_online = True
        except Exception:
            snap.market_online = False
        snap.risk_used_pct = (
            risk.daily_used() / risk.cfg.daily_cap * 100
            if risk.cfg.daily_cap else 0.0)
        for st in ("accepted", "executed"):
            for a in await advice_service.list(status=st):
                if a.stop_loss:
                    snap.stop_losses[a.symbol] = a.stop_loss
        # W4-2：止损触及按标的生成 P0 规则（新增/停用时才落盘）
        if sync_stop_loss_rules(rule_engine, snap.stop_losses):
            _save_rules(rule_engine, settings.data_dir / "monitor_rules.json")
        symbols = list(snap.stop_losses.keys())
        if symbols and snap.market_online:
            try:
                for sym in symbols:
                    _src, data = await market.quote([sym], "cn")
                    rows = data if isinstance(data, list) else [data]
                    for row in rows:
                        price = float(row.get("price") or row.get("现价") or 0)
                        prev = float(row.get("prev_close") or row.get("昨收") or 0)
                        if price:
                            snap.quotes[sym] = QuoteData(sym, price, prev)
            except Exception:
                pass
        return snap

    monitor = MonitorEngine(rule_engine, advice_service,
                            event_pusher=lambda e: hub._push_event(e),
                            tick_interval=30)
    monitor.set_collector(_collect_snapshot)

    # AI 风险分 → 巡检引擎（供 ai_risk_high 规则评估）。
    # 风险模型未启用时 provider 直接返回 None，规则静默不触发，不影响其余巡检。
    async def _ai_risk_provider(symbol: str) -> dict[str, Any] | None:
        if ai_engine.risk_predictor is None:
            return None
        parts = _split_symbol(symbol)
        if parts is None:
            return None
        try:
            return await ai_engine.predict(parts[0], parts[1])
        except Exception as exc:  # noqa: BLE001
            logger.debug("AI 风险分获取失败 %s：%s", symbol, exc)
            return None

    monitor.set_risk_provider(_ai_risk_provider)

    app.state.settings = settings
    app.state.hub = hub
    app.state.fqgate = fqgate
    app.state.risk = risk
    app.state.trader = trader
    app.state.market = market
    app.state.data_registry = data_registry
    app.state.data_store = data_store
    app.state.data_resolver = data_resolver
    app.state.data_importer = data_importer
    app.state.data_import_lock = asyncio.Lock()
    app.state.data_probe_lock = asyncio.Lock()
    app.state.advice = advice_service
    app.state.confirm = confirm_guard
    app.state.receipts = receipt_store
    app.state.sync_outbox = sync_outbox
    app.state.memory = memory_service
    app.state.trust = trust_service
    app.state.strategy = strategy_service
    app.state.strategy_control = strategy_control_service
    app.state.decay = decay_service
    app.state.accounts = account_service
    app.state.plaza = plaza_service
    app.state.allocation = allocation_service
    app.state.emergency = emergency_service
    app.state.agent = agent_service
    app.state.trading_rules = trading_rules
    app.state.paper_account = paper_account
    app.state.paper_book = paper_book
    app.state.llm = llm_service
    app.state.strategy_risk_gates = strategy_risk_gates
    app.state.rule_engine = rule_engine
    app.state.monitor = monitor
    app.state.ai = ai_engine

    # 通道协议注册表：注入已创建的客户端，供 PreGate 探测
    # 不替换默认 trader（仍为 guling），仅为 /api/trade-channels 提供探测能力
    fqgate_trade = FQGateTradeClient(risk=risk)
    registry = get_registry()
    registry.configure(fqgate_client=fqgate_trade, guling_trader=trader)
    app.state.channel_registry = registry
    app.state.fqgate_trade = fqgate_trade

    # 实盘发包开关恢复：env 未显式设置时以 trade_config.json 为准（UI 开关写的）。
    # 显式设置了 env 则 env 优先——运维可强行覆盖用户偏好。
    if os.environ.get("QD_FQGATE_TRADE_ALLOW_LIVE") is None:
        saved_allow = bool(_load_trade_config(settings).get("allow_live", False))
        if saved_allow:
            fqgate_trade.cfg.allow_live = True
            logger.info("已从 trade_config.json 恢复 fqgate 实盘发包开关（allow_live=True）")

    # 策略运行管理器：单机模式「运行策略」闭环（sim/live，通道白名单 fqgate/guling）
    run_store = RunStore(settings.data_dir / "quant_desk.sqlite3")
    # 能力解锁状态（2026-11-20 起恒为已解锁，仅保留接口形状与落库记录）
    reward_store = RewardStore(settings.data_dir / "quant_desk.sqlite3")
    # 本机系统级风控：自动扫描模拟盘持仓 + 手动一键强平；
    # 退出规则同时供 run 引擎做主动止损/止盈兜底（开关沿用 enabled）
    risk_control = RiskControlService(
        settings.data_dir / "quant_desk.sqlite3", paper_account, market,
        reward_store)
    run_manager = RunManager(
        store=run_store, strategy_service=strategy_service, market=market,
        paper_account=paper_account, fqgate_trade=fqgate_trade,
        trader=trader, registry=registry, rewards=reward_store,
        trading_rules=trading_rules, risk_control=risk_control,
        advice=advice_service, paper_book=paper_book,
        data_store=data_store)
    # 实盘兜底强平要读 run 的成本价并走同一条下单/风控链路，创建后回注
    risk_control.attach_runs(run_manager)
    app.state.runs = run_manager
    app.state.run_store = run_store
    app.state.rewards = reward_store
    app.state.risk_control = risk_control

    # 本地 guling-trader 自动监测与拉起：quant-desk 启动即确保本机受控端连接
    await lt.ensure_local_trader(hub)
    app.state.local_trader = lt.get_status()
    lt_task = asyncio.create_task(lt.monitor_loop(hub))
    # FQGate 只登记状态、不随引擎启动：它是外部网关且需人工登录，
    # 拉起只由用户点「启动 FQGate.exe」触发（见 relay/local_fqgate.py 注释）
    app.state.local_fqgate = lf.get_status()

    logger.info("QuantDesk 已启动：relay=ws://%s:%s/api/trader-tunnel，API=: %s，dry_run=%s",
                settings.relay.host, settings.relay.port,
                settings.api.port, settings.risk.dry_run)

    # T+N 结算任务：SettleTask 此前只有定义、没有任何调度点，导致复盘台账永远
    # 「待结算」、/api/trust 的样本与胜率恒为 0（L2 永远升不到 L3）。这里补上这一环：
    # 每 30 分钟把到期（created + 5 天 < 今天）的 executed / rejected 建议按
    # 结算日收盘价结算；行情不可用时取价返回 None，整条跳过、下一轮重试。
    settle_runner = SettleTask(
        advice_service,
        lambda symbol, market_name, day: _settle_price_from_market(
            market, symbol, market_name, day))

    async def _settle_loop() -> None:
        while True:
            try:
                settled = await settle_runner.run(horizon_days=_SETTLE_HORIZON_DAYS)
                rejected = await settle_runner.run_rejected(
                    horizon_days=_SETTLE_HORIZON_DAYS)
                if settled or rejected:
                    logger.info("T+N 结算完成：executed %d 条 / rejected %d 条",
                                len(settled), len(rejected))
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 结算故障不允许拖垮引擎
                logger.warning("T+N 结算任务失败：%s", exc)
            await asyncio.sleep(_SETTLE_TICK_SECS)

    market_warm_task: asyncio.Task | None = None
    data_warm_task: asyncio.Task | None = None
    settle_task: asyncio.Task | None = None
    try:
        await monitor.start()
        # 恢复上次运行中的策略运行实例（引擎重启不丢运行状态）
        await run_manager.recover()
        await risk_control.start()
        # 行情可用性预热：让首屏第一次风控请求直接命中「不可用」缓存，而不是等 2 秒
        market_warm_task = asyncio.create_task(_warm_market_route(market))
        # 数据能力预热：设置页首屏直接有「本机有什么」的结论。探测有 8s 总预算，
        # 只放后台；设置页关掉 data.probe.auto（或 QD_DATA_PROBE_AUTO=0）就不跑。
        if _probe_auto_enabled(settings):
            data_warm_task = asyncio.create_task(
                _warm_data_capabilities(data_registry, fqgate))
        settle_task = asyncio.create_task(_settle_loop())
        yield
    finally:
        # 启动中途失败时 warm task 可能还没建，不能假设它存在
        if market_warm_task is not None:
            market_warm_task.cancel()
            await asyncio.gather(market_warm_task, return_exceptions=True)
        if data_warm_task is not None:
            data_warm_task.cancel()
            await asyncio.gather(data_warm_task, return_exceptions=True)
        if settle_task is not None:
            settle_task.cancel()
            await asyncio.gather(settle_task, return_exceptions=True)
        await risk_control.stop()
        run_manager.shutdown()
        lt_task.cancel()
        try:
            await lt_task
        except asyncio.CancelledError:
            pass
        await monitor.stop()
        await fqgate.aclose()
        advice_store.close()
        strategy_store.close()
        memory_store.close()
        plaza_service.close()
        data_registry.close()
        data_store.close()


# 必须放在模块级：本文件启用了 `from __future__ import annotations`，函数里定义的
# Pydantic 模型无法被 FastAPI 解析为请求体，会被当成必填 query 参数（表现为 422
# `missing query req`），游客对话因此整条链路不可用。
class LocalChatReq(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    identity: str = Field(default="standalone")


# 单机模式下允许的本机身份值：新值 `standalone`，旧前端仍可能发 `guest`（双读一版）
LOCAL_CHAT_IDENTITIES: tuple[str, ...] = ("standalone", "guest")


class TradeConfigUpdate(BaseModel):
    """实盘发包开关更新（POST /api/trade-config）。"""

    allowLive: bool = Field(..., description="fqgate 实盘发包开关；True=允许发真实委托")


class GuestAdoptReq(BaseModel):
    """T22 游客数据导入：必须显式确认为 True，缺省 False（不自动导入）。"""
    confirm: bool = False


class LocalSettingsPutReq(BaseModel):
    """F09 本机设置缓存写入：只接受白名单键，未知键/密钥类键由端点回 422。"""
    settings: dict[str, Any] = Field(default_factory=dict)
    clientUpdatedAt: str | None = None
    dirty: bool = True


class LocalSettingsFromCloudReq(BaseModel):
    """F09 云端水合 / 同步确认：settings 缺省表示"只清 dirty，不改值"。"""
    settings: dict[str, Any] | None = None
    syncedAt: str | None = None


class OpsPurgeReq(BaseModel):
    """P8 清理已同步历史：默认保留 30 天、最多 2000 条。"""
    retention_days: int = Field(default=30, ge=1, le=3650)
    keep_latest: int = Field(default=2000, ge=0, le=100_000)


class OpsDataPurgeReq(BaseModel):
    """数据层历史清理：探测记录默认保留 30 天、质量事件 90 天。"""
    probe_days: int = Field(default=30, ge=1, le=3650)
    quality_days: int = Field(default=90, ge=1, le=3650)


class DataProbeReq(BaseModel):
    """P0 数据能力探测：当前只有 fqgate 可探；不传表示探 fqgate。"""
    providers: list[str] = Field(default_factory=lambda: ["fqgate"])


class DataSyncReq(BaseModel):
    """P2 日线预暖：把标的灌进本地仓，断网回测才有数可读。"""
    symbols: list[str] = Field(default_factory=list)
    count: int = Field(default=250, ge=60, le=5000)
    adjust: str = Field(default="none", pattern="^(none|forward|backward)$")
    # 同步成功后就地增量派生涨停池，让能力矩阵/策略门禁不必等用户再点一次。
    auto_derive: bool = True


class DataImportReq(BaseModel):
    """P2b 文件导入：path 指向本机文件，mapping 是「标准字段 → 源列名」。"""
    path: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    mapping: dict[str, str] | None = None
    name: str = ""


class DataDeriveReq(BaseModel):
    """P3a 派生：从本地日线仓生成画像/涨跌停池，可指定标的与回看根数。"""
    capability: str = Field(default="limit.pool", min_length=1)
    symbols: list[str] = Field(default_factory=list)
    count: int = Field(default=120, ge=2, le=2000)
    adjust: str = Field(default="all", pattern="^(none|forward|backward|all)$")
    as_of: str = ""
    persist: bool = True
    # 只补每个标的最新派生日期之后的新 K 线；首次/补历史时仍走 full。
    incremental: bool = False


# 引擎能力契约版本：客户端拿 /api/health 的这个值判断「运行时包是不是旧版本」。
# 1 = 一期单机/在线数据域（storage_state / run_target / outbox local_only）；
# 2 = 二期：cloud-link 的 409 SYNC_CONFLICT（known_cloud_rev）与 outbox 策略白名单。
# 只增不减：新增能力时抬这个数，并在这里写清「第几版包含什么」。
API_CONTRACT = 2


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="QuantDesk", version="0.1.0", lifespan=lifespan)
    app.state.health_cache = {"ts": 0.0, "value": None}

    @app.exception_handler(ManifestError)
    async def manifest_error_handler(
            _request: Request, exc: ManifestError) -> JSONResponse:
        """坏契约回 422：前端要能直接展示「哪一项不合法」，而不是 500。"""
        return JSONResponse(status_code=422, content={"detail": {
            "code": exc.code, "message": exc.message, "field": exc.field}})
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.api.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(ws_router)

    # --- 系统状态 -----------------------------------------------------------

    @app.get("/api/health")
    async def health(force: bool = False) -> dict[str, Any]:
        # 结果缓存 5 秒：本端点要探 FQGate(17281) 和交易端进程，上游没起时实测
        # 2.5–2.8 秒才返回。前端/桌面壳都高频轮询它，不缓存会把首屏和按钮点击
        # 拖成"卡死"观感。force=true 用来绕过缓存（自检/排障时用）。
        cache = app.state.health_cache
        now = time.monotonic()
        if not force and cache["value"] is not None and now - cache["ts"] < 5.0:
            return cache["value"]
        fqgate: FQGateClient = _state(app, "fqgate")
        hub: TraderHub = _state(app, "hub")
        try:
            await fqgate.health()
            market_ok = True
            market_err = None
        except FQGateUnavailable as exc:
            market_ok = False
            market_err = str(exc)
        lt_status = _state(app, "local_trader")
        lt_status.connected = hub.online
        lt_status.process_running = await asyncio.to_thread(lt.is_trader_process_running)
        # FQGate 进程态：界面据此区分「没装/没启动」与「进程在但行情没连」（需登录）
        lf_status = _state(app, "local_fqgate")
        lf_status.process_running = await asyncio.to_thread(lf.is_fqgate_process_running)
        payload = {
            "ok": True,
            # 能力契约版本：打包运行时包与源码不一致时（D-03），客户端据此提示
            # 「引擎需更新」，而不是等人上传到云端才发现冲突没被拦。
            "api_contract": API_CONTRACT,
            # 解释器自报家门：桌面壳靠它判断"端口上那个实例是不是我该复用的那个"，
            # 以及回测组件在不在（回退到没装依赖的解释器时，这里会明确说缺什么）
            "runtime": _runtime_info(),
            # 引擎代码指纹（桌面壳启动时经 KK_ENGINE_FP 注入）：升级客户端后随包
            # 源码变了，桌面壳凭它识别并替换仍在跑旧代码的实例，而不是盲目复用。
            "engine_fp": os.environ.get("KK_ENGINE_FP", ""),
            "market": {"online": market_ok, "error": market_err,
                       "base_url": fqgate.base_url},
            "trader": {"online": hub.online, "sessions": hub.snapshot()},
            "local_trader": asdict(lt_status),
            "local_fqgate": asdict(lf_status),
            "risk": _state(app, "risk").summary(),
        }
        cache["ts"] = time.monotonic()
        cache["value"] = payload
        return payload

    @app.get("/api/risk")
    async def risk_summary() -> dict[str, Any]:
        return _state(app, "risk").summary()

    @app.get("/api/trade-channels")
    async def trade_channels(force: bool = False) -> dict[str, Any]:
        """全通道协议状态（供 Vue/桌面端通道选择器消费）。

        返回所有通道规格 + PreGate 探测结果。
        ``force=true`` 绕过 PreGate 5s 缓存。
        """
        registry: ChannelRegistry = _state(app, "channel_registry")
        channels = await registry.probe_all(force=force)
        settings = _state(app, "settings")
        fqgate_trade = _state(app, "fqgate_trade")
        for ch in channels:
            # 启用前置：缺令牌 / allow_live 未开 / PreGate 未就绪 都算 blocker，
            # 界面据此把「切通道」按钮点亮或拦住，而不是靠人记配置项
            ch["enablement"] = _channel_enablement(settings, fqgate_trade, ch)
        return {"ok": True, "channels": channels}

    @app.get("/api/channel/account")
    async def channel_account(channel: str = "fqgate") -> dict[str, Any]:
        """实盘资金账户同步（只读）：把券商端的资金/持仓快照回读给客户端。

        fqgate 走 FQGate 的 /v2/trade/summary——字段已带溯源（*Source）与
        partial 标记，未登录时快照本身也有 loggedIn=false，原样透传即可，
        是否可交易由渠道页的 enablement 判断，这里只负责如实同步。
        guling 走受控端 balance（available_cash / cash），映射成同一套
        availableAmount 字段，前端两种通道用同一个卡片展示，口径一致。
        """
        code_channel = (channel or "fqgate").strip().lower()
        client = _read_client(app, code_channel)
        summary = getattr(client, "summary", None)
        if summary is not None:
            result = await summary()
            data = result.data if isinstance(result.data, dict) else {}
            return {
                "ok": bool(result.ok),
                "channel": code_channel,
                "message": (result.message or result.code or "") if not result.ok else "",
                "account": data,
            }
        balance = getattr(client, "balance", None)
        if balance is not None:
            result = await balance()
            data = result.data if isinstance(result.data, dict) else {}
            cash = data.get("available_cash")
            if cash is None:
                cash = data.get("cash")

            def _pick(*names: str) -> Any:
                for n in names:
                    if data.get(n) is not None:
                        return data.get(n)
                return None

            account: dict[str, Any] = {
                "availableAmount": cash if isinstance(cash, (int, float)) else None,
                "cash": data.get("cash"),
                "loggedIn": bool(result.ok),
                "totalAsset": _pick("totalAsset", "total_asset", "totalAssets"),
                "marketValue": _pick("marketValue", "market_value"),
                "source": "guling.balance",
            }

            # 持仓：受控端 position 查询与 balance 分两个方法，持仓读不到就留空数组，
            # 前端会显示"持仓 0 只"来自 positionRowCount，而不是编造行。
            position = getattr(client, "position", None)
            if position is not None and result.ok:
                try:
                    pos_res = await position()
                    rows = _rows_of(pos_res.data)
                    account["positions"] = [_norm_guling_position(r) for r in rows]
                    account["positionRowCount"] = len(account["positions"])
                except Exception as exc:  # 查询失败不影响资金快照
                    logger.warning("[CHANNEL] %s 持仓查询失败：%s", code_channel, exc)
                    account["positions"] = []
                    account["positionRowCount"] = 0

            return {
                "ok": bool(result.ok) and account["availableAmount"] is not None,
                "channel": code_channel,
                "message": (result.message or result.code or "") if not result.ok else "",
                "account": account,
            }
        raise HTTPException(status_code=422, detail=f"通道 {code_channel} 不支持账户资金同步")

    @app.get("/api/trade-config")
    async def get_trade_config() -> dict[str, Any]:
        """实盘发包开关当前值（含是否被 env 显式钉住）。"""
        settings = _state(app, "settings")
        fqgate_trade = _state(app, "fqgate_trade")
        return {
            "ok": True,
            "allowLive": bool(getattr(fqgate_trade.cfg, "allow_live", False)),
            "envOverride": os.environ.get("QD_FQGATE_TRADE_ALLOW_LIVE") is not None,
        }

    @app.post("/api/trade-config")
    async def update_trade_config(req: TradeConfigUpdate, request: Request) -> dict[str, Any]:
        """运行时翻转 fqgate 实盘发包开关并持久化。

        仅限本机调用：与 /api/local/chat 同一令牌校验（X-KK-Local-Token）。
        翻转即时生效（_channel_enablement 每次请求现读 cfg.allow_live），无需重启。
        """
        expected = os.environ.get("KK_LOCAL_TOKEN")
        if expected:
            provided = request.headers.get("X-KK-Local-Token", "")
            if not hmac.compare_digest(provided, expected):
                raise HTTPException(status_code=401, detail="invalid local token")
        settings = _state(app, "settings")
        fqgate_trade = _state(app, "fqgate_trade")
        fqgate_trade.cfg.allow_live = req.allowLive
        _save_trade_config(settings, {"allow_live": req.allowLive, "updated_at": time.time()})
        write_audit(_state(app, "settings").data_dir / "quant_desk.sqlite3",
                    actor="standalone", action="trade_config.allow_live",
                    target="on" if req.allowLive else "off")
        return {"ok": True, "allowLive": req.allowLive}

    @app.get("/api/local-fqgate/status")
    async def local_fqgate_status() -> dict[str, Any]:
        """FQGate 本机进程态与发现的 exe 路径（只读，不触发启动）。"""
        status = _state(app, "local_fqgate")
        status.process_running = await asyncio.to_thread(lf.is_fqgate_process_running)
        if not status.exe_path:
            discovered = await asyncio.to_thread(lf.discover_exe)
            status.exe_path = discovered
            if discovered and status.last_action == "init":
                status.last_action = "已定位 exe，等待用户启动"
        return {"ok": True, **asdict(status)}

    @app.post("/api/local-fqgate/launch")
    async def local_fqgate_launch(request: Request) -> dict[str, Any]:
        """用户点「启动 FQGate.exe」时拉起外部网关（不自动、不监护）。

        与 /api/trade-config 同一令牌校验；只拉起 ``FQGate*.exe``，找不到就明确
        返回 ``exe_not_found``，让界面提示去装或设 ``QD_FQGATE_EXE_PATH``，
        而不是抛 500 或悄悄什么都不做。
        """
        expected = os.environ.get("KK_LOCAL_TOKEN")
        if expected:
            provided = request.headers.get("X-KK-Local-Token", "")
            if not hmac.compare_digest(provided, expected):
                raise HTTPException(status_code=401, detail="invalid local token")

        status = _state(app, "local_fqgate")
        running = await asyncio.to_thread(lf.is_fqgate_process_running)
        status.process_running = running
        if running:
            status.last_action = "已在运行（不会重复拉起）"
            return {
                "ok": True, "launched": False, "running": True,
                "exe_path": status.exe_path, "reason": "already_running",
                "message": "FQGate 进程已在运行；行情仍不可用时请确认已登录同花顺账号",
            }

        exe = status.exe_path or await asyncio.to_thread(lf.discover_exe)
        status.exe_path = exe
        if not exe:
            status.last_action = "exe 未找到"
            status.last_error = "未找到 FQGate*.exe"
            return {
                "ok": False, "launched": False, "running": False,
                "exe_path": None, "reason": "exe_not_found",
                "message": "没找到 FQGate.exe；请先安装，或用环境变量 QD_FQGATE_EXE_PATH 指定路径",
            }

        launched = await asyncio.to_thread(lf.launch_fqgate, exe)
        if launched:
            # 给主程序 2 秒把进程名顶出来，界面据此显示「已启动，等待登录」
            for _ in range(4):
                await asyncio.sleep(0.5)
                if await asyncio.to_thread(lf.is_fqgate_process_running):
                    break
            status.process_running = await asyncio.to_thread(lf.is_fqgate_process_running)
            status.last_action = "已启动，等待登录与行情连接"
        else:
            status.process_running = False
            status.last_action = "启动失败"
            status.last_error = "Popen 拉起失败"

        write_audit(_state(app, "settings").data_dir / "quant_desk.sqlite3",
                    actor="standalone", action="local_fqgate.launch",
                    target=str(exe))
        return {
            "ok": bool(launched), "launched": bool(launched),
            "running": bool(status.process_running), "exe_path": exe,
            "reason": None if launched else "launch_failed",
            "message": "已启动 FQGate，请在弹出的窗口登录同花顺账号" if launched else "FQGate 启动失败，请查看日志",
        }

    @app.get("/api/risk/overview")
    async def risk_overview(request: Request,
                            channel: str = "guling") -> dict[str, Any]:
        """风险三指标：集中度 / 今日浮亏 / 日内额度。

        三项出自同一份持仓快照（按 ``channel`` 取数：默认 guling/relay，可传 fqgate），
        行情只取一次。行情不可用时今日浮亏返回 ``value=None`` + 原因——绝不写 0，
        界面据此显示「不可用」而不是「今天没亏」。
        """
        code_channel = (channel or "guling").strip().lower()
        rows: list[PositionRow] = []
        source = "none"
        live_error = ""

        try:
            result = await _read_client(app, code_channel).position()
        except TraderOffline as exc:
            result = None
            live_error = str(exc)
        except TraderTimeout as exc:
            result = None
            live_error = f"受控端查询超时（结果不可知，不作推断）：{exc}"

        if result is not None and result.ok:
            rows = normalize_positions(result.data)
            source = "live"
            if not rows:
                live_error = "受控端在线，但返回的持仓为空"
        elif result is not None:
            live_error = result.message or result.code or "受控端返回失败"

        if source == "none":
            # 模拟盘兜底持仓也按归属取，避免在线账号看到本机游客仓位
            owner = get_owner_context(request)
            book: PaperAccountBook = _state(app, "paper_book")
            account = book.get(owner.owner_scope, owner.owner_id)
            rows = [
                PositionRow(symbol=p.symbol, qty=p.qty, avg_cost=p.avg_cost)
                for p in account.positions.values()
            ]
            source = "paper" if rows else "none"

        quotes_online = False
        quotes_error: str | None = None
        if rows:
            market: MarketService = _state(app, "market")
            try:
                _src, data = await market.quote([r.symbol for r in rows][:20], "cn")
                apply_quotes(rows, _quote_rows(data))
                quotes_online = True
            except MarketUnavailable as exc:
                quotes_error = str(exc)
            except Exception as exc:   # noqa: BLE001  行情失败不该让整张卡片 500
                quotes_error = f"行情读取失败：{exc}"

        overview = build_risk_overview(
            rows,
            source=source,
            quotes_online=quotes_online,
            quotes_error=quotes_error,
            risk_summary=_state(app, "risk").summary(),
            extras={"live_error": live_error or None, "channel": code_channel},
        )
        # 明确回报本次读的是哪条通道的持仓：切通道后"数字没变"不该被当成"一切正常"
        if isinstance(overview, dict):
            overview["channel"] = code_channel
        return overview

    # --- 游客本地离线 AI 入口（PA-02）-----------------------------------
    # 仅绑定 127.0.0.1 暴露（启动 uvicorn 时 host="127.0.0.1"）；必须携带
    # X-KK-Local-Token，与桌面运行时注入的 KK_LOCAL_TOKEN 一致；能力仅
    # help/diagnose，禁止 trade/review/scan/briefing/risk_check，且不返回
    # advice_card。游客态零出网：本端点不调用任何云端 LLM。
    @app.post("/api/local/chat")
    async def local_chat(req: LocalChatReq, request: Request) -> dict[str, Any]:
        expected = os.environ.get("KK_LOCAL_TOKEN")
        if expected:
            provided = request.headers.get("X-KK-Local-Token", "")
            if not hmac.compare_digest(provided, expected):
                raise HTTPException(status_code=401, detail="invalid local token")
        if req.identity not in LOCAL_CHAT_IDENTITIES:
            raise HTTPException(status_code=403,
                                detail="单机模式仅支持本机能力；云端 AI 需切到在线模式并登录后使用")
        agent: AgentService = _state(app, "agent")
        resp = await agent.chat_guest(req.message)
        return asdict(resp)

    # --- T22：游客数据显式导入登录态（GUEST → PERSON）---------------------
    # 首次登录**不自动导入**：前端只调 preview 拿数量，用户点“导入”才调 POST。
    # 导入是复制：GUEST 行保留，PERSON 只追加，退出登录后游客数据仍在。
    def _adopt_db_path() -> Path:
        return _state(app, "settings").data_dir / "quant_desk.sqlite3"

    @app.get("/api/local/adopt/preview")
    async def adopt_preview(request: Request) -> dict[str, Any]:
        owner = get_owner_context(request)
        # 非登录态也给预览（游客界面需要知道“登录后能带走多少”），但没有导入记录
        person_id = owner.owner_id if owner.owner_scope == "PERSON" else ""
        return await asyncio.to_thread(preview_guest_data, _adopt_db_path(), person_id)

    @app.post("/api/local/adopt")
    async def adopt_guest(req: GuestAdoptReq, request: Request) -> dict[str, Any]:
        owner = get_owner_context(request)
        if owner.owner_scope != "PERSON" or not owner.owner_id:
            raise HTTPException(403, "只有登录态（PERSON）才能导入游客数据")
        try:
            result = await asyncio.to_thread(
                adopt_guest_data, _adopt_db_path(), owner.owner_id, confirm=req.confirm)
        except AdoptError as exc:
            raise HTTPException(400, str(exc)) from exc
        try:
            write_audit(_adopt_db_path(), audit_actor(owner.owner_scope, owner.owner_id),
                        "adopt_guest_data", owner.owner_id)
        except Exception as exc:   # noqa: BLE001 - 审计写失败不能改变导入结果
            logger.warning("导入游客数据审计写入失败：%s", exc)
        return result

    # --- F09 设置同步：本机兜底缓存 -----------------------------------------
    # 权威在云端（6.2.9），这里只存"云端不可用时的兜底值"。不建队列、不写
    # sync_conflict、不占 outbox：设置是弱一致数据，按最后写入云端者生效。
    def _settings_db_path() -> Path:
        return _state(app, "settings").data_dir / "quant_desk.sqlite3"

    def _settings_owner(request: Request) -> tuple[str, str]:
        owner = get_owner_context(request)
        return storage_scope(owner.owner_scope), sanitize_owner_id(owner.owner_id)

    def _reject_settings(exc: SettingsValidationError) -> HTTPException:
        # 与服务端 422 同形：带上 unknownKeys/secretKeys，界面据此指出具体键名
        return HTTPException(
            status_code=422,
            detail={
                "code": "SETTINGS_KEY_REJECTED",
                "message": str(exc),
                "unknownKeys": exc.unknown,
                "secretKeys": exc.secret,
                "invalidKeys": exc.invalid,
            },
        )

    @app.get("/api/local/settings/whitelist")
    async def local_settings_whitelist() -> dict[str, Any]:
        """白名单清单（只读）：前端展示"哪些项上云"、排查 422 用。"""
        return {
            "keys": whitelist_keys(),
            "defaults": default_settings(),
            "note": "密钥类键、引擎端口与令牌不在白名单内，永远只存本机",
        }

    @app.get("/api/local/settings")
    async def local_settings_get(request: Request) -> dict[str, Any]:
        scope, owner_id = _settings_owner(request)
        return await asyncio.to_thread(read_cache, _settings_db_path(), scope, owner_id)

    @app.put("/api/local/settings")
    async def local_settings_put(req: LocalSettingsPutReq, request: Request) -> dict[str, Any]:
        """写本机缓存（界面即时生效），默认置 dirty 等云端确认。"""
        scope, owner_id = _settings_owner(request)
        try:
            result = await asyncio.to_thread(
                save_local, _settings_db_path(), req.settings, scope, owner_id,
                dirty=req.dirty)
        except SettingsValidationError as exc:
            raise _reject_settings(exc) from exc
        # 数据层开关即时生效（data.gate 被本次 PUT 改动时，下一次门禁判定就用新值）
        _apply_cached_switches(_state(app, "settings"), result)
        return result

    @app.post("/api/local/settings/from-cloud")
    async def local_settings_from_cloud(req: LocalSettingsFromCloudReq,
                                        request: Request) -> dict[str, Any]:
        """云端水合成功：以云端为准整体覆盖本机缓存并清 dirty。"""
        scope, owner_id = _settings_owner(request)
        result = await asyncio.to_thread(
            save_from_cloud, _settings_db_path(), req.settings, scope, owner_id,
            synced_at=req.syncedAt)
        _apply_cached_switches(_state(app, "settings"), result)
        return result

    @app.post("/api/local/settings/mark-synced")
    async def local_settings_mark_synced(req: LocalSettingsFromCloudReq,
                                        request: Request) -> dict[str, Any]:
        """云端 PUT 成功：清 dirty（不带回包值时保留本机值）。"""
        scope, owner_id = _settings_owner(request)
        result = await asyncio.to_thread(
            mark_synced, _settings_db_path(), req.settings, scope, owner_id)
        _apply_cached_switches(_state(app, "settings"), result)
        return result

    @app.post("/api/local/settings/reset")
    async def local_settings_reset(request: Request) -> dict[str, Any]:
        """恢复默认：只重置白名单内的键，不碰券商账号与密钥。"""
        scope, owner_id = _settings_owner(request)
        result = await asyncio.to_thread(reset_settings, _settings_db_path(), scope, owner_id)
        _apply_cached_switches(_state(app, "settings"), result)
        return result

    # --- P0 数据能力层：能力矩阵与探测 --------------------------------------
    # 只读面板 + 显式探测。探测本身有副作用（会打本机网关），所以只有用户点
    # 「重新探测」或页面带 refresh=1 才触发；启动时的那次在 lifespan 后台跑。
    def _data_registry_or_503() -> DataRegistry:
        registry = getattr(app.state, "data_registry", None)
        if registry is None:
            raise HTTPException(503, detail={
                "code": "DATA_LAYER_NOT_READY",
                "message": "数据能力层未初始化：引擎还没完成启动，稍后重试",
            })
        return registry

    async def _run_data_probe(provider_ids: list[str],
                              *, allow_reuse: bool) -> dict[str, Any]:
        """跑一轮探测并落库；同一时刻只允许一轮（锁在 lifespan 里建）。

        ``allow_reuse`` 只给页面自动刷新用（10 秒内复用），用户手动点按钮时
        必须重新探测——否则刚启动 FQGate 的人 10 秒内点两次会以为没生效。
        """
        registry = _data_registry_or_503()
        lock = getattr(app.state, "data_probe_lock", None)
        if lock is None:
            lock = asyncio.Lock()
            app.state.data_probe_lock = lock
        async with lock:
            if allow_reuse:
                cached = registry.recent_run("fqgate", within_secs=PROBE_REUSE_SECS)
                if cached is not None:
                    return cached
            results = await probe_fqgate(_state(app, "fqgate"))
            return registry.save_results("fqgate", results)

    @app.get("/api/data/capabilities")
    async def data_capabilities(refresh: bool = False) -> dict[str, Any]:
        registry = _data_registry_or_503()
        probe: dict[str, Any] | None = None
        error = ""
        if refresh:
            try:
                probe = await _run_data_probe(["fqgate"], allow_reuse=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 面板不能因探测失败整页 500
                error = str(exc)
                logger.warning("数据能力探测失败：%s", exc)
        return {
            "ok": True,
            "generatedAt": datetime.now().isoformat(timespec="seconds"),
            "summary": registry.summary(),
            "capabilities": registry.matrix(),
            "providers": registry.providers_snapshot(),
            "runs": registry.run_history(limit=10),
            "lastProbe": probe,
            "probeError": error,
            "gateEnabled": _data_gate_on(app),
        }

    @app.post("/api/data/probe")
    async def data_probe(req: DataProbeReq) -> dict[str, Any]:
        requested = [p.strip() for p in req.providers if p and p.strip()] or ["fqgate"]
        unknown = [p for p in requested if p not in {"fqgate"}]
        if unknown:
            raise HTTPException(422, detail={
                "code": "PROVIDER_NOT_PROBEABLE",
                "message": f"暂不支持探测这些来源：{', '.join(unknown)}",
                "detail": {"supported": ["fqgate"], "requested": requested},
            })
        registry = _data_registry_or_503()
        run = await _run_data_probe(["fqgate"], allow_reuse=False)
        return {
            "ok": True,
            "generatedAt": datetime.now().isoformat(timespec="seconds"),
            "run": run,
            "summary": registry.summary(),
            "capabilities": registry.matrix(),
            "providers": registry.providers_snapshot(),
            "gateEnabled": _data_gate_on(app),
        }

    @app.get("/api/data/providers")
    async def data_providers() -> dict[str, Any]:
        registry = _data_registry_or_503()
        return {
            "ok": True,
            "providers": registry.providers_snapshot(),
            "runs": registry.run_history(limit=10),
        }

    def _data_store_or_503() -> DataStore:
        store = getattr(app.state, "data_store", None)
        if store is None:
            raise HTTPException(503, detail={
                "code": "DATA_LAYER_NOT_READY",
                "message": "本地数据仓未初始化：引擎还没完成启动，稍后重试",
            })
        return store

    def _recent_quality_events(kind: str, limit: int = 20) -> list[dict[str, Any]]:
        """读最近的质量事件；数据层未就绪时给空列表（门禁不因它 503）。"""
        store = getattr(app.state, "data_store", None)
        if store is None:
            return []
        try:
            return store.quality_events(kind=kind, limit=limit)
        except Exception as exc:  # noqa: BLE001 - 质量事件只是附加证据
            logger.debug("读取质量事件失败：%s", exc)
            return []

    @app.get("/api/data/store")
    async def data_store_overview(adjust: str = "all",
                                  limit: int = 200) -> dict[str, Any]:
        """本地仓覆盖：哪些标的已缓存、覆盖到哪一天；默认不分复权口径。"""
        store = _data_store_or_503()
        scope = None if adjust in ("", "all") else adjust
        return {
            "ok": True,
            "summary": store.summary(adjust=scope),
            "coverage": store.coverage(adjust=scope)[:max(1, min(limit, 1000))],
            "derived": store.derived_summary(),
        }

    @app.post("/api/data/store/sync")
    async def data_store_sync(req: DataSyncReq) -> dict[str, Any]:
        """把指定标的日线灌进本地仓，供断网回测预暖。

        逐标的独立成败：一个代码不存在不能拖垮整批。并发 4，避免把本机
        FQGate 打满（它是单进程网关）。
        """
        resolver = getattr(app.state, "data_resolver", None)
        if resolver is None:
            raise HTTPException(503, detail={
                "code": "DATA_LAYER_NOT_READY",
                "message": "取数路由未初始化：引擎还没完成启动，稍后重试",
            })
        symbols = list(dict.fromkeys(
            s.strip().upper() for s in req.symbols if s and s.strip()))
        if not symbols:
            raise HTTPException(422, detail={
                "code": "SYMBOL_REQUIRED",
                "message": "至少给一个标的，例如 USHA600519",
            })
        if len(symbols) > 50:
            raise HTTPException(422, detail={
                "code": "TOO_MANY_SYMBOLS",
                "message": "单次最多同步 50 个标的",
            })
        sem = asyncio.Semaphore(4)

        async def one(symbol: str) -> dict[str, Any]:
            parts = _split_symbol(symbol)
            if not parts:
                return {"symbol": symbol, "ok": False,
                        "error": "代码格式应为 USHA600519"}
            market, code = parts
            async with sem:
                try:
                    item = await resolver.sync_bars(
                        market, code, count=req.count, adjust=req.adjust)
                    return {"ok": True, **item}
                except MarketUnavailable as exc:
                    return {"symbol": symbol, "ok": False, "error": str(exc)}
                except Exception as exc:  # noqa: BLE001 - 单标的失败不拖整批
                    logger.warning("同步日线失败 %s：%s", symbol, exc)
                    return {"symbol": symbol, "ok": False, "error": str(exc)}

        results = await asyncio.gather(*(one(s) for s in symbols))
        ok_symbols = [str(r["symbol"]) for r in results if r["ok"]]
        derive_info: dict[str, Any] | None = None
        if req.auto_derive and ok_symbols:
            # 同步只负责补日线；派生失败不能反过来把一次成功同步标成失败。
            try:
                derived = await data_derive(DataDeriveReq(
                    capability="limit.pool", symbols=ok_symbols,
                    count=min(max(req.count, 2), 500), adjust="all",
                    incremental=True))
                derive_info = {
                    "ok": True,
                    "written": derived.get("written", 0),
                    "skipped": derived.get("skipped", 0),
                    "asOf": derived.get("asOf", ""),
                    "symbols": derived.get("symbols", 0),
                }
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                derive_info = {
                    "ok": False,
                    "error": str(detail.get("code") or f"HTTP_{exc.status_code}"),
                    "message": str(detail.get("message") or exc.detail),
                }
            except Exception as exc:  # noqa: BLE001 - 派生失败不影响同步结果
                logger.warning("同步后自动派生失败：%s", exc)
                derive_info = {"ok": False, "error": "DERIVE_FAILED",
                               "message": str(exc)}
        return {
            "ok": any(r["ok"] for r in results),
            "results": results,
            "derive": derive_info,
            "summary": _data_store_or_503().summary(adjust=req.adjust),
        }

    @app.get("/api/data/quality/events")
    async def data_quality_events(limit: int = 50) -> dict[str, Any]:
        store = _data_store_or_503()
        return {
            "ok": True,
            "events": store.quality_events(limit=limit),
            "gaps": store.gaps(limit=limit),
        }

    # --- P3a 派生数据 -------------------------------------------------------
    @app.post("/api/data/derive")
    async def data_derive(req: DataDeriveReq) -> dict[str, Any]:
        """从本地日线仓推导证券画像/涨跌停池，并按规则版本落库。

        只读本地仓，不出网。涨跌停池需要至少 2 根日线才能判断连板/首板；
        首根 K 线的首板返回 ``None``，不猜前一天。
        """
        store = _data_store_or_503()
        capability = req.capability.strip()
        if capability not in ("profile.security", "limit.pool", "adj.factor"):
            raise HTTPException(422, detail={
                "code": "DATA_DERIVE_UNSUPPORTED",
                "message": "当前支持派生 profile.security / limit.pool / adj.factor",
            })
        if capability == "adj.factor":
            # 复权因子不由引擎臆造：输入是用户导入的「除权除息」文件（每股现金分红 +
            # 送转比例 + 除权前收盘），这里只做累计因子换算与落库。
            datasets = [d for d in store.file_datasets(capability="adj.factor", limit=200)
                        if str(d.get("status") or "") == "ready"]
            if not datasets:
                raise HTTPException(422, detail={
                    "code": "DATA_DERIVE_NO_INPUT",
                    "message": "本地没有除权除息文件：先到「设置 → 本地数据仓 → 导入」"
                               "选「除权除息（复权因子来源）」",
                })
            wanted = {canonical_symbol(s) for s in req.symbols or [] if s.strip()}
            events_by_symbol: dict[str, list[dict[str, Any]]] = {}
            for dataset in datasets:
                for record in store.file_records(str(dataset["id"]), limit=20000):
                    payload = record.get("payload") or {}
                    if payload.get("pre_close") in (None, ""):
                        continue
                    events_by_symbol.setdefault(str(record["symbol"]), []).append({
                        "date": record.get("asOf") or payload.get("as_of"),
                        "pre_close": payload.get("pre_close"),
                        "cash_div": payload.get("cash_div"),
                        "split_ratio": payload.get("split_ratio"),
                        "source": str(dataset.get("name") or "import"),
                    })
            if wanted:
                events_by_symbol = {k: v for k, v in events_by_symbol.items()
                                    if k in wanted}
            if not events_by_symbol:
                raise HTTPException(422, detail={
                    "code": "DATA_DERIVE_NO_INPUT",
                    "message": "除权除息文件里没有可用事件（需要代码、日期、除权前收盘）",
                })
            written = 0
            skipped: list[str] = []
            visible: list[dict[str, Any]] = []
            for symbol, events in events_by_symbol.items():
                # 同一事件可能出现在多份文件里：按日期去重，后导入的覆盖前一份
                deduped = {str(e.get("date") or "")[:10]: e for e in events}
                derived_rows = derive_adj_factors(deduped.values())
                valid = [r for r in derived_rows if r.get("valid")]
                if not valid:
                    skipped.append(symbol)
                    continue
                if req.persist:
                    written += store.upsert_adj_factors(symbol, valid,
                                                        source="derive_adj_factors")
                visible.extend({"symbol": symbol, **r} for r in valid)
            summary = store.adj_factor_summary()
            return {
                "ok": True,
                "capability": capability,
                "ruleVersion": LIMIT_RULE_VERSION,
                "asOf": max((str(r.get("date") or "") for r in visible), default=""),
                "symbols": len(events_by_symbol) - len(skipped),
                "missing": skipped[:50],
                "written": written,
                "rows": visible[-500:],
                "counts": {"events": len(visible), "written": written,
                           "skipped": len(skipped)},
                "summary": summary,
            }
        scope = None if req.adjust == "all" else req.adjust
        if req.symbols:
            symbols = list(dict.fromkeys(
                s.strip() for s in req.symbols if s and s.strip()))
        else:
            symbols = [row["symbol"] for row in store.coverage(adjust=scope)]
        if not symbols:
            raise HTTPException(422, detail={
                "code": "DATA_DERIVE_NO_INPUT",
                "message": "本地仓没有可用日线：先到「设置 → 本地数据仓」同步或导入",
            })
        if len(symbols) > 500:
            raise HTTPException(422, detail={
                "code": "TOO_MANY_SYMBOLS",
                "message": "单次最多派生 500 个标的",
            })

        # adjust=all 时按标的选择覆盖最多的一种口径；显式口径则严格用该口径。
        best: dict[str, tuple[str, int]] = {}
        for row in store.coverage(adjust=scope):
            sym = str(row["symbol"])
            bars = int(row.get("bars") or 0)
            if sym not in best or bars > best[sym][1]:
                best[sym] = (str(row["adjust"]), bars)
        bars_by_symbol: dict[str, list[dict[str, Any]]] = {}
        profiles: dict[str, SecurityProfile] = {}
        missing: list[str] = []
        for symbol in symbols:
            adjust = best.get(symbol, ("none", 0))[0] if req.adjust == "all" \
                else req.adjust
            bars = store.bars(symbol, count=req.count, adjust=adjust)
            if len(bars) < 2:
                missing.append(symbol)
                continue
            bars_by_symbol[symbol] = bars
            profiles[symbol] = derive_profile(symbol)
        if not bars_by_symbol:
            raise HTTPException(422, detail={
                "code": "DATA_DERIVE_NO_INPUT",
                "message": "这些标的的日线都不足 2 根，无法判断连板/首板",
                "detail": {"missing": missing[:50]},
            })

        if capability == "profile.security":
            rows = []
            for symbol, bars in bars_by_symbol.items():
                profile = profiles[symbol]
                as_of = req.as_of or str(bars[-1]["date"])[:10]
                rows.append({"symbol": symbol, "date": as_of,
                             **profile.to_dict()})
        else:
            rows = derive_limit_pool(bars_by_symbol, profiles)
        if req.as_of and capability == "limit.pool":
            visible = [r for r in rows if r["date"] == req.as_of[:10]]
        elif capability == "limit.pool":
            latest = max((r["date"] for r in rows), default="")
            visible = [r for r in rows if r["date"] == latest]
        else:
            visible = rows

        to_write = rows
        if req.persist and rows:
            if req.incremental and capability == "limit.pool":
                latest = store.derived_latest(
                    capability, rule_version=LIMIT_RULE_VERSION)
                to_write = [
                    r for r in rows
                    if str(r.get("date") or "")[:10]
                    > latest.get(str(r.get("symbol") or ""), "")
                ]
            written = store.upsert_derived(
                capability, to_write, rule_version=LIMIT_RULE_VERSION,
                source="local_derive") if to_write else 0
        else:
            written = 0
        skipped = len(rows) - len(to_write)
        counts: dict[str, int] = {}
        for row in visible:
            key = str(row.get("limitType") or row.get("board") or "unknown")
            counts[key] = counts.get(key, 0) + 1
        return {
            "ok": True,
            "capability": capability,
            "ruleVersion": LIMIT_RULE_VERSION,
            "asOf": req.as_of or (visible[0]["date"] if visible else ""),
            "symbols": len(bars_by_symbol),
            "missing": missing[:50],
            "rows": visible[:500],
            "counts": counts,
            "written": written,
            "skipped": skipped,
            "incremental": req.incremental,
            "summary": store.derived_summary(capability),
        }


    # --- P2b 文件导入 -------------------------------------------------------
    def _data_importer() -> FileImporter:
        importer = getattr(app.state, "data_importer", None)
        if importer is None:
            raise HTTPException(503, detail={
                "code": "DATA_LAYER_NOT_READY",
                "message": "文件导入未初始化：引擎还没完成启动，稍后重试",
            })
        return importer

    def _import_error(exc: FileImportError) -> HTTPException:
        return HTTPException(422, detail=exc.to_detail())

    @app.get("/api/data/import/specs")
    async def data_import_specs() -> dict[str, Any]:
        """可导入能力 + 必填/可选字段，前端据此渲染列映射。"""
        store = _data_store_or_503()
        return {
            "ok": True,
            "capabilities": supported_import_capabilities(),
            "summary": store.file_summary(),
        }

    @app.post("/api/data/import/preview")
    async def data_import_preview(req: DataImportReq) -> dict[str, Any]:
        """只读预览：解析表头、自动猜列、校验，不落库。"""
        importer = _data_importer()
        try:
            preview = await asyncio.to_thread(
                importer.preview, req.path, req.capability, req.mapping)
        except FileImportError as exc:
            raise _import_error(exc) from exc
        return {"ok": preview["ok"],
                "preview": {k: v for k, v in preview.items() if k != "records"}}

    @app.post("/api/data/import")
    async def data_import_commit(req: DataImportReq) -> dict[str, Any]:
        """按预览同一口径落库；校验失败返回 422 + 预览详情。"""
        importer = _data_importer()
        lock: asyncio.Lock = app.state.data_import_lock
        try:
            async with lock:
                result = await asyncio.to_thread(
                    importer.import_file, req.path, req.capability,
                    name=req.name, mapping=req.mapping)
        except FileImportError as exc:
            raise _import_error(exc) from exc
        return result

    @app.get("/api/data/import/datasets")
    async def data_import_datasets(capability: str = "",
                                   limit: int = 50) -> dict[str, Any]:
        store = _data_store_or_503()
        return {
            "ok": True,
            "datasets": store.file_datasets(
                capability=capability or None, limit=limit),
            "summary": store.file_summary(),
        }

    @app.get("/api/data/import/datasets/{dataset_id}/records")
    async def data_import_records(dataset_id: str,
                                  limit: int = 50) -> dict[str, Any]:
        store = _data_store_or_503()
        dataset = store.file_dataset(dataset_id)
        if dataset is None:
            raise HTTPException(404, detail={
                "code": "DATASET_NOT_FOUND", "message": "数据集不存在或已删除",
            })
        return {
            "ok": True, "dataset": dataset,
            "records": store.file_records(dataset_id, limit=limit),
        }

    @app.delete("/api/data/import/datasets/{dataset_id}")
    async def data_import_delete(dataset_id: str) -> dict[str, Any]:
        """删登记与解析行，同时清掉复制进 imports 的原文件。"""
        store = _data_store_or_503()
        lock: asyncio.Lock = app.state.data_import_lock
        async with lock:
            stored = store.delete_file_dataset(dataset_id)
        if stored is None:
            raise HTTPException(404, detail={
                "code": "DATASET_NOT_FOUND", "message": "数据集不存在或已删除",
            })
        try:
            Path(stored).unlink(missing_ok=True)
        except OSError as exc:  # 文件被占用不阻塞删登记
            logger.warning("删除导入原文件失败 %s：%s", stored, exc)
        return {"ok": True, "id": dataset_id}

    # --- P8 运维体检：容量 / 阻塞 / 冲突 / 已同步历史 -----------------------
    # 只读体检 + 显式清理。不在这里排定时任务：由界面或运维脚本按周/按月调用。
    @app.get("/api/local/ops/report")
    async def local_ops_report() -> dict[str, Any]:
        return await asyncio.to_thread(ops_report, _settings_db_path())

    @app.post("/api/local/ops/purge-synced")
    async def local_ops_purge_synced(req: OpsPurgeReq) -> dict[str, Any]:
        """清已同步历史（pending/failed/blocked 一行不动）。"""
        deleted = await asyncio.to_thread(
            purge_synced, _settings_db_path(), req.retention_days, req.keep_latest)
        return {"deleted": deleted}

    @app.post("/api/local/ops/purge-data-history")
    async def local_ops_purge_data_history(req: OpsDataPurgeReq) -> dict[str, Any]:
        """清数据层历史（探测 30 天 / 质量事件 90 天），矩阵与缺口结论不受影响。"""
        return await asyncio.to_thread(
            purge_data_history, _settings_db_path(),
            probe_days=req.probe_days, quality_days=req.quality_days)

    # --- 本地 outbox 状态（双模式账本同步）---------------------------------
    # 纯本地查询，不补传、不出网——单机模式也能看"有多少笔待补传"。
    # 真正的补传由在线模式的独立组件消费 /api/local/sync-outbox/pending。

    @app.get("/api/local/sync-outbox/stats")
    async def sync_outbox_stats(request: Request, business: int = 0,
                                order: int = 0,
                                linked_strategy_ids: str | None = None) -> dict[str, Any]:
        """补传队列计数。``order=1`` 只数成交回执、``business=1`` 只数业务事件——
        两条通路的进度分开显示，混在一起会把"建议改状态"误报成"成交待补传"。

        ``linked_strategy_ids``（逗号分隔，v11 数据域）：用于拆出"仅本机"条数。
        不传该参数时 ``local_only`` 恒为 0，调用方不关心数据域时语义不变；
        传空串表示"一条策略都没转存"，此时全部 pending 都是仅本机。
        """
        owner = get_owner_context(request)
        store: SyncOutboxStore = _state(app, "sync_outbox")
        linked = None if linked_strategy_ids is None else [
            s for s in linked_strategy_ids.split(",") if s.strip()
        ]
        result = store.stats(owner_scope=storage_scope(owner.owner_scope),
                             owner_id=sanitize_owner_id(owner.owner_id),
                             order_only=bool(order),
                             business_only=bool(business) and not bool(order),
                             linked_strategy_ids=linked)
        # 冲突数不分成交/业务口径：它属于下行通道，状态卡要能一直看到未解决数
        try:
            result["conflicts"] = await asyncio.to_thread(
                sync_pull.count_conflicts, _adopt_db_path(),
                owner_scope=storage_scope(owner.owner_scope),
                owner_id=sanitize_owner_id(owner.owner_id))
        except Exception:   # noqa: BLE001 - 统计失败不影响 outbox 主口径
            result["conflicts"] = 0
        return result

    @app.get("/api/local/sync-outbox/pending")
    async def sync_outbox_pending(request: Request, limit: int = 100,
                                  ready: int = 0, include_skipped: int = 0,
                                  include_blocked: int = 0,
                                  business: int = 0, order: int = 0,
                                  strategy_ids: str | None = None) -> dict[str, Any]:
        """待补传明细。``ready=1`` 只给退避窗口已到期的（补传通路用）。

        明细展示走默认全量：否则"失败 3 笔"的计数会因为窗口内不可见而对不上列表。
        ``include_skipped=1`` 额外带出已跳过的行（补传通路永远不带）；
        ``include_blocked=1`` 额外带出被阻塞的行（403 归属错配，等人工解除）。
        ``order=1`` 只给成交回执（``business=1`` 只给业务事件）：两条补传通路的
        请求体契约不同，混在一批里发出去会被云端整批拒。
        ``strategy_ids``（逗号分隔）是补传白名单：只返回这些策略的回执；
        传空串 = 没有策略可上传，直接返回空（数据域隔离的硬边界）。
        """
        owner = get_owner_context(request)
        store: SyncOutboxStore = _state(app, "sync_outbox")
        only = None if strategy_ids is None else [
            s for s in strategy_ids.split(",") if s.strip()
        ]
        rows = store.pending(owner_scope=storage_scope(owner.owner_scope),
                             owner_id=sanitize_owner_id(owner.owner_id),
                             limit=limit, ready_only=bool(ready),
                             include_skipped=bool(include_skipped),
                             include_blocked=bool(include_blocked),
                             business_only=bool(business) and not bool(order),
                             order_only=bool(order),
                             strategy_ids=only)
        return {"items": rows, "count": len(rows)}

    @app.post("/api/local/sync-outbox/refresh")
    async def sync_outbox_refresh(request: Request, limit: int = 100) -> dict[str, Any]:
        """补传前刷新成交真值：对本账号 pending 事件逐笔查券商，回填 state/成交价量。

        只查本机交易通道（FQGate/guling），不访问云端——单机零出网约束不变。
        查不到的单保持 submitted_unconfirmed（绝不猜成"没成交"），下次刷新再试。
        """
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        store: SyncOutboxStore = _state(app, "sync_outbox")
        rows = store.pending(owner_scope=scope, owner_id=owner_id, limit=limit)
        refreshed = 0
        filled = 0
        for row in rows:
            # 撤单事件的 state=cancelled 来自成功的撤单调用，是权威状态；
            # 不能用 query_order(wanted=0) 的回执覆盖——那会把撤单误判成 partially_filled。
            if row["event_type"] == EVENT_ORDER_CANCELLED:
                continue
            coid = row["client_order_id"]
            channel = row["channel"] or "guling"
            try:
                payload = json.loads(row["payload_json"] or "{}")
            except (TypeError, ValueError):
                payload = {}
            wanted = int(payload.get("qty") or 0)
            try:
                client = _read_client(app, channel)
                result = (await client.query_order(client_order_id=coid)).as_dict()
                broker_payload = result.get("data") if result.get("ok") else None
                unconfirmed = bool(result.get("unconfirmed"))
                broker_error = None if unconfirmed or result.get("ok") else str(
                    result.get("message") or result.get("code") or "查询失败")
                truth = resolve_order_truth(
                    broker_payload, client_order_id=coid, wanted_qty=wanted,
                    request_unconfirmed=unconfirmed, broker_error=broker_error)

                # fqgate 的 query_order 只查"在飞委托"(cmd_qu_weituo)，已成交单会从
                # 列表消失、matched=[] 但仍 ok=True——必须额外查成交明细(cmd_qu_chengjiao)。
                # 两个来源都试：任一命中且是成交终态就采用，绝不把"在飞查不到"当成没成交。
                if channel == "fqgate" and truth["state"] not in ("filled", "partially_filled"):
                    try:
                        f = (await client.orders_filled()).as_dict()
                        if f.get("ok") and f.get("data") is not None:
                            fill_row = find_in_rows(f.get("data"), coid)
                            if fill_row is not None:
                                fill_truth = resolve_order_truth(
                                    {"list": [fill_row]}, client_order_id=coid,
                                    wanted_qty=wanted)
                                # 成交明细命中优先（它是真值；在飞委托只是缓存快照）
                                if fill_truth["state"] in ("filled", "partially_filled"):
                                    truth = fill_truth
                    except Exception:  # noqa: BLE001 - 成交明细查询失败保留在飞结果
                        logger.debug("outbox 成交明细查询失败 coid=%s", coid)
                if truth["found"]:
                    patch = {
                        "state": truth["state"],
                        "fill_price": truth["avg_price"],
                        "fill_qty": truth["filled_qty"],
                        "truth_as_of": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                    }
                    if store.update_payload(row["id"], patch):
                        refreshed += 1
                    if truth["state"] in ("filled", "partially_filled"):
                        filled += 1
            except Exception as exc:  # noqa: BLE001 - 单笔查询失败不影响整批刷新
                logger.debug("outbox 刷新单笔失败 coid=%s：%s", coid, exc)
        return {"scanned": len(rows), "refreshed": refreshed, "filled": filled}

    @app.post("/api/local/sync-outbox/ack")
    async def sync_outbox_ack(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        """前端把已成功补传到 Java 的 entryId 回传确认，标记本地 outbox 已同步。

        只接受属于当前 owner 的 entryId——防止 A 账号 ack 掉 B 账号的待补传项。
        """
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        ids = payload.get("entry_ids") if isinstance(payload, dict) else None
        if not isinstance(ids, list):
            raise HTTPException(400, "entry_ids 必须是数组")
        store: SyncOutboxStore = _state(app, "sync_outbox")
        conn_ids = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                                    limit=10000)}
        confirmed = 0
        for entry_id in ids:
            if entry_id in conn_ids:
                if store.mark_synced(str(entry_id)):
                    confirmed += 1
        return {"confirmed": confirmed, "requested": len(ids)}

    @app.post("/api/local/sync-outbox/fail")
    async def sync_outbox_fail(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        """补传失败回写：attempts+1 并按指数退避写 next_retry_at（1/3/9/27/60 分钟）。

        云端不可达时前端无从 ack，只能把"这批没进账本"回报给本地队列；没有这一步
        失败计数永远是 0、退避也无从谈起（此前 mark_failed 只在测试里被调用）。
        只接受属于当前 owner 的 entryId，与 ack 同款校验。

        ``http_status=403``（或 ``error_code=OWNER_MISMATCH``）走阻塞分支：
        归属/租户错配不会因等待自愈，记失败只会让在线窗口每 3 分钟重推同一批、
        污染失败计数，因此置 blocked、不累加 attempts、不退避，等人工解除。

        ``retry_after``（秒）来自云端 Retry-After：与本地指数退避取较大者，
        429/503 要求"X 秒后再来"时不会按 1 分钟硬撞。
        """
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        ids = payload.get("entry_ids") if isinstance(payload, dict) else None
        if not isinstance(ids, list):
            raise HTTPException(400, "entry_ids 必须是数组")
        error = str(payload.get("error") or "补传失败")
        status = int(payload.get("http_status") or 0)
        code = str(payload.get("error_code") or "")
        try:
            retry_after = int(payload.get("retry_after") or 0) or None
        except (TypeError, ValueError):
            retry_after = None
        store: SyncOutboxStore = _state(app, "sync_outbox")
        mine = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                               limit=10000)}
        hit = [str(i) for i in ids if str(i) in mine]
        if status == 403 or code == "OWNER_MISMATCH":
            blocked = await asyncio.to_thread(store.mark_blocked, hit, error)
            return {"blocked": blocked, "marked": 0, "requested": len(ids),
                    **store.stats(owner_scope=scope, owner_id=owner_id)}
        marked = await asyncio.to_thread(store.mark_failed_many, hit, error, retry_after)
        return {"marked": marked, "requested": len(ids),
                **store.stats(owner_scope=scope, owner_id=owner_id)}

    @app.post("/api/local/sync-outbox/unblock")
    async def sync_outbox_unblock(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        """解除阻塞（IF-16）：blocked 态的唯一出口，纯本机动作，云端不参与。

        只接受属于当前 owner 的 entryId——否则会出现 A 账号替 B 账号解除阻塞、
        把他人待补传队列放回重试路径。解除只清状态位，不触发立即推送：真正入账
        仍要等下一轮取批被云端接受，避免一次点击把整批被拒事件重推一遍。
        未阻塞的行返回在 ``skipped`` 里（幂等：重复调用不报错）。
        """
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        ids = payload.get("entry_ids") if isinstance(payload, dict) else None
        if not isinstance(ids, list):
            raise HTTPException(400, "entry_ids 必须是数组")
        reason = str(payload.get("reason") or "")
        store: SyncOutboxStore = _state(app, "sync_outbox")
        rows = store.pending(owner_scope=scope, owner_id=owner_id, limit=10000,
                             include_skipped=True, include_blocked=True)
        blocked_ids = {r["id"] for r in rows if r["blocked_reason"]}
        hit = [str(i) for i in ids if str(i) in blocked_ids]
        # 字段名不能叫 skipped：stats 里也有 skipped（"手动跳过"计数），
        # 展开时会互相覆盖，前端会看到一个 0 而不是"被忽略的 id 列表"。
        not_blocked = [str(i) for i in ids if str(i) not in blocked_ids]
        unblocked = await asyncio.to_thread(store.unblock, hit)
        if hit:
            try:
                write_audit(_adopt_db_path(), audit_actor(scope, owner_id),
                            "unblock", "%d entries %s" % (len(hit), reason[:80]))
            except Exception as exc:   # noqa: BLE001 - 审计写失败不改解除结果
                logger.warning("解除阻塞审计写入失败：%s", exc)
        return {"ok": True, "unblocked": unblocked, "not_blocked": not_blocked,
                "requested": len(ids),
                **store.stats(owner_scope=scope, owner_id=owner_id)}

    # ---------------- 云端增量拉取与应用（P4 / IF-11 的本机落点） ----------------
    # 方向固定（C-02）：云端 /quant/sync/changes 由桌面端取，再交给本机应用；
    # 本机引擎不出网，也不接受云端回连 127.0.0.1。

    @app.get("/api/local/sync/cursor")
    async def sync_cursor_get(request: Request, stream: str = "advice") -> dict[str, Any]:
        """读本流游标（6.2.6.2 第 1 步）。游标按 owner 隔离，跨账号不共用。"""
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        if stream not in sync_pull.STREAMS:
            raise HTTPException(400, "未知 stream")
        last_seq = await asyncio.to_thread(
            sync_pull.cursor_of, _adopt_db_path(), stream,
            owner_scope=scope, owner_id=owner_id)
        return {"stream": stream, "lastSeq": last_seq}

    @app.post("/api/local/sync/apply")
    async def sync_apply(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        """应用一页云端变更：只写同步元数据与冲突，不动业务行（C-04）。

        整页在一个事务里应用，成功才推进游标；失败整体回滚、保持原 ``last_seq``，
        重放同一 seq 命中 ``server_seq`` 去重（AC-10）。
        """
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        stream = str(payload.get("stream") or "")
        if stream not in sync_pull.STREAMS:
            raise HTTPException(400, "未知 stream")
        items = payload.get("items")
        if not isinstance(items, list):
            raise HTTPException(400, "items 必须是数组")
        try:
            next_seq = int(payload.get("nextSeq") or 0)
        except (TypeError, ValueError):
            raise HTTPException(400, "nextSeq 必须是整数")
        result = await asyncio.to_thread(
            sync_pull.apply_changes, _adopt_db_path(), stream=stream, items=items,
            next_seq=next_seq, owner_scope=scope, owner_id=owner_id)
        if result["conflicts"]:
            try:
                write_audit(_adopt_db_path(), audit_actor(scope, owner_id),
                            "sync_conflict", f"{stream} 新增 {result['conflicts']} 条冲突")
            except Exception as exc:   # noqa: BLE001 - 审计失败不改应用结果
                logger.warning("拉取冲突审计写入失败：%s", exc)
        return {"ok": True, **result}

    @app.get("/api/local/sync/conflicts")
    async def sync_conflicts(request: Request, include_resolved: int = 0) -> dict[str, Any]:
        """当前归属内可见的冲突（6.2.7.9：未解决的要计入状态卡，不能隐藏）。"""
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        rows = await asyncio.to_thread(
            sync_pull.list_conflicts, _adopt_db_path(), owner_scope=scope,
            owner_id=owner_id, include_resolved=bool(include_resolved))
        return {"items": rows, "total": len(rows)}

    @app.post("/api/local/sync/conflicts/{conflict_id}/resolve")
    async def sync_conflict_resolve(request: Request, conflict_id: str,
                                    payload: dict[str, Any]) -> dict[str, Any]:
        """裁决一条冲突（保留本地 / 使用云端 / 另存副本），每次只处理一条并写审计。"""
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        resolution = str((payload or {}).get("resolution") or "")
        if resolution not in sync_pull.SYNC_RESOLUTIONS:
            raise HTTPException(400, "resolution 不在允许集合内")
        try:
            result = await asyncio.to_thread(
                sync_pull.resolve_conflict, _adopt_db_path(), conflict_id, resolution,
                owner_scope=scope, owner_id=owner_id, resolved_by=scope or "local")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        try:
            write_audit(_adopt_db_path(), audit_actor(scope, owner_id),
                        "sync_resolve", f"{conflict_id} {resolution}")
        except Exception as exc:   # noqa: BLE001
            logger.warning("裁决审计写入失败：%s", exc)
        return {**result, "conflicts": await asyncio.to_thread(
            sync_pull.count_conflicts, _adopt_db_path(),
            owner_scope=scope, owner_id=owner_id)}

    @app.post("/api/local/sync-outbox/skip")
    async def sync_outbox_skip(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        """跳过若干条：确实无法入账的脏回执不再参与每轮重试，失败计数不再被刷高。

        只接受属于当前 owner 的 entryId；skip_reason 留痕，前端可一键恢复。
        """
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        ids = payload.get("entry_ids") if isinstance(payload, dict) else None
        if not isinstance(ids, list):
            raise HTTPException(400, "entry_ids 必须是数组")
        reason = str(payload.get("reason") or "用户跳过")
        store: SyncOutboxStore = _state(app, "sync_outbox")
        mine = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                               limit=10000, include_skipped=True)}
        hit = [str(i) for i in ids if str(i) in mine]
        skipped = await asyncio.to_thread(store.mark_skipped, hit, reason)
        return {"skipped": skipped, "requested": len(ids),
                **store.stats(owner_scope=scope, owner_id=owner_id)}

    @app.post("/api/local/sync-outbox/unskip")
    async def sync_outbox_unskip(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
        """恢复被跳过的条目：回到普通待补传，下一轮补传就会带上。"""
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        ids = payload.get("entry_ids") if isinstance(payload, dict) else None
        if not isinstance(ids, list):
            raise HTTPException(400, "entry_ids 必须是数组")
        store: SyncOutboxStore = _state(app, "sync_outbox")
        mine = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                               limit=10000, include_skipped=True)}
        hit = [str(i) for i in ids if str(i) in mine]
        restored = await asyncio.to_thread(store.unskip, hit)
        return {"restored": restored, "requested": len(ids),
                **store.stats(owner_scope=scope, owner_id=owner_id)}

    @app.post("/api/local/sync-outbox/purge-synced")
    async def sync_outbox_purge_synced(request: Request, retention_days: int = 30,
                                       keep_latest: int = 2000) -> dict[str, Any]:
        """清理已同步的 outbox 历史（不碰待补传事件，只清当前账号的行）。

        桌面端长期在线会不断 ack，``synced_at`` 非空的行只增不减。补传成功后由前端
        顺带调用；纯本地 housekeeping，不出网。owner 隔离与 ack/fail 同款——
        A 账号触发清理不动 B 账号的本地追溯窗口。
        """
        owner = get_owner_context(request)
        scope = storage_scope(owner.owner_scope)
        owner_id = sanitize_owner_id(owner.owner_id)
        store: SyncOutboxStore = _state(app, "sync_outbox")
        deleted = await asyncio.to_thread(
            store.purge_synced, retention_days=retention_days, keep_latest=keep_latest,
            owner_scope=scope, owner_id=owner_id)
        return {"deleted": deleted,
                **store.stats(owner_scope=scope, owner_id=owner_id)}

    # --- 行情（FQGate 直连） -------------------------------------------------

    @app.get("/api/market/health")
    async def market_health() -> dict[str, Any]:
        """行情健康是状态查询，不是失败：FQGate 不可达时返回 online=false 而不是 500。

        红线条：界面必须能说「行情不可用」。抛 500 只会让前端拿到一句
        Internal Server Error，既分不清是引擎挂了还是行情源没启动，
        也容易让调用方回退到演示数据。
        """
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            data = await fqgate.health()
        except FQGateUnavailable as exc:
            return {"online": False, "error": str(exc), "base_url": fqgate.base_url}
        if not isinstance(data, dict):
            data = {"raw": data}
        data.setdefault("online", True)
        data.setdefault("base_url", fqgate.base_url)
        return data

    @app.post("/api/market/quote")
    async def market_quote(req: QuoteRequest) -> dict[str, Any]:
        market: MarketService = _state(app, "market")
        try:
            source, data = await market.quote(req.securities, req.market_group)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if isinstance(data, dict):
            data["_source"] = source
        return data

    @app.post("/api/market/klines")
    async def market_klines(req: KlinesRequest) -> dict[str, Any]:
        market: MarketService = _state(app, "market")
        try:
            source, rows = await market.klines(
                req.market, req.code, count=req.count,
                start_date=req.start_date, end_date=req.end_date,
                interval=req.interval, adjust=req.adjust)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"market": req.market, "code": req.code, "count": len(rows),
                "klines": rows, "source": source}

        # --- AI 推理（蒸馏模型 / 规则基线） ---------------------------------------

    @app.post("/api/ai/predict")
    async def ai_predict(req: AIPredictRequest) -> dict[str, Any]:
        ai: AIEngine = _state(app, "ai")
        try:
            return await ai.predict(
                req.market, req.code, count=req.count, horizon=req.horizon,
                base_pct=req.base_pct,
            )
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/ai/risk-scan")
    async def ai_risk_scan(req: AIRiskScanRequest) -> dict[str, Any]:
        """批量风险扫描：一组标的的风险分 + 仓位建议（业务闭环入口）。

        与 /api/ai/predict 的区别：那个是单标的全量推理，这个是**面向持仓组合**
        的批量扫描，并给出组合层面的汇总（最高风险标的、建议总仓位）。
        风险模型未启用时返回 ``enabled=false``，由前端自行隐藏面板。
        """
        ai: AIEngine = _state(app, "ai")
        if ai.risk_predictor is None:
            return {"enabled": False, "items": [],
                    "message": "风险预警模型未启用（QD_AI_RISK_MODEL 缺失或 lightgbm 未装）"}
        symbols = [s for s in req.symbols if s.strip()][: req.max_symbols]
        items: list[dict[str, Any]] = []
        failed: list[str] = []
        for sym in symbols:
            parts = _split_symbol(sym)
            if parts is None:
                failed.append(sym)
                continue
            mkt, code = parts
            try:
                res = await ai.predict(mkt, code, base_pct=req.base_pct)
            except Exception as exc:  # noqa: BLE001
                logger.warning("风险扫描 %s 失败：%s", sym, exc)
                failed.append(sym)
                continue
            if "risk_prob" not in res:
                failed.append(sym)
                continue
            items.append({
                "symbol": f"{mkt}{code}",
                "risk_prob": res["risk_prob"],
                "risk_level": res["risk_level"],
                "risk_label": res["risk_label"],
                "risk_horizon": res.get("risk_horizon"),
                "risk_thr": res.get("risk_thr"),
                "position_pct": res.get("position_pct"),
                "position_multiplier": res.get("position_multiplier"),
                "position_action": res.get("position_action"),
                "alert_level": res.get("alert_level"),
                "evidence": res.get("evidence"),
            })
        items.sort(key=lambda d: d["risk_prob"], reverse=True)
        summary: dict[str, Any] = {
            "scanned": len(items),
            "failed": failed,
            "worst": items[0]["symbol"] if items else None,
            "worst_level": items[0]["risk_level"] if items else None,
            "alert_count": sum(1 for d in items if d.get("alert_level") != "none"),
            # 组合层面：按各标的仓位建议乘数的均值给出总仓位参考
            "avg_position_pct": (round(sum(d["position_pct"] for d in items) / len(items), 2)
                                 if items else None),
        }
        return {"enabled": True, "items": items, "summary": summary,
                "caveat": ("风险模型只降低回撤、不产生超额收益"
                           "（32 只标的回撤改善 +5.39pp t=3.68；超额收益 -1.06pp 不显著），"
                           "且不输出买卖方向。不可作投资依据。")}

    @app.post("/api/market/trading-status")
    async def market_trading_status(req: TradingStatusRequest) -> dict[str, Any]:
        market: MarketService = _state(app, "market")
        try:
            source, data = await market.trading_status(req.market, req.code)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        return {"source": source, "data": data}

    @app.post("/api/market/depth")
    async def market_depth(req: DepthRequest) -> dict[str, Any]:
        market: MarketService = _state(app, "market")
        try:
            source, data = await market.depth(req.securities)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"source": source, "data": data}

    @app.post("/api/market/tick")
    async def market_tick(req: SecurityRequest) -> dict[str, Any]:
        market: MarketService = _state(app, "market")
        try:
            source, data = await market.tick(req.market, req.code)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        return {"source": source, "data": data}

    @app.post("/api/market/corporate-action")
    async def market_corporate_action(req: SecurityRequest) -> dict[str, Any]:
        market: MarketService = _state(app, "market")
        try:
            source, data = await market.corporate_action(req.market, req.code)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        return {"source": source, "data": data}

    @app.post("/api/market/intraday")
    async def market_intraday(req: SecurityRequest) -> dict[str, Any]:
        market: MarketService = _state(app, "market")
        try:
            source, data = await market.intraday(req.market, req.code)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        return {"source": source, "data": data}

    # --- 日历与目录（FQGate 直连） ------------------------------------------

    @app.post("/api/market/trading-days")
    async def market_trading_days(req: TradingDaysRequest) -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.trading_days(req.start_date, req.end_date)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/market/search-symbols")
    async def market_search_symbols(req: SearchSymbolsRequest) -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.search_symbols(req.pattern, req.need_market)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/market/complete-code")
    async def market_complete_code(req: CompleteCodeRequest) -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            if req.codes is not None:
                return await fqgate.complete_codes(req.codes)
            if req.code is None:
                raise HTTPException(400, "code 或 codes 必须提供其一")
            return await fqgate.complete_code(req.code)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/market/stock-cn")
    async def market_stock_cn(req: CatalogPageRequest) -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.stock_cn(req.limit, req.offset)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # --- 会话登录（FQGate 直连） --------------------------------------------

    @app.post("/api/market/login")
    async def market_login(req: LoginRequest) -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.login(req.username, req.password)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/market/cached-login")
    async def market_cached_login(req: CachedLoginRequest) -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.cached_login(req.client_path)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/market/qr/begin")
    async def market_qr_begin() -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.qr_begin()
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/market/qr/poll")
    async def market_qr_poll(req: QrPollRequest) -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.qr_poll(req.flow_id)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.delete("/api/market/session")
    async def market_logout() -> dict[str, Any]:
        fqgate: FQGateClient = _state(app, "fqgate")
        try:
            return await fqgate.logout()
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    # --- 账户与委托（经 relay 调 guling-trader） ------------------------------

    async def _query(fn) -> dict[str, Any]:
        """统一查询出口：离线→503，超时→504（超时=结果不可知，绝不静默重试）。"""
        try:
            result = await fn()
        except TraderOffline as exc:
            raise HTTPException(503, str(exc)) from exc
        except TraderTimeout as exc:
            raise HTTPException(504, str(exc)) from exc
        return result.as_dict()

    @app.get("/api/trader/balance")
    async def trader_balance(channel: str = "guling") -> dict[str, Any]:
        return await _query(_read_client(app, channel).balance)

    @app.get("/api/trader/position")
    async def trader_position(channel: str = "guling") -> dict[str, Any]:
        return await _query(_read_client(app, channel).position)

    @app.get("/api/trader/orders-active")
    async def trader_orders_active(channel: str = "guling") -> dict[str, Any]:
        return await _query(_read_client(app, channel).orders_active)

    @app.get("/api/trader/orders-filled")
    async def trader_orders_filled(channel: str = "guling") -> dict[str, Any]:
        return await _query(_read_client(app, channel).orders_filled)

    @app.get("/api/trader/watchlist")
    async def trader_watchlist(channel: str = "guling") -> dict[str, Any]:
        # fqgate 侧自选股属于行情账号（明确 unsupported），传 channel 就能看到真实原因，
        # 而不是继续拿 relay 的自选股冒充
        return await _query(_read_client(app, channel).watchlist)

    @app.get("/api/trader/accounts")
    async def trader_accounts(channel: str = "guling") -> dict[str, Any]:
        # fqgate 的 list_accounts 走插件交易通道的账户查询
        return await _query(_read_client(app, channel).list_accounts)

    @app.get("/api/trader/settlement")
    async def trader_settlement(date_range: str = "", channel: str = "guling") -> dict[str, Any]:
        # fqgate 侧 settlement 明确不支持（返回 failed + 原因），不做隐式兜底
        return await _query(lambda: _read_client(app, channel).settlement(date_range))

    @app.post("/api/trader/query-order")
    async def trader_query_order(req: QueryOrderRequest, channel: str = "guling") -> dict[str, Any]:
        if not req.client_order_id and not req.entrust_no:
            raise HTTPException(400, "client_order_id 与 entrust_no 至少给一个")
        return await _query(lambda: _read_client(app, channel).query_order(
            client_order_id=req.client_order_id, entrust_no=req.entrust_no,
            device_id=req.device_id))

    @app.get("/api/trader/tools")
    async def trader_tools(channel: str = "guling") -> dict[str, Any]:
        # fqgate 有自己的工具清单（只读查询命令 + 写操作），传 channel 才能看到对应后端能力
        return await _query(_read_client(app, channel).tools)

    @app.post("/api/trader/call")
    async def trader_call(payload: dict[str, Any]) -> dict[str, Any]:
        """透传只读方法（白名单限制，禁止由此路径下单）。"""
        method = str(payload.get("method", "")).strip()
        params = payload.get("params") or {}
        if not isinstance(params, dict):
            raise HTTPException(400, "params 必须是对象")
        if method not in READONLY_METHODS:
            raise HTTPException(403, f"只允许只读方法：{sorted(READONLY_METHODS)}")
        try:
            result = await _state(app, "trader").call(method, params)
        except TraderOffline as exc:
            raise HTTPException(503, str(exc)) from exc
        except TraderTimeout as exc:
            raise HTTPException(504, str(exc)) from exc
        return result.as_dict()

    # --- 下单 / 撤单（强制过风控闸门） ---------------------------------------

    @app.post("/api/order")
    async def place_order(req: OrderRequest,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        service: AdviceService = _state(app, "advice")
        advice = None
        if (req.advice_id or "").strip():
            advice = await service.get(req.advice_id.strip())
        decision = check_order_source(
            advice_id=req.advice_id, side=req.side, stock_no=req.stock_no, advice=advice)

        def _audit(action: str, target: str) -> None:
            try:
                write_audit(_state(app, "settings").data_dir / "quant_desk.sqlite3",
                            audit_actor(owner.owner_scope, owner.owner_id),
                            action, target)
            except Exception as exc:  # noqa: BLE001 - 审计写失败不能改变业务结论
                logger.warning("审计写入失败（%s）：%s", action, exc)

        if not decision.ok:
            _audit(decision.audit_action,
                   f"advice={req.advice_id or '-'} {req.side} {req.stock_no} x{req.amount}")
            raise HTTPException(decision.status, decision.to_detail())

        # 通道解析：默认 guling 与既有行为完全一致；fqgate 走插件交易并强制契约校验
        registry: ChannelRegistry = _state(app, "channel_registry")
        code_channel = (req.channel or "guling").strip().lower()
        entry = registry.get(code_channel)
        if entry is None:
            _audit("order_blocked_unknown_channel",
                   f"channel={req.channel} advice={req.advice_id or '-'} "
                   f"{req.side} {req.stock_no} x{req.amount}")
            raise HTTPException(400, f"未知通道 {req.channel!r}；可用："
                                     f"{sorted(e.spec.code for e in registry.all_entries())}")

        coid = (req.client_order_id or "").strip() or new_client_order_id()

        if entry.spec.code in CONTRACT_GATE_ENFORCED:
            # fqgate 通道硬约束：插件交易只支持限价单，必须带价（fqgate_trade.py:452-473）
            otype = (req.order_type or "").strip().upper()
            if otype not in ("LIMIT", ""):
                _audit("order_blocked_unsupported_type",
                       f"channel={code_channel} advice={req.advice_id or '-'} "
                       f"{req.side} {req.stock_no} x{req.amount} order_type={otype}")
                raise HTTPException(400, {
                    "code": "unsupported_order_type",
                    "message": f"通道 {code_channel} 只支持限价单（LIMIT），收到 {otype}；"
                               f"IOC 等市价类指令请走 guling 通道",
                    "violations": [f"order_type_not_supported: {otype}"],
                })
            if req.price is None:
                _audit("order_blocked_no_price",
                       f"channel={code_channel} advice={req.advice_id or '-'} "
                       f"{req.side} {req.stock_no} x{req.amount}")
                raise HTTPException(400, {
                    "code": "price_required",
                    "message": f"通道 {code_channel} 必须带 price（插件交易只支持限价单，不猜价格）",
                    "violations": ["price_missing"],
                })
            try:
                price_arg: Any = format(Decimal(str(req.price)), "f")
            except (ArithmeticError, ValueError):
                price_arg = req.price
            verdict = entry.contract_gate.check_order(
                operation=req.side, idempotency_key=coid,
                market=infer_market(req.stock_no) or None,
                code=req.stock_no, price=price_arg, amount=str(int(req.amount)))
            if not verdict.ok:
                _audit("order_blocked_contract",
                       f"channel={code_channel} advice={req.advice_id or '-'} "
                       f"{req.side} {req.stock_no} x{req.amount} "
                       f"violations={';'.join(verdict.violations)}")
                raise HTTPException(400, {
                    "code": verdict.code,
                    "message": verdict.message,
                    "violations": verdict.violations,
                })

        trader: TraderClient = _state(app, "trader")
        client: Any = (_state(app, "fqgate_trade") if code_channel == "fqgate" else trader)
        # W2-4：发单前抓一份该标的的仓位快照，回执才能算"这笔让仓位变了多少"。
        # 抓不到不算错——回执会明说"缺发单前快照，算不出持仓变化"。
        position_before: dict[str, Any] | None = None
        if req.advice_id:
            try:
                position_before = position_view(
                    (await client.position()).data, req.stock_no)
            except Exception as exc:  # noqa: BLE001 - 快照失败不能阻断下单
                logger.info("发单前仓位快照失败（%s/%s）：%s", code_channel, req.stock_no, exc)
        fn = client.buy if req.side == "buy" else client.sell
        try:
            result = await fn(req.stock_no, req.amount, req.price,
                              order_type=("LIMIT" if code_channel == "fqgate"
                                          else req.order_type),
                              client_order_id=coid,
                              device_id=req.device_id)
        except TraderOffline as exc:
            raise HTTPException(503, str(exc)) from exc
        except TraderTimeout as exc:
            raise HTTPException(504, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        data = result.as_dict()
        data["channel"] = code_channel
        if result.ok and req.advice_id:
            # 回执记的委托号必须是真正发出去的那个：优先回执回显值，兜底本次生成的 coid
            placed_coid = (
                data.get("data", {}).get("client_order_id")
                if isinstance(data.get("data"), dict) else None) or coid
            try:
                await _state(app, "advice").mark_executed(
                    req.advice_id, placed_coid or "unknown")
            except AdviceStateError as exc:
                logger.warning("关联建议 %s 标记 executed 失败：%s",
                               req.advice_id, exc)
            if placed_coid:
                try:
                    _state(app, "receipts").record_placement(
                        req.advice_id, placed_coid, position_before,
                        channel=code_channel)
                except Exception as exc:  # noqa: BLE001 - 快照落盘失败不影响下单结果
                    logger.warning("回执快照写入失败（%s）：%s", req.advice_id, exc)
            data["advice_id"] = req.advice_id
            _audit("order_placed",
                   f"advice={req.advice_id} channel={code_channel} "
                   f"client_order_id={placed_coid or '-'} "
                   f"{req.side} {req.stock_no} x{req.amount}")
            # 双模式账本同步：入本地 outbox（未确认单也入队，补传时按查询真值处理）
            # strategy_id 决定这笔能不能上云：反查不到就留空，按仅本机处理。
            _enqueue_sync_order(
                app, owner=owner, client_order_id=placed_coid or coid,
                symbol=req.stock_no, side=req.side, qty=int(req.amount),
                price=req.price, channel=code_channel, advice_id=req.advice_id,
                source="web", strategy_id=_strategy_id_of_advice(app, req.advice_id))
        return data

    @app.post("/api/order/channel")
    async def place_order_channel(req: ChannelOrderRequest, request: Request,
                                  owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """程序化下单入口（Java 自动信号 → quant-desk 通道）。

        与 ``/api/order`` 的分工：
        - ``/api/order``：人 / Agent 下单，必须带 ``advice_id``（每笔可追溯到已确认建议）；
        - 本端点：策略自动信号，没有建议记录，改用 ``X-Channel-Token`` 共享令牌鉴权。

        **闸门一个都不少**：令牌未配置（``QD_CHANNEL_TOKEN`` 为空）直接 503（fail-closed）；
        通道只开 ``fqgate``；只允许限价单且必须带价；RiskGate 在 ``FQGateTradeClient._order``
        内执行（`app.state.fqgate_trade` 已注入 ``risk``）。
        """
        settings = _state(app, "settings")
        decision = check_channel_order_access(
            expected_token=getattr(settings.api, "channel_token", ""),
            provided_token=request.headers.get("X-Channel-Token"),
            channel=req.channel, order_type=req.order_type, price=req.price)
        actor = audit_actor(owner.owner_scope, owner.owner_id)
        db = settings.data_dir / "quant_desk.sqlite3"

        def _audit(action: str, target: str) -> None:
            try:
                write_audit(db, actor, action, target)
            except Exception as exc:  # noqa: BLE001 - 审计失败不能改变业务结论
                logger.warning("程序化下单审计写入失败（%s）：%s", action, exc)

        if not decision.ok:
            _audit(decision.audit_action,
                   f"channel={req.channel} {req.side} {req.stock_no} x{req.amount}")
            raise HTTPException(decision.status, decision.to_detail())

        client: FQGateTradeClient = _state(app, "fqgate_trade")
        coid = (req.client_order_id or "").strip() or new_client_order_id()
        # 契约校验（F3 修复）：不再只对外报 contract_gate_ready，下单前真跑一遍该通道契约。
        # price / amount 按通道要求的类型喂（fqgate 要 ASCII 十进制字符串）。
        registry: ChannelRegistry | None = getattr(app.state, "channel_registry", None)
        entry = registry.get(req.channel) if registry is not None else None
        if entry is not None:
            try:
                price_arg: Any = format(Decimal(str(req.price)), "f")
            except (ArithmeticError, ValueError):
                price_arg = req.price  # 非法价格交给客户端报精确错误
            verdict = entry.contract_gate.check_order(
                operation=req.side, idempotency_key=coid,
                market=infer_market(req.stock_no) or None,
                code=req.stock_no, price=price_arg, amount=str(int(req.amount)))
            if not verdict.ok:
                _audit("channel_order_blocked_contract",
                       f"channel={req.channel} {req.side} {req.stock_no} x{req.amount} "
                       f"violations={';'.join(verdict.violations)}")
                raise HTTPException(400, {
                    "code": verdict.code,
                    "message": verdict.message,
                    "violations": verdict.violations,
                })

        fn = client.buy if req.side == "buy" else client.sell
        try:
            result = await fn(req.stock_no, req.amount, req.price,
                              order_type="LIMIT", client_order_id=coid,
                              device_id=req.device_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        data = result.as_dict()
        data["channel"] = req.channel
        _audit("channel_order_placed" if result.ok else "channel_order_rejected",
               f"channel={req.channel} {req.side} {req.stock_no} x{req.amount} "
               f"cid={req.client_order_id or '-'} code={data.get('code') or '-'}")
        if result.ok:
            # 程序化单同样入 outbox；即使在线模式由 Java 下发，本地也留一份
            # 待补传账（供对账双写核对，避免 Java 账本单点丢失）。
            placed_coid = (
                data.get("data", {}).get("client_order_id")
                if isinstance(data.get("data"), dict) else None) or coid
            _enqueue_sync_order(
                app, owner=owner, client_order_id=placed_coid,
                symbol=req.stock_no, side=req.side, qty=int(req.amount),
                price=req.price, channel=req.channel,
                source="channel", strategy_id=(req.strategy_id or ""))
        return data

    @app.post("/api/order/cancel")
    async def cancel_order(req: CancelRequest,
                           owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """撤单（按通道分支）。

        撤单是**减小敞口**，因此不像下单那样要求 advice；但通道契约必须先过：
        fqgate 撤单必带 ``security{market,code}``（`fqgate_trade.py:519-543`），
        缺了宁可 400，也不猜代码——猜错市场码会撤到别的票上。
        """
        settings = _state(app, "settings")
        registry: ChannelRegistry = _state(app, "channel_registry")
        code_channel = (req.channel or "guling").strip().lower()
        entry = registry.get(code_channel)
        if entry is None:
            raise HTTPException(400, f"未知通道 {req.channel!r}；可用："
                                     f"{sorted(e.spec.code for e in registry.all_entries())}")

        security = None
        if (req.market or "").strip() or (req.code or "").strip():
            security = {"market": (req.market or "").strip(), "code": (req.code or "").strip()}

        def _audit(action: str, target: str) -> None:
            try:
                write_audit(settings.data_dir / "quant_desk.sqlite3",
                            audit_actor(owner.owner_scope, owner.owner_id), action, target)
            except Exception as exc:  # noqa: BLE001 - 审计失败不改变业务结论
                logger.warning("审计写入失败（%s）：%s", action, exc)

        verdict = entry.contract_gate.check_cancel(
            order_ref=(req.entrust_no or "").strip(), security=security)
        if not verdict.ok:
            _audit("order_cancel_blocked_contract",
                   f"channel={code_channel} entrust={req.entrust_no or '-'} "
                   f"violations={';'.join(verdict.violations)}")
            raise HTTPException(400, {
                "code": verdict.code,
                "message": verdict.message,
                "violations": verdict.violations,
            })

        if code_channel == "fqgate":
            client: FQGateTradeClient = _state(app, "fqgate_trade")
            result = await client.cancel(req.entrust_no,
                                        client_order_id=req.client_order_id,
                                        device_id=req.device_id, security=security)
        else:
            try:
                result = await _state(app, "trader").cancel(
                    req.entrust_no, client_order_id=req.client_order_id,
                    device_id=req.device_id)
            except TraderOffline as exc:
                raise HTTPException(503, str(exc)) from exc
            except TraderTimeout as exc:
                raise HTTPException(504, str(exc)) from exc
        data = result.as_dict()
        data["channel"] = code_channel
        _audit("order_cancelled" if result.ok else "order_cancel_rejected",
               f"channel={code_channel} entrust={req.entrust_no} "
               f"cid={req.client_order_id or '-'} code={data.get('code') or '-'}")
        if result.ok and (req.client_order_id or "").strip():
            # 只有带原单 coid 的撤单才能关联到 Java 账本里的委托行（不能生成新 coid），
            # 否则 fqgate 会新造一个 clientRequestId，补传时匹配不到原单、反而像幽灵单。
            _enqueue_sync_order(
                app, owner=owner, client_order_id=req.client_order_id.strip(),
                symbol=(req.code or "").strip(), side="", qty=0, price=None,
                channel=code_channel, state="cancelled", source="cancel",
                event_type=EVENT_ORDER_CANCELLED)
        return data

    @app.post("/api/order/confirm-external-cancel")
    async def confirm_external_cancel(req: ConfirmExternalCancelRequest) -> dict[str, Any]:
        """两步确认撤单（本地 GUI 券商撤未登记单时必须）。

        与普通撤单的区别：当受控端返回 ``need_confirm`` 时，需带上它给的
        ``confirmation_token`` 再调一次才真正撤掉。此处不过风控闸门——
        撤单是减少风险敞口，不是新增。
        """
        try:
            result = await _state(app, "trader").confirm_external_cancel(
                req.confirmation_token, entrust_no=req.entrust_no,
                client_order_id=req.client_order_id, device_id=req.device_id)
        except TraderOffline as exc:
            raise HTTPException(503, str(exc)) from exc
        except TraderTimeout as exc:
            raise HTTPException(504, str(exc)) from exc
        return result.as_dict()

    @app.post("/api/trader/switch-account")
    async def switch_account(req: SwitchAccountRequest) -> dict[str, Any]:
        """切换当前操作的资金账号（多账户受控端）。不过风控闸门。"""
        try:
            result = await _state(app, "trader").switch_account(
                req.slot, device_id=req.device_id)
        except TraderOffline as exc:
            raise HTTPException(503, str(exc)) from exc
        except TraderTimeout as exc:
            raise HTTPException(504, str(exc)) from exc
        return result.as_dict()

    # --- 多账户管理（方案 4.9）---------------------------------------------

    @app.get("/api/accounts")
    async def accounts_list() -> dict[str, Any]:
        """账户列表 + 当前账户。"""
        svc: AccountService = _state(app, "accounts")
        current = svc.current
        return {
            "current_slot": svc.state.current_slot,
            "current": asdict(current) if current else None,
            "accounts": [asdict(a) for a in svc.list()],
        }

    @app.post("/api/accounts")
    async def account_create(req: dict[str, Any]) -> dict[str, Any]:
        """添加账户。slot 对应 guling-trader 的账号序号。"""
        try:
            account = Account(
                slot=int(req["slot"]),
                name=str(req.get("name", "")),
                broker=str(req.get("broker", "")),
                account_no=str(req.get("account_no", "")),
                enabled=bool(req.get("enabled", True)),
                capital=float(req.get("capital", 0.0) or 0.0))
        except (KeyError, ValueError, TypeError) as exc:
            raise HTTPException(400, f"参数错误：{exc}") from exc
        try:
            created = _state(app, "accounts").add(account)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return asdict(created)

    @app.put("/api/accounts/{slot}")
    async def account_update(slot: int, req: dict[str, Any]) -> dict[str, Any]:
        updated = _state(app, "accounts").update(slot, **req)
        if updated is None:
            raise HTTPException(404, f"账户 slot {slot} 不存在")
        return asdict(updated)

    @app.delete("/api/accounts/{slot}")
    async def account_delete(slot: int) -> dict[str, Any]:
        ok = _state(app, "accounts").delete(slot)
        if not ok:
            raise HTTPException(404, f"账户 slot {slot} 不存在")
        return {"deleted": slot}

    @app.post("/api/accounts/{slot}/switch")
    async def account_switch(slot: int) -> dict[str, Any]:
        """安全切换账户：检查在飞委托和待确认建议后才切换。"""
        try:
            result = await _state(app, "accounts").switch(
                slot, _state(app, "trader"), _state(app, "advice"))
        except SwitchBlockedError as exc:
            raise HTTPException(409, str(exc)) from exc
        except TraderOffline as exc:
            raise HTTPException(503, str(exc)) from exc
        except TraderTimeout as exc:
            raise HTTPException(504, str(exc)) from exc
        return result

    # --- 回测 ---------------------------------------------------------------

    @app.get("/api/backtest/strategies")
    async def backtest_strategies() -> dict[str, Any]:
        return {"strategies": list(STRATEGIES)}

    @app.post("/api/backtest")
    async def backtest(req: BacktestRequest) -> dict[str, Any]:
        if req.strategy not in STRATEGIES:
            raise HTTPException(400, f"未知策略，可选：{list(STRATEGIES)}")
        try:
            klines = await _strict_backtest_klines(
                app, req.market, req.code, req.count,
                interval=req.interval, adjust=req.adjust)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if not klines:
            raise HTTPException(404, "行情源未返回 K 线数据")
        try:
            return await asyncio.to_thread(
                run_backtest, klines, strategy=req.strategy,
                cash=req.cash, commission=req.commission, **req.params)
        except BacktestUnavailable as exc:
            raise HTTPException(501, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/backtest/portfolio")
    async def backtest_portfolio(req: PortfolioBacktestRequest) -> dict[str, Any]:
        """组合级回测：多标的，输出组合净值、相关性、资金分配。"""
        if req.strategy not in STRATEGIES:
            raise HTTPException(400, f"未知策略，可选：{list(STRATEGIES)}")
        klines_by_symbol: dict[str, list] = {}
        weights: dict[str, float] = {}
        for sym in req.symbols:
            key = f"{sym.market}{sym.code}"
            try:
                rows = await _strict_backtest_klines(
                    app, sym.market, sym.code, req.count,
                    interval=req.interval, adjust=req.adjust)
            except MarketUnavailable as exc:
                raise HTTPException(503, str(exc)) from exc
            if not rows:
                raise HTTPException(404, f"{key} 未返回 K 线数据")
            klines_by_symbol[key] = rows
            weights[key] = sym.weight
        try:
            return await asyncio.to_thread(
                run_portfolio_backtest, klines_by_symbol, weights,
                strategy=req.strategy, cash=req.cash,
                commission=req.commission, **req.params)
        except BacktestUnavailable as exc:
            raise HTTPException(501, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/backtest/overfit")
    async def backtest_overfit(req: BacktestRequest) -> dict[str, Any]:
        """过拟合检测：样本内/样本外分割。"""
        try:
            klines = await _strict_backtest_klines(
                app, req.market, req.code, req.count,
                interval=req.interval, adjust=req.adjust)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        try:
            return await asyncio.to_thread(
                detect_overfitting, klines, strategy=req.strategy,
                cash=req.cash, commission=req.commission, **req.params)
        except BacktestUnavailable as exc:
            raise HTTPException(501, str(exc)) from exc

    @app.post("/api/backtest/sweep")
    async def backtest_sweep(req: BacktestRequest) -> dict[str, Any]:
        """参数扫描：网格搜索关键参数。"""
        try:
            klines = await _strict_backtest_klines(
                app, req.market, req.code, req.count,
                interval=req.interval, adjust=req.adjust)
        except MarketUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        grid = req.params.get("grid") if req.params else None
        try:
            results = await asyncio.to_thread(
                run_param_sweep, klines, strategy=req.strategy,
                cash=req.cash, commission=req.commission,
                param_grid=grid)
            return {"count": len(results), "results": results}
        except BacktestUnavailable as exc:
            raise HTTPException(501, str(exc)) from exc

    # --- 建议台账（方案 4.2）-----------------------------------------------

    @app.post("/api/advice")
    async def advice_create(req: AdviceCreate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """创建建议（MCP / Agent / Web 调用）。落库后返回完整记录。"""
        advice = await _state(app, "advice").create(
            req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return advice.model_dump()

    @app.get("/api/advice")
    async def advice_list(date: str | None = None,
                          status: str | None = None,
                          symbol: str | None = None,
                          reject_reason: str | None = None,
                          with_outcome: bool = False,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """建议列表。可按 date / status / symbol / reject_reason 过滤。

        ``with_outcome=true`` 时每条带 ``outcome``（台账的 T+5 结算列）；
        没有结算的条目 ``outcome`` 为 null——前端必须显示"待结算"，不能显示空/0。
        """
        service: AdviceService = _state(app, "advice")
        items = await service.list(
            date=date, status=status, symbol=symbol, reject_reason=reject_reason,
            owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        payload = [a.model_dump() for a in items]
        if with_outcome and payload:
            outcomes = await service.outcomes_for([a.id for a in items])
            for row in payload:
                found = outcomes.get(row["id"])
                row["outcome"] = found.model_dump() if found else None
        return {"count": len(items), "items": payload}

    @app.get("/api/advice/stats")
    async def advice_stats(period: str = "week",
                           owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """周/月统计：胜率、采纳率、结算数。"""
        if period not in ("week", "month"):
            raise HTTPException(400, "period 必须是 week 或 month")
        stats = await _state(app, "advice").stats(
            period, owner_scope=owner.owner_scope,
            owner_id=owner.owner_id)  # type: ignore[arg-type]
        return stats.model_dump()

    # --- 盘后复盘 / 周报（W3-3）------------------------------------------------

    async def _review_data(service: AdviceService, owner: OwnerContext, *,
                           date: str | None, date_from: str | None,
                           date_to: str | None) -> tuple[list[Any], dict[str, Any] | None, list[str]]:
        """取建议与结算。结算读取失败不抛错——卡片要显式说明"对错无法判定"。"""
        try:
            advices = await service.list(
                date=date, date_from=date_from, date_to=date_to,
                owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        except Exception as exc:  # noqa: BLE001 - 复盘不能因为一次读库失败就返回空卡
            raise HTTPException(503, {
                "code": "review_failed",
                "message": f"复盘数据读取失败：{exc}",
            }) from exc
        try:
            outcomes = await service.outcomes_for([a.id for a in advices]) if advices else {}
        except Exception as exc:  # noqa: BLE001
            return advices, None, [f"结算结果读取失败：{exc}"]
        return advices, outcomes, []

    @app.get("/api/review/daily")
    async def review_daily(date: str | None = None,
                           owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """当日复盘卡。

        注意：本机目前是**按需计算**，没有 15:10 定时任务。响应里的 ``schedule``
        明说这一点——不能让界面暗示"系统会自动生成"。
        """
        day = date or _date.today().isoformat()
        service: AdviceService = _state(app, "advice")
        advices, outcomes, errors = await _review_data(
            service, owner, date=day, date_from=None, date_to=None)
        payload = build_daily_review(
            date=day, advices=advices, outcomes=outcomes,
            generated_at=datetime.now().isoformat(timespec="seconds"),
            errors=errors)
        payload["schedule"] = {"at": "15:10", "mode": "on_demand",
                               "note": "本机按需计算，尚未接入定时任务"}
        return payload

    @app.get("/api/review/week")
    async def review_week(date: str | None = None,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """周报「说过 vs 做过」。默认取包含 ``date``（缺省今天）的那一周。"""
        day = _date.fromisoformat(date) if date else _date.today()
        monday = day - timedelta(days=day.weekday())
        sunday = monday + timedelta(days=6)
        service: AdviceService = _state(app, "advice")
        advices, outcomes, errors = await _review_data(
            service, owner, date=None,
            date_from=monday.isoformat(), date_to=sunday.isoformat())
        return build_weekly_review(
            date_from=monday.isoformat(), date_to=sunday.isoformat(),
            advices=advices, outcomes=outcomes,
            generated_at=datetime.now().isoformat(timespec="seconds"),
            errors=errors)

    @app.get("/api/advice/{advice_id}")
    async def advice_detail(advice_id: str) -> dict[str, Any]:
        """建议详情 + 证据链 + 结算结果（若有）。"""
        service: AdviceService = _state(app, "advice")
        advice = await service.get(advice_id)
        if advice is None:
            raise HTTPException(404, f"建议* {advice_id} 不存在")
        outcome = await service.get_outcome(advice_id)
        return {"advice": advice.model_dump(),
                "outcome": outcome.model_dump() if outcome else None}

    # --- 回执卡（W2-4）--------------------------------------------------------

    @app.get("/api/advice/{advice_id}/receipt")
    async def advice_receipt(advice_id: str, channel: str | None = None) -> dict[str, Any]:
        """回执：委托号 / 状态 / 成交 / 持仓变化 / 复核结果。

        券商回执拿不到时归 ``submitted_unconfirmed``，只允许"查询委托"——
        不能把"没消息"当成"没成交"，更不允许换新单号重发。

        ``channel`` 决定去哪条通道查委托与持仓：不传则用回执快照里记录的下单通道
        （老快照没有该字段时按 guling），只有确认快照记错时才需要显式覆盖。
        """
        service: AdviceService = _state(app, "advice")
        advice = await service.get(advice_id)
        if advice is None:
            raise HTTPException(404, f"建议 {advice_id} 不存在")
        placement = None
        try:
            placement = _state(app, "receipts").get(advice_id)
        except Exception as exc:  # noqa: BLE001 - 快照读坏按"没有快照"处理
            logger.warning("回执快照读取失败（%s）：%s", advice_id, exc)
        outcome = await service.get_outcome(advice_id)
        code_channel = (channel or (placement or {}).get("channel")
                        or "guling").strip().lower()

        broker_payload: Any = None
        broker_error: str | None = None
        unconfirmed = False
        coid = (placement or {}).get("client_order_id") or advice.order_client_id
        if coid:
            try:
                result = (await _read_client(app, code_channel).query_order(
                    client_order_id=coid)).as_dict()
                unconfirmed = bool(result.get("unconfirmed"))
                if result.get("ok"):
                    broker_payload = result.get("data")
                elif unconfirmed:
                    broker_error = None
                else:
                    broker_error = str(result.get("message") or result.get("code") or "未知错误")
            except (TraderOffline, TraderTimeout) as exc:
                broker_error = f"本机交易通道不可用：{exc}"
            except Exception as exc:  # noqa: BLE001 - 查询失败归"结果不明"
                broker_error = f"查询委托失败：{exc}"

        position_now: Any = None
        if not broker_error:
            try:
                position_now = (await _read_client(app, code_channel).position()).data
            except Exception:  # noqa: BLE001 - 仓位查不到只影响"变化"那一栏
                position_now = None

        receipt = build_receipt(
            advice=advice, placement=placement, broker_payload=broker_payload,
            broker_error=broker_error, unconfirmed=unconfirmed,
            position_now=position_now,
            outcome=outcome.model_dump() if outcome else None)
        if isinstance(receipt, dict):
            receipt["channel"] = code_channel
        return receipt

    # --- 确认校验（W2-3）：PIN + 一次性 nonce ---------------------------------

    @app.get("/api/confirm/state")
    async def confirm_state() -> dict[str, Any]:
        """确认校验状态：是否已设 PIN、是否处于锁定期、nonce 有效期。"""
        return _state(app, "confirm").state()

    @app.post("/api/confirm/pin")
    async def confirm_set_pin(req: ConfirmPinSet) -> dict[str, Any]:
        """设置 / 重置确认 PIN（6 位数字，只存派生值）。"""
        try:
            return _state(app, "confirm").set_pin(req.pin)
        except ConfirmError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.to_detail()) from exc

    @app.post("/api/confirm/nonce")
    async def confirm_nonce() -> dict[str, Any]:
        """签发一次性 nonce：60 秒有效、只能用一次，且 PIN 验证前先消费。"""
        return _state(app, "confirm").issue_nonce()

    @app.post("/api/advice/{advice_id}/decide")
    async def advice_decide(advice_id: str, req: AdviceDecide,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """用户决策：accept / reject。只能从 proposed 转移。

        accept 要过 PIN + 一次性 nonce（W2-3）：这是会让钱动的那一步；
        reject 不需要——拒绝不承担风险，强加校验只会让人放弃写原因。

        决策要带归属过滤：同一台机器多账号共库，不能让 A 按 id 去改 B 的建议。
        """
        if req.decision == "accept":
            _require_confirm(app, req.nonce, req.pin)
        try:
            advice = await _state(app, "advice").decide(
                advice_id, req, owner_scope=owner.owner_scope,
                owner_id=owner.owner_id)
        except AdviceStateError as exc:
            raise HTTPException(409, str(exc)) from exc
        return advice.model_dump()

    @app.post("/api/advice/{advice_id}/revise")
    async def advice_revise(advice_id: str, req: AdviceRevise,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """改量：原建议记 rejected（qty_adjusted），按新数量产出一条新建议。

        台账保留 Agent 原建议，复盘时才能分清"Agent 错了"还是"用户改量后才亏"。
        改量同样要过 PIN + nonce：它等价于"按我说的这个数量去下单"。
        """
        _require_confirm(app, req.nonce, req.pin)
        try:
            advice = await _state(app, "advice").revise(
                advice_id, req, owner_scope=owner.owner_scope,
                owner_id=owner.owner_id)
        except AdviceStateError as exc:
            raise HTTPException(409, str(exc)) from exc
        return advice.model_dump()

    @app.post("/api/advice/expire")
    async def advice_expire(owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """手动触发过期清理：proposed 超过 T+1 收盘 → expired。"""
        n = await _state(app, "advice").expire_stale(
            owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return {"expired": n}

    # --- 策略信号 → 建议闭环（方案 4.5.7）----------------------------------

    @app.post("/api/signals")
    async def signal_create(req: StrategySignalCreate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """策略产生信号：自动冲突检测 → 无冲突转建议 → 冲突交用户裁决。"""
        signal = await _state(app, "advice").create_signal(
            req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        _state(app, "hub").publish({
            "type": "strategy_signal",
            "signal_id": signal.id,
            "strategy_id": signal.strategy_id,
            "symbol": signal.symbol,
            "side": signal.side,
            "qty": signal.qty,
            "conflict_status": signal.conflict_status,
            "advice_id": signal.advice_id,
        })
        return signal.model_dump()

    @app.get("/api/signals")
    async def signal_list(strategy_id: str | None = None,
                          symbol: str | None = None,
                          conflict_status: str | None = None,
                          is_paper: bool | None = None,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        items = await _state(app, "advice").list_signals(
            strategy_id=strategy_id, symbol=symbol,
            conflict_status=conflict_status, is_paper=is_paper,
            owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return {"count": len(items), "items": [s.model_dump() for s in items]}

    @app.post("/api/signals/{signal_id}/resolve")
    async def signal_resolve(signal_id: str, body: dict[str, Any],
                              owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """用户裁决冲突信号。body: {"accept": true/false}。"""
        accept = bool(body.get("accept", False))
        try:
            signal = await _state(app, "advice").resolve_conflict(
                signal_id, accept, owner_scope=owner.owner_scope,
                owner_id=owner.owner_id)
        except AdviceStateError as exc:
            raise HTTPException(409, str(exc)) from exc
        _state(app, "hub").publish({
            "type": "strategy_signal",
            "signal_id": signal.id,
            "strategy_id": signal.strategy_id,
            "symbol": signal.symbol,
            "side": signal.side,
            "conflict_status": signal.conflict_status,
            "advice_id": signal.advice_id,
            "resolved": accept,
        })
        return signal.model_dump()

    # --- 告警记录 -----------------------------------------------------------

    @app.get("/api/alerts")
    async def alerts_list(date: str | None = None,
                          level: str | None = None,
                          acked: bool | None = None,
                          dedup: bool = False) -> dict[str, Any]:
        """告警列表。

        ``dedup=true`` 时把同一规则（``rule_id + symbol + level``）的重复触发折叠成
        **一个事件**：保留最近一条 + ``repeat_count``（累计次数）+ ``first_triggered_at``
        （最早触发时间）。同一条「行情网关/受控端 离线」每次探测都写一条记录，
        原始条数会无限膨胀，界面把这种重复当"17 个故障"是错的。
        """
        items = await _state(app, "advice").list_alerts(
            date=date, level=level, acked=acked)
        if not dedup:
            return {"count": len(items), "items": [a.model_dump() for a in items]}

        groups: dict[tuple[str, str | None, str], dict[str, Any]] = {}
        for a in items:
            key = (a.rule_id, a.symbol, a.level)
            row = groups.get(key)
            if row is None:
                payload = a.model_dump()
                payload["repeat_count"] = 1
                payload["first_triggered_at"] = a.triggered_at
                payload["latest_triggered_at"] = a.triggered_at
                # 折叠事件的确认态：组内只要还有一条未确认，整组就仍是未确认，
                # 不能因为最新一条被确认，就把同规则的历史未确认记录一并“洗白”。
                payload["_any_unacked"] = a.ack_at is None
                payload["_latest_ack_at"] = a.ack_at
                groups[key] = payload
                continue
            row["repeat_count"] += 1
            if a.ack_at is None:
                row["_any_unacked"] = True
            ts = str(a.triggered_at or "")
            if ts and ts > str(row["latest_triggered_at"] or ""):
                # 更新到最近一次触发的那条（id / trigger_value 以最新为准）
                row["id"] = a.id
                row["trigger_value"] = a.trigger_value
                row["message"] = a.message
                row["latest_triggered_at"] = a.triggered_at
                row["_latest_ack_at"] = a.ack_at
            if ts and ts < str(row["first_triggered_at"] or ""):
                row["first_triggered_at"] = a.triggered_at

        for row in groups.values():
            # 全部已确认才回显最新那条的确认时间；否则保持未确认（ack_at=None）
            row["ack_at"] = None if row.pop("_any_unacked") else row.pop("_latest_ack_at")

        folded = sorted(groups.values(),
                        key=lambda r: str(r.get("latest_triggered_at") or ""),
                        reverse=True)
        return {"count": len(folded), "items": folded,
                "raw_count": len(items)}

    @app.post("/api/alerts")
    async def alerts_create(req: AlertCreate) -> dict[str, Any]:
        """创建告警记录（供告警引擎调用）。"""
        alert = await _state(app, "advice").create_alert(req)
        return alert.model_dump()

    @app.post("/api/alerts/ack-group")
    async def alerts_ack_group(body: dict[str, Any]) -> dict[str, Any]:
        """按折叠组确认：同 rule_id + 标的 + 级别的未确认告警一起归档。

        前端确认的是"一个事件"（dedup 折叠行），后端也必须把整组写成已确认；
        只 ack 最新一条会让组里残留的历史行把同一个事件重新查出来。
        """
        rule_id = str(body.get("rule_id") or "")
        if not rule_id:
            raise HTTPException(400, "缺少 rule_id")
        n = await _state(app, "advice").ack_alerts_group(
            rule_id=rule_id, symbol=body.get("symbol") or None,
            level=body.get("level") or None)
        return {"acked": n}

    @app.post("/api/alerts/ack-all")
    async def alerts_ack_all(before: str | None = None) -> dict[str, Any]:
        """批量确认（一次性归档）历史告警。

        不删除记录，只写 ack_at：历史仍可回看，未确认计数归零。``before``
        可只归档该时间点之前的，默认全部。
        """
        n = await _state(app, "advice").ack_all_alerts(before=before)
        return {"acked": n}

    @app.post("/api/alerts/{alert_id}/ack")
    async def alerts_ack(alert_id: str) -> dict[str, Any]:
        ok = await _state(app, "advice").ack_alert(alert_id)
        if not ok:
            raise HTTPException(404, f"告警 {alert_id} 不存在")
        return {"acked": True}

    @app.get("/api/alerts/{alert_id}/why")
    async def alerts_why(alert_id: str) -> dict[str, Any]:
        """「为什么推给我」（W6-3）：规则 + 当时的值 + 判级理由 + 防骚扰计数。

        规则可能已被删：此时仍返回解释，但明确标 ``rule_exists=false``，
        并说明阈值无法追溯——不能拿"现在没有这条规则"当成"当时没有阈值"。
        """
        advice = _state(app, "advice")
        alert = await advice.get_alert(alert_id)
        if alert is None:
            raise HTTPException(404, f"告警 {alert_id} 不存在")
        engine: RuleEngine = _state(app, "rule_engine")
        rule = engine.rules.get(alert.rule_id)
        stats = engine.stats(alert.rule_id, alert.symbol or "")
        return explain_alert(alert.model_dump(), rule.model_dump() if rule else None, stats)

    # --- 监控规则 CRUD（方案 4.1 / 5.1）-------------------------------------

    @app.get("/api/alerts/rules")
    async def alert_rules_list() -> dict[str, Any]:
        engine: RuleEngine = _state(app, "rule_engine")
        rules = engine.get_all()
        return {"count": len(rules), "rules": [r.model_dump() for r in rules]}

    @app.post("/api/alerts/rules")
    async def alert_rules_set(rule: Rule) -> dict[str, Any]:
        """添加或更新监控规则（按 id 覆盖）。"""
        engine: RuleEngine = _state(app, "rule_engine")
        engine.add(rule)
        _save_rules(engine, _state(app, "settings").data_dir / "monitor_rules.json")
        return rule.model_dump()

    @app.delete("/api/alerts/rules/{rule_id}")
    async def alert_rules_delete(rule_id: str) -> dict[str, Any]:
        engine: RuleEngine = _state(app, "rule_engine")
        engine.remove(rule_id)
        _save_rules(engine, _state(app, "settings").data_dir / "monitor_rules.json")
        return {"deleted": rule_id}

    # --- 记忆可视化（方案 4.4）---------------------------------------------

    @app.get("/api/memory")
    async def memory_list(category: str | None = None,
                          include_expired: bool = False,
                          all_owners: bool = False,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """记忆列表。``all_owners=true``：不分空间——记忆是本机单用户资产，
        Agent 经 MCP 写入的记忆没有归属头，界面按空间过滤会一条都看不到。"""
        items = await _state(app, "memory").list(
            category=category, include_expired=include_expired,
            owner_scope=owner.owner_scope, all_owners=all_owners)
        return {"count": len(items), "items": [m.model_dump() for m in items]}

    @app.post("/api/memory")
    async def memory_create(req: MemoryCreate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        mem = await _state(app, "memory").create(req, owner_scope=owner.owner_scope)
        return mem.model_dump()

    @app.get("/api/memory/{memory_id}")
    async def memory_detail(memory_id: str) -> dict[str, Any]:
        mem = await _state(app, "memory").get(memory_id)
        if mem is None:
            raise HTTPException(404, f"记忆 {memory_id} 不存在")
        return mem.model_dump()

    @app.put("/api/memory/{memory_id}")
    async def memory_update(memory_id: str, req: MemoryUpdate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        mem = await _state(app, "memory").update(
            memory_id, req, owner_scope=owner.owner_scope)
        if mem is None:
            raise HTTPException(404, f"记忆 {memory_id} 不存在")
        return mem.model_dump()

    @app.delete("/api/memory/{memory_id}")
    async def memory_delete(memory_id: str, all_owners: bool = False,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        try:
            ok = await _state(app, "memory").delete(
                memory_id, owner_scope=owner.owner_scope, all_owners=all_owners)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not ok:
            raise HTTPException(404, f"记忆 {memory_id} 不存在")
        return {"deleted": memory_id}

    # --- 信任阶梯（方案 3.2 / 4.6）-----------------------------------------

    @app.get("/api/trust")
    async def trust_status() -> dict[str, Any]:
        """当前信任等级、进度、护栏D护栏指标、升级阻碍。"""
        status = await _state(app, "trust").status()
        return {
            "current_level": status.current_level,
            "target_level": status.target_level,
            "dry_run": status.dry_run,
            "days_elapsed": status.days_elapsed,
            "days_needed": status.days_needed,
            "win_rate": status.win_rate,
            "win_rate_needed": status.win_rate_needed,
            "samples": status.samples,
            "samples_needed": status.samples_needed,
            "incidents": status.incidents,
            "guardrails": status.guardrails,
            "can_upgrade": status.can_upgrade,
            "blockers": status.blockers,
        }

    # --- 策略产品线（方案 4.5）---------------------------------------------

    @app.get("/api/strategy")
    async def strategy_list(status: str | None = None,
                             tag: str | None = None,
                             owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        items = await _state(app, "strategy").list(
            status=status, tag=tag,
            owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return {"count": len(items), "items": [s.model_dump() for s in items]}

    @app.post("/api/strategy")
    async def strategy_create(req: StrategyCreate,
                              owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        check = check_sandbox(req.code)
        if not check.passed:
            raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
        if not req.explanation:
            raise HTTPException(400, "必须提供 explanation（这条策略在赌什么）")
        s = await _state(app, "strategy").create(
            req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return s.model_dump()

    @app.get("/api/strategy/templates")
    async def strategy_templates() -> dict[str, Any]:
        """内置策略模板列表（方案 4.5.1 模板填充模式）。"""
        return {
            "count": len(TEMPLATES),
            "templates": [
                {"name": m.name, "label": m.label,
                 "description": m.description, "params": m.params}
                for m in TEMPLATES.values()
            ],
        }

    @app.post("/api/strategy/generate")
    async def strategy_generate(req: StrategyGenerateRequest,
                                owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """AI 生成策略（方案 4.5.1）。

        流程：生成代码 → 沙箱校验 → 自动回测 → 保存。
        返回策略 + 沙箱结果 + 回测结果。
        """

        # 1. 生成或获取代码
        if req.mode == "template":
            if not req.template:
                raise HTTPException(400, "template 模式必须指定 template")
            try:
                code, explanation = generate_from_template(req.template, req.params)
            except ValueError as exc:
                raise HTTPException(400, str(exc)) from exc
        else:
            if not req.code:
                raise HTTPException(400, "free 模式必须提供 code")
            code = req.code
            explanation = req.explanation

        # 2. 沙箱校验（导入白名单 + 危险调用 + 未来函数）
        sandbox = check_sandbox(code)
        if not sandbox.passed:
            return {
                "ok": False,
                "sandbox": sandbox.model_dump(),
                "strategy": None,
                "backtest": None,
                "error": f"沙箱校验失败：{'; '.join(sandbox.errors)}",
            }

        # 3. 保存策略
        create_req = StrategyCreate(
            name=req.name, description=req.description, code=code,
            params=req.params, explanation=explanation,
            tags=req.tags, source=req.source)
        strategy = await _state(app, "strategy").create(
            create_req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)

        # 4. 自动回测（可选）
        backtest_result: dict[str, Any] | None = None
        if req.auto_backtest:
            try:
                market_source, klines = await _backtest_klines(
                    app, req.backtest_market, req.backtest_code,
                    req.backtest_count, adjust="forward")
                factory = make_strategy_factory(code)
                auto_params = req.params if isinstance(req.params, dict) else {}
                backtest_result = await asyncio.to_thread(
                    run_backtest_with_factory, klines, factory,
                    strategy_name=req.name, cash=1_000_000.0,
                    commission=0.0003, **auto_params)
                backtest_result = {**backtest_result, "market_source": market_source}
                await _state(app, "strategy").save_backtest(
                    strategy.id, req.backtest_market, req.backtest_code,
                    req.backtest_count, backtest_result,
                    owner_scope=owner.owner_scope)
            except BacktestUnavailable as exc:
                backtest_result = {"error": str(exc)}
            except Exception as exc:
                backtest_result = {"error": f"回测失败：{exc}"}

        return {
            "ok": True,
            "sandbox": sandbox.model_dump(),
            "strategy": strategy.model_dump(),
            "backtest": backtest_result,
        }

    @app.post("/api/strategy/draft")
    async def strategy_draft(req: DraftRequest) -> dict[str, Any]:
        """一句话 → 策略草稿（W5-2，本地确定性解析，不联网、不花钱）。

        认出意图才返回草稿；认不出返回 422 + 待澄清问题，不编一个策略糊弄。
        返回的 `assumptions` 里 `source=inferred` 的值是模型替用户做的决定，`missing` 是必须先补的。
        """
        try:
            draft = build_draft(req)
        except DraftClarifyError as exc:
            raise HTTPException(422, detail={
                "questions": exc.questions, "recognized": exc.recognized}) from exc
        return draft.model_dump()

    @app.post("/api/strategy/draft/save")
    async def strategy_draft_save(req: DraftSaveRequest,
                                  owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """保存策略草稿：假设必填 + 代码必须过沙箱。

        两条 DoD 都在这里守：
        - 生成的策略 100% 过沙箱：即使客户端改过 code，也重新 `check_sandbox`，不过就不保存；
        - 未填假设不允许保存：六项假设任一为空 → 400，并把缺的项列出来。
        """
        try:
            payload = build_save_payload(req)
        except DraftClarifyError as exc:
            raise HTTPException(422, detail={
                "questions": exc.questions, "recognized": exc.recognized}) from exc
        except AssumptionsMissing as exc:
            raise HTTPException(400, detail={
                "missing": exc.missing,
                "message": f"未填假设不允许保存：{'、'.join(exc.labels)}",
            }) from exc

        if not payload.ok:
            return {
                "ok": False,
                "sandbox": payload.sandbox.model_dump(),
                "strategy": None,
                "missing": payload.missing,
                "error": payload.error,
            }

        # 假设跟着策略一起存：将来复核"当时基于什么假设回测的"不用另开表
        create_req = StrategyCreate(
            name=payload.name,
            description=req.description or req.prompt.strip(),
            code=payload.code,
            params=payload.params,
            explanation=payload.explanation,
            tags=req.tags,
            source=req.source,
        )
        strategy = await _state(app, "strategy").create(
            create_req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return {
            "ok": True,
            "sandbox": payload.sandbox.model_dump(),
            "strategy": strategy.model_dump(),
            "assumptions": payload.assumptions,
            "warnings": payload.warnings,
        }

    async def require_owned_strategy(
            sid: str, owner: OwnerContext = Depends(get_owner_context)) -> OwnerContext:
        """按 id 的读写入口统一校验策略归属。

        列表接口已经按归属过滤，详情/回测/删除/版本等入口若不校验，
        跨模式或跨账号拿到 id 就能读改别人的行（"列表看不到 ≠ 打不开"）。
        不一致统一按 404 返回，与"不存在"不可区分，避免被用来探测策略 id。
        """
        info = await _state(app, "strategy").get_owner(sid)
        if info is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        owner_scope, owner_id = info
        if (owner_scope != owner.owner_scope
                or (owner_scope == "PERSON" and owner_id != owner.owner_id)):
            raise HTTPException(404, f"策略 {sid} 不存在")
        return owner

    @app.get("/api/strategy/{sid}")
    async def strategy_detail(
            sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        s = await _state(app, "strategy").get(sid)
        if s is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        versions = await _state(app, "strategy").list_versions(sid)
        backtests = await _state(app, "strategy").list_backtests(sid)
        return {"strategy": s.model_dump(),
                "versions": [v.model_dump() for v in versions],
                "backtests": [b.model_dump() for b in backtests]}

    @app.put("/api/strategy/{sid}")
    async def strategy_update(
            sid: str, req: StrategyUpdate,
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        if req.code:
            check = check_sandbox(req.code)
            if not check.passed:
                raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
        s = await _state(app, "strategy").update(sid, req)
        if s is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        return s.model_dump()

    @app.post("/api/strategy/{sid}/cloud-link")
    async def strategy_cloud_link(
            sid: str, body: dict[str, Any],
            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """登记"这条本机策略已在云端有副本"（D3 转存前置的落状态半步）。

        上传本身由客户端在用户显式确认后调云端 `/quant/strategy` 完成，属 P3；
        这里只记账，作用是让 `run_target=cloud` 的准入条件有据可依——否则
        `storage_state` 永远停在 `local_only`，"先转存再跑"这道闸门形同虚设。

        安全修复(P2)：写入前校验策略归属，防止任意本机调用方伪造"已转云端"状态。
        """
        # 归属校验：目标策略必须属于当前调用方（与 advice/signal 写入口径一致）
        owner_info = await _state(app, "strategy").get_owner(sid)
        if owner_info is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        owner_scope, owner_id = owner_info
        if (owner_scope != owner.owner_scope
                or (owner_scope == "PERSON" and owner_id != owner.owner_id)):
            raise HTTPException(403, "无权登记该策略的云端转存状态")
        cloud_id = str(body.get("cloud_id") or "").strip()
        if not cloud_id:
            raise HTTPException(400, "cloud_id 必填：没有云端记录就不算转存")
        try:
            rev = int(body.get("rev") or 1)
        except (TypeError, ValueError):
            raise HTTPException(400, "rev 必须是整数") from None
        # P5：云端副本的 rev 已经比这次转存所基于的修订号高（别的设备推过 / 拉取记下过
        # 更高的 synced_rev）→ 不静默覆盖，转 F07 裁决（保存双方的版本信息）。
        current = await _state(app, "strategy").get(sid)
        if current is not None and current.storage_state == "cloud_linked" \
                and current.cloud_id == cloud_id:
            known_cloud_rev = max(
                int(getattr(current, "rev", 0) or 0),
                await asyncio.to_thread(sync_pull.synced_rev_of, _adopt_db_path(),
                                        "strategy", sid, owner_scope, owner_id))
            if rev < known_cloud_rev:
                conflict_id = await asyncio.to_thread(
                    sync_pull.add_conflict, _adopt_db_path(),
                    table="strategy", row_id=sid, kind="version",
                    owner_scope=owner_scope, owner_id=owner_id,
                    local_rev=rev, cloud_rev=known_cloud_rev,
                    local_payload={"rev": rev, "cloud_id": cloud_id},
                    cloud_payload={"rev": known_cloud_rev, "cloud_id": cloud_id})
                raise HTTPException(409, detail={
                    "code": "SYNC_CONFLICT",
                    "conflictId": conflict_id,
                    "message": (f"云端副本已到 rev {known_cloud_rev}，本次转存基于 rev {rev}："
                                "不自动覆盖，请到同步冲突里裁决"),
                })
        s = await _state(app, "strategy").link_to_cloud(sid, cloud_id, rev)
        if s is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        return s.model_dump()

    @app.post("/api/strategy/{sid}/cloud-unlink")
    async def strategy_cloud_unlink(
            sid: str,
            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """取消转存：本机策略退回 local_only，之后产生的成交不再上传云端。

        与 cloud-link 对称的归属校验：不允许任意本机调用方把别人的策略
        "取消转存"（那会让对方云端副本与本机记录脱钩）。

        **不删云端副本**：云端那份可能被网页端引用或在跑，删不删由用户在网页端定。
        同时把 ``run_target`` 回落 ``local``——云端副本没了，cloud 运行没有落点。
        """
        owner_info = await _state(app, "strategy").get_owner(sid)
        if owner_info is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        owner_scope, owner_id = owner_info
        if (owner_scope != owner.owner_scope
                or (owner_scope == "PERSON" and owner_id != owner.owner_id)):
            raise HTTPException(403, "无权取消该策略的云端转存状态")
        s = await _state(app, "strategy").unlink_from_cloud(sid)
        if s is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        return s.model_dump()

    @app.post("/api/strategy/{sid}/transition")
    async def strategy_transition(
            sid: str, body: dict[str, Any],
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        new_status = body.get("status", "")
        try:
            s = await _state(app, "strategy").transition_status(sid, new_status)
        except StrategyStateError as exc:
            raise HTTPException(409, str(exc)) from exc
        _state(app, "hub").publish({
            "type": "strategy_status",
            "strategy_id": s.id,
            "name": s.name,
            "status": s.status,
        })
        return s.model_dump()

    @app.post("/api/strategy/{sid}/control")
    async def strategy_control_endpoint(
            sid: str, req: StrategyControlRequest, request: Request,
            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """路径 B：桌面代理调本机启停（T12）。

        STOP 只停信号/新委托，不平仓、不撤单；START 回 live 需信任 ≥ L3、
        风控未封且版本未变，否则降级 simulating（degraded=true）。
        """
        expected = os.environ.get("KK_LOCAL_TOKEN", "")
        # 远程控制开启时不允许"无 token 裸奔"；只绑 127.0.0.1 不足以作为鉴权。
        remote_enabled = os.environ.get("QD_REMOTE_CONTROL", "").lower() in (
            "1", "true", "yes", "on")
        if remote_enabled and not expected:
            raise HTTPException(
                503, detail={"code": "LOCAL_TOKEN_REQUIRED",
                             "message": "远程控制开启时必须配置 KK_LOCAL_TOKEN"})
        if expected:
            provided = request.headers.get("X-KK-Local-Token", "")
            if not hmac.compare_digest(provided, expected):
                raise HTTPException(401, "invalid local token")
        trust = await _state(app, "trust").status()
        try:
            result = await asyncio.to_thread(
                _state(app, "strategy_control").control, sid,
                ControlCommand(action=req.action,
                               idempotency_key=req.idempotency_key,
                               source=req.source, device_id=req.device_id),
                owner_scope=owner.owner_scope, owner_id=owner.owner_id,
                # V1 借用全局演练开关近似"风控被封"，接单策略风控后替换。
                trust_level=trust.current_level, risk_blocked=trust.dry_run)
        except StrategyControlError as exc:
            raise HTTPException(
                exc.status_code,
                detail={"code": exc.code, "message": exc.message}) from exc

        audit_target = json.dumps({
            "strategyId": sid, "source": req.source, "deviceId": req.device_id,
            "from": result["from"], "to": result["to"],
            "idempotencyKey": req.idempotency_key,
        }, ensure_ascii=False)
        try:
            write_audit(_state(app, "settings").data_dir / "quant_desk.sqlite3",
                        audit_actor(owner.owner_scope, owner.owner_id),
                        "strategy_control", audit_target)
        except Exception as exc:  # noqa: BLE001 - 审计写失败不能改变业务结论
            logger.warning("策略控制审计写入失败：%s", exc)

        _state(app, "hub").publish({
            "type": "strategy_status",
            "strategy_id": sid,
            "status": result["to"],
        })
        return result

    @app.get("/api/strategy/{sid}/versions")
    async def strategy_versions(
            sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """版本历史（新→旧）。diff 卡的两个下拉就靠它。"""
        versions = await _state(app, "strategy").list_versions(sid)
        return {"count": len(versions), "items": [v.model_dump() for v in versions]}

    @app.get("/api/strategy/{sid}/versions/diff")
    async def strategy_versions_diff(sid: str,
                                     from_version: int,
                                     to_version: int | None = None,
                                     _owner: OwnerContext = Depends(
                                         require_owned_strategy)) -> dict[str, Any]:
        """旧/新版本对照：参数逐项 + 假设逐项 + 代码行级。to_version 缺省为当前版本。"""
        diff = await _state(app, "strategy").diff_versions(sid, from_version, to_version)
        if diff is None:
            raise HTTPException(404, f"策略 {sid} 或指定版本不存在")
        return diff.model_dump()

    @app.post("/api/strategy/{sid}/versions/rollback-items")
    async def strategy_rollback_items(
            sid: str, body: dict[str, Any],
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """逐项回滚到旧版本：只恢复选中项，生成新版本（不回写历史）。

        参数项回滚会按模板重新生成代码——策略代码里参数是写死的，只改 params 会让
        「界面显示 5/20、实际跑 10/60」静默错位。
        """
        from_version = int(body.get("from_version", 0))
        keys = [str(k) for k in (body.get("keys") or [])]
        result = await _state(app, "strategy").rollback_items(sid, from_version, keys)
        if not result.ok:
            raise HTTPException(400, detail={
                "error": result.error, "skipped": result.skipped,
                "restorable": result.sandbox.model_dump() if result.sandbox else None,
            })
        return result.model_dump()

    async def _strategy_data_check(s, mode: str) -> dict[str, Any]:
        """体检一份策略契约；结果顺手记到 strategy_data_req 供排查。"""
        registry: DataRegistry = _state(app, "data_registry")
        matrix = await asyncio.to_thread(registry.matrix)
        result = check_manifest(
            s.data_requirements or {}, matrix, mode=mode,
            enabled=_data_gate_on(app),
            strategy_id=s.id, version=s.version,
            quality_events=_recent_quality_events("inconsistent"))
        try:
            await asyncio.to_thread(
                _state(app, "strategy").store.record_requirement_check,
                s.id, s.version, result)
        except Exception as exc:  # noqa: BLE001 - 体检记账失败不改变结论
            logger.debug("数据体检结果落库失败：%s", exc)
        return result

    async def _enforce_data_gate(s, mode: str) -> dict[str, Any]:
        """门禁开启且必需数据缺失 → 409，带完整体检结果供前端展示。"""
        check = await _strategy_data_check(s, mode)
        if check.get("blocked"):
            raise HTTPException(409, detail={
                "code": "DATA_GATE_BLOCKED",
                "message": check.get("summary") or "必需数据缺失，策略无法安全运行",
                "dataCheck": check,
            })
        return check

    @app.get("/api/strategy/{sid}/data-check")
    async def strategy_data_check(
            sid: str, mode: str = "backtest",
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """回测/启动前体检：契约要求的能力当前有没有来源、缺了怎么办。"""
        s = await _state(app, "strategy").get(sid)
        if s is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        return await _strategy_data_check(s, mode)

    @app.put("/api/strategy/{sid}/data-requirements")
    async def strategy_data_requirements(
            sid: str, body: dict[str, Any],
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """声明/修改策略的数据契约。

        body 可以是契约本身，也可以是 ``{"manifest": {...}}``；
        传 ``{}`` 表示回到默认推断（只依赖日线）。
        """
        s = await _state(app, "strategy").get(sid)
        if s is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        raw = body.get("manifest") if isinstance(body.get("manifest"), dict) else body
        manifest = normalize_manifest(raw, params=s.params)
        updated = await _state(app, "strategy").update(
            sid, StrategyUpdate(data_requirements=manifest))
        if updated is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        return {
            "strategy": updated.model_dump(),
            "dataCheck": await _strategy_data_check(updated, "backtest"),
        }

    @app.post("/api/strategy/{sid}/backtest/run")
    async def strategy_backtest_run(sid: str, body: dict[str, Any],
                                    owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """对已存策略跑一次回测并落库（W5-4 解释回测的前置）。

        行情源不可用时回 200 + `ok=false` + `error`，不假装有结果。
        """
        s = await _state(app, "strategy").get(sid)
        if s is None:
            raise HTTPException(404, f"策略 {sid} 不存在")
        manifest = s.data_requirements or {}
        is_cross = bool(manifest.get("crossSection"))
        data_check = await _enforce_data_gate(s, "backtest")
        market = str(body.get("market") or "USHA")
        code = str(body.get("code") or ((s.params or {}).get("assumptions") or {}).get("symbol") or "")
        count = int(body.get("count") or 250)

        async def record_failure(error: str, fail_code: str = "") -> None:
            """B9：失败也落一条历史（带原因+参数），历史区不再空着没有下一步。
            落库失败不能覆盖原始错误，所以这里吞掉自己的异常。"""
            try:
                await _state(app, "strategy").save_backtest(
                    sid, market, fail_code, count,
                    {"status": "failed", "error": error,
                     "params": {"code": fail_code, "count": count, "market": market}},
                    owner_scope=owner.owner_scope)
            except Exception:  # noqa: BLE001 - 审计落库失败不影响用户看到的错误
                pass

        if not code and not is_cross:
            err = "缺少标的代码：策略假设里没有 symbol，请求里也没给 code"
            await record_failure(err)
            raise HTTPException(400, err)
        cash = float(body.get("cash") or 1_000_000.0)
        commission = float(body.get("commission") or 0.0003)
        # 策略参数：历史上这里只读 market/code/count/cash/commission，
        # 前端「参数」传了也不生效（fast/slow 一律用策略默认值）。这里原样透传给
        # 策略工厂（`factory(bt, **params)` → 覆盖 bt.Strategy.params）。
        raw_params = body.get("params")
        params: dict[str, Any] = {}
        if isinstance(raw_params, dict):
            for key, value in raw_params.items():
                name = str(key).strip()
                if not name or not name.isidentifier():
                    continue
                if isinstance(value, str):
                    text = value.strip()
                    try:
                        value = int(text)
                    except ValueError:
                        try:
                            value = float(text)
                        except ValueError:
                            pass
                params[name] = value
        try:
            factory = make_strategy_factory(s.code)
            if is_cross:
                frames, adjust = await asyncio.to_thread(
                    _cross_section_frames, app, manifest, count, code=code)
                if len(frames) < 2:
                    err = (f"横截面回测至少需要 2 个标的的本地日线（{adjust}），"
                           f"当前只有 {len(frames)} 个：先到设置页同步这些标的的日线")
                    await record_failure(err, "DATA_UNIVERSE_EMPTY")
                    return {"ok": False, "backtest": None, "backtest_id": None,
                            "market_source": None, "error": err}
                code = code or next(iter(frames))
                market_source = "local_store"
                report = await asyncio.to_thread(
                    run_cross_section_backtest, frames, factory,
                    strategy_name=s.name, cash=cash, commission=commission,
                    **params)
                report = {**report, "market_source": market_source,
                          "params": params, "adjust": adjust}
            else:
                market_source, klines = await _backtest_klines(
                    app, market, code, count, adjust="forward")
                if klines:
                    bundle = attach_derived(
                        build_bundle(manifest, klines,
                                     source=market_source),
                        _state(app, "data_store"), code,
                        required=manifest.get("required") or [],
                        optional=manifest.get("optional") or [])
                    klines = bundle.bars
                report = await asyncio.to_thread(
                    run_backtest_with_factory, klines, factory,
                    strategy_name=s.name, cash=cash, commission=commission,
                    **params)
                report = {**report, "market_source": market_source,
                          "params": params}
        except DerivedCoverageError as exc:
            await record_failure(str(exc), "DATA_DERIVED_MISSING")
            return {"ok": False, "backtest": None, "backtest_id": None,
                    "market_source": None, "error": str(exc)}
        except BacktestUnavailable as exc:
            await record_failure(str(exc), code)
            return {"ok": False, "backtest": None, "backtest_id": None,
                    "market_source": None, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 - 回测失败按错误回给前端
            err = f"回测失败：{exc}"
            await record_failure(err, code)
            return {"ok": False, "backtest": None, "backtest_id": None,
                    "market_source": None, "error": err}
        bt = await _state(app, "strategy").save_backtest(
            sid, market, code, count, report, owner_scope=owner.owner_scope)
        return {"ok": True, "backtest_id": bt.id, "backtest": report,
                "market_source": market_source, "code": code, "error": None,
                "data_check": data_check}

    @app.post("/api/strategy/{sid}/explain")
    async def strategy_explain(
            sid: str, body: dict[str, Any],
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """解释一次回测（W5-4）。DoD：解释里的每个数字都能在报告里找到同值。

        `verification.unverified` 非空即表示有一条数字对不上报告——这是 bug，不是文案问题。
        """
        explanation = await _state(app, "strategy").explain_backtest(
            sid, body.get("backtest_id"))
        if explanation is None:
            raise HTTPException(404, f"策略 {sid} 还没有可解释的回测（先跑一次回测）")
        return explanation.model_dump()

    @app.post("/api/strategy/{sid}/rollback")
    async def strategy_rollback(
            sid: str, body: dict[str, Any],
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        version = int(body.get("version", 0))
        s = await _state(app, "strategy").rollback(sid, version)
        if s is None:
            raise HTTPException(404, f"版本 {version} 不存在")
        return s.model_dump()

    @app.delete("/api/strategy/{sid}")
    async def strategy_delete(
            sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        ok = await _state(app, "strategy").delete(sid)
        if not ok:
            raise HTTPException(404, f"策略 {sid} 不存在")
        return {"deleted": sid}

    @app.get("/api/strategy/{sid}/backtest")
    async def strategy_backtests(
            sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        bts = await _state(app, "strategy").list_backtests(sid)
        return {"count": len(bts), "items": [b.model_dump() for b in bts]}

    # --- 策略运行实例（单机模式闭环：运行策略 = sim/live）--------------------

    @app.get("/api/run/channels")
    async def run_channels() -> dict[str, Any]:
        """实盘通道白名单（fqgate/guling）+ 就绪探测，供启动弹窗渲染。"""
        manager: RunManager = _state(app, "runs")
        items: list[dict[str, Any]] = []
        for code in sorted(LIVE_CHANNELS):
            entry = _state(app, "channel_registry").get(code)
            spec = entry.spec if entry else None
            gate = await manager._channel_readiness(code)  # noqa: SLF001 - 同包复用
            items.append({
                "code": code,
                "label": getattr(spec, "label", code) if spec else code,
                "ready": gate["ready"],
                "blockReason": gate["reason"],
            })
        return {"count": len(items), "items": items}

    @app.post("/api/runs")
    async def run_create(req: RunCreateRequest,
                         owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        manager: RunManager = _state(app, "runs")
        # 启动前体检：门禁开启时必需数据缺失直接拒绝，不让实例起来后每 tick 空转
        _strategy = await _state(app, "strategy").get(req.strategyId)
        if _strategy is not None:
            await _enforce_data_gate(_strategy, req.mode)
        account_slot = int(req.accountSlot or 0)
        if account_slot:
            svc: AccountService = _state(app, "accounts")
            acct = svc.get(account_slot)
            if acct is None:
                raise HTTPException(400, f"执行账户 slot {account_slot} 不存在")
            if not acct.enabled:
                raise HTTPException(
                    400, f"执行账户「{acct.name or '账户 ' + str(account_slot)}」已停用，先启用再启动")
        try:
            run = await manager.start_run(
                strategy_id=req.strategyId, mode=req.mode,
                channel=req.channel, symbols=req.symbols,
                capital=req.capital, tick_interval=req.tickInterval,
                owner_scope=owner.owner_scope, owner_id=owner.owner_id,
                account_slot=account_slot)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        if req.mode == "live":
            # 实盘启动落审计：谁在什么时候用哪个通道启动了哪个策略
            try:
                write_audit(
                    _state(app, "settings").data_dir / "quant_desk.sqlite3",
                    audit_actor(owner.owner_scope, owner.owner_id),
                    "run_start_live",
                    json.dumps({"runId": run.id, "strategyId": req.strategyId,
                                "channel": req.channel,
                                "accountSlot": account_slot,
                                "capital": req.capital,
                                "symbols": req.symbols}, ensure_ascii=False))
            except Exception as exc:  # noqa: BLE001 - 审计失败不影响启动
                logger.warning("实盘启动审计写入失败：%s", exc)
        _state(app, "hub").publish({
            "type": "run_status", "run_id": run.id,
            "strategy_id": run.strategy_id, "status": run.status,
            "mode": run.mode, "channel": run.channel,
        })
        return run.to_dict()

    @app.get("/api/runs")
    async def run_list(status: str | None = None,
                       owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        store: RunStore = _state(app, "run_store")
        runs = store.list(owner_scope=owner.owner_scope,
                          owner_id=owner.owner_id, status=status or "")
        return {"count": len(runs),
                "items": [r.to_dict() for r in runs]}

    @app.get("/api/runs/{run_id}")
    async def run_detail(run_id: str, events_limit: int = 50,
                         owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        store: RunStore = _state(app, "run_store")
        run = require_run_owned(store, run_id, owner)
        return {**run.to_dict(),
                "events": store.list_events(run_id, limit=min(events_limit, 200))}

    @app.post("/api/runs/{run_id}/stop")
    async def run_stop(run_id: str,
                       owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        manager: RunManager = _state(app, "runs")
        require_run_owned(_state(app, "run_store"), run_id, owner)
        try:
            run = await manager.stop_run(run_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        _state(app, "hub").publish({
            "type": "run_status", "run_id": run_id,
            "strategy_id": run.strategy_id, "status": "stopped"})
        return run.to_dict()

    @app.delete("/api/runs/{run_id}")
    async def run_delete(run_id: str,
                         owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        manager: RunManager = _state(app, "runs")
        require_run_owned(_state(app, "run_store"), run_id, owner)
        try:
            await manager.delete_run(run_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"deleted": run_id}

    @app.post("/api/runs/{run_id}/tick")
    async def run_tick(run_id: str,
                       owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """手动触发一次信号探测与执行（不受交易时段限制，用于验证链路）。"""
        manager: RunManager = _state(app, "runs")
        require_run_owned(_state(app, "run_store"), run_id, owner)
        try:
            return await manager.manual_tick(run_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # --- 能力解锁状态（实盘 / 风控强平；兑换已停用）---------------------------

    @app.get("/api/rewards/status")
    async def rewards_status() -> dict[str, Any]:
        store: RewardStore = _state(app, "rewards")
        return store.status()

    @app.post("/api/rewards/redeem")
    async def rewards_redeem(req: RewardRedeemRequest) -> dict[str, Any]:
        store: RewardStore = _state(app, "rewards")
        try:
            return store.redeem(req.code)
        except RewardError as exc:
            raise HTTPException(400, str(exc)) from exc

    # --- 本机风控：自动扫描 + 手动强平 ---------------------------------------

    @app.get("/api/risk/control")
    async def risk_control_status() -> dict[str, Any]:
        service: RiskControlService = _state(app, "risk_control")
        return await service.status()

    @app.put("/api/risk/control")
    async def risk_control_update(req: RiskControlUpdateRequest) -> dict[str, Any]:
        service: RiskControlService = _state(app, "risk_control")
        try:
            return service.update(enabled=req.enabled, rules=req.rules,
                                  live_enabled=req.liveEnabled)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc

    @app.post("/api/risk/force-close")
    async def risk_force_close(request: Request) -> dict[str, Any]:
        service: RiskControlService = _state(app, "risk_control")
        owner = get_owner_context(request)
        # 系统级风控（本机单例）只盯单机/游客账本：在线账号请求强平若放行，
        # 会去平掉别人的纸面持仓。账号态直接拒绝，避免跨归属操作。
        if owner.owner_scope == "PERSON":
            raise HTTPException(
                403, "系统级风控只覆盖本机单机账本，当前账号没有可强平的模拟持仓")
        try:
            result = await service.force_close_all()
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        return {**result, "status": await service.status()}

    @app.get("/api/risk/events")
    async def risk_events(limit: int = 50) -> dict[str, Any]:
        service: RiskControlService = _state(app, "risk_control")
        items = service.events(limit=limit)
        return {"count": len(items), "items": items}

    # --- 策略衰减监控（方案 4.8）--------------------------------------------

    @app.get("/api/strategy/{sid}/decay")
    async def strategy_decay(
            sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """策略衰减监控指标与状态（方案 4.8）。

        5 项指标：滚动胜率/回撤/夏普/连亏天数/信号量异常。
        三级处置：黄（推送）/橙（自动暂停）/红（自动停用）。
        不可关闭，只能调阈值。
        """
        status = await _state(app, "decay").evaluate(sid)
        return {
            "strategy_id": sid,
            "overall_level": status.overall_level,
            "action": status.action,
            "action_reason": status.action_reason,
            "can_disable": status.can_disable,
            "metrics": [m.__dict__ for m in status.metrics],
        }

    @app.post("/api/strategy/{sid}/decay/evaluate")
    async def strategy_decay_evaluate(
            sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """手动触发衰减评估并执行自动处置（橙→暂停，红→停用）。"""
        decay: DecayService = _state(app, "decay")
        status = await decay.evaluate(sid)
        action_result = ""
        if status.action in ("pause", "stop"):
            action_result = await decay.apply_action(status)
            # 自动处置会改策略状态，推送给前端
            _state(app, "hub").publish({
                "type": "strategy_status",
                "strategy_id": sid,
                "status": "stopped",
                "decay_action": status.action,
                "decay_reason": status.action_reason,
            })
        return {
            "strategy_id": sid,
            "overall_level": status.overall_level,
            "action": status.action,
            "action_reason": status.action_reason,
            "action_result": action_result,
            "metrics": [m.__dict__ for m in status.metrics],
        }

    # --- 策略广场（方案 4.5.3）---------------------------------------------

    @app.get("/api/strategy-plaza")
    async def plaza_list(source: str | None = None,
                         tag: str | None = None) -> dict[str, Any]:
        """策略广场列表。只共享代码，不做收益排行。"""
        items = _state(app, "plaza").list(source=source, tag=tag)
        return {"count": len(items),
                "items": [s.to_dict() for s in items]}

    @app.get("/api/strategy-plaza/{plaza_id}")
    async def plaza_detail(plaza_id: str) -> dict[str, Any]:
        ps = _state(app, "plaza").get(plaza_id)
        if ps is None:
            raise HTTPException(404, f"广场策略 {plaza_id} 不存在")
        # 详情页顺手给出「以你本机当前能力能不能跑」：导入前就能看到缺什么，
        # 而不是点导入才吃 409。列表接口不加，避免 N 条策略各跑一次体检。
        registry: DataRegistry = _state(app, "data_registry")
        manifest = normalize_manifest(ps.data_requirements, params={})
        data_check = check_manifest(
            manifest, await asyncio.to_thread(registry.matrix),
            mode="backtest", enabled=True,
            quality_events=_recent_quality_events("inconsistent"))
        return {**ps.to_dict(), "dataCheck": data_check}

    @app.post("/api/strategy-plaza")
    async def plaza_publish(req: dict[str, Any]) -> dict[str, Any]:
        """发布策略到广场。

        上架只校验代码沙箱与数据契约形状，不检查发布者本机是否刚好有数据；
        订阅方导入时才按自己的数据能力做门禁。
        """
        code = str(req.get("code", ""))
        check = check_sandbox(code)
        if not check.passed:
            raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
        raw = req.get("dataRequirements", req.get("data_requirements"))
        manifest = normalize_manifest(raw, params={})
        ps = _state(app, "plaza").publish(
            name=str(req.get("name", "")),
            description=str(req.get("description", "")),
            code=code,
            author=str(req.get("author", "anonymous")),
            tags=req.get("tags", []),
            explanation=str(req.get("explanation", "")),
            data_requirements=manifest)
        return ps.to_dict()

    @app.post("/api/strategy-plaza/{plaza_id}/import")
    async def plaza_import(plaza_id: str) -> dict[str, Any]:
        """导入广场策略到"我的策略"（复制，与原作者解耦）。

        导入时重新跑沙箱校验，并按本机能力矩阵做数据门禁；manifest 缺失的
        老条目按 bar.daily 推断，不因升级而无法导入。
        """
        from ..strategy import StrategyCreate
        ps = _state(app, "plaza").get(plaza_id)
        if ps is None:
            raise HTTPException(404, f"广场策略 {plaza_id} 不存在")
        check = check_sandbox(ps.code)
        if not check.passed:
            raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
        manifest = normalize_manifest(ps.data_requirements, params={})
        registry: DataRegistry = _state(app, "data_registry")
        data_check = check_manifest(
            manifest, await asyncio.to_thread(registry.matrix),
            mode="backtest", enabled=True,
            quality_events=_recent_quality_events("inconsistent"))
        if data_check.get("blocked"):
            raise HTTPException(409, detail={
                "code": "DATA_GATE_BLOCKED",
                "message": data_check.get("summary")
                or "本机缺少该策略必需的数据能力",
                "dataCheck": data_check,
            })
        strategy = await _state(app, "strategy").create(StrategyCreate(
            name=f"{ps.name}（导入）", description=ps.description,
            code=ps.code, explanation=ps.explanation,
            tags=ps.tags + ["imported"], source="web",
            data_requirements=manifest))
        _state(app, "plaza").increment_download(plaza_id)
        return {"plaza_id": plaza_id, "strategy_id": strategy.id,
                "sandbox": check.model_dump(), "dataCheck": data_check}

    # --- 策略资金分配（方案 4.5.7）-----------------------------------------

    @app.get("/api/allocation")
    async def allocation_summary() -> dict[str, Any]:
        """资金分配总览：总资金、默认方法、各策略的分配与可用额度。"""
        svc: AllocationService = _state(app, "allocation")
        return svc.summary()

    @app.get("/api/strategy/{sid}/allocation")
    async def allocation_get(
            sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """获取单个策略的资金分配配置。"""
        svc: AllocationService = _state(app, "allocation")
        sa = svc.get_allocation(sid)
        if sa is None:
            return {"strategy_id": sid, "configured": False,
                    "available": svc.get_available_capital(sid)}
        return {
            "strategy_id": sid,
            "configured": True,
            "method": sa.method,
            "fixed_capital": sa.fixed_capital,
            "weight": sa.weight,
            "used_capital": sa.used_capital,
            "available": svc.get_available_capital(sid),
        }

    @app.put("/api/strategy/{sid}/allocation")
    async def allocation_set(
            sid: str, body: dict[str, Any],
            _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
        """设置策略资金分配。

        method: equal（等权）/ sharpe（按夏普加权）/ risk_parity（风险平价）/ fixed（固定上限）
        fixed_capital: fixed 模式下的固定资金上限
        weight: 权重（equal/sharpe/risk_parity 用）
        """
        svc: AllocationService = _state(app, "allocation")
        method = str(body.get("method", "equal"))
        if method not in ("equal", "sharpe", "risk_parity", "fixed"):
            raise HTTPException(400, "method 必须是 equal/sharpe/risk_parity/fixed")
        try:
            sa = svc.set_strategy_allocation(
                sid, method=method,
                fixed_capital=float(body.get("fixed_capital", 0.0) or 0.0),
                weight=float(body.get("weight", 1.0) or 1.0))
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, f"参数错误：{exc}") from exc
        return {
            "strategy_id": sid,
            "method": sa.method,
            "fixed_capital": sa.fixed_capital,
            "weight": sa.weight,
            "available": svc.get_available_capital(sid),
        }

    @app.post("/api/allocation/reset-daily")
    async def allocation_reset_daily() -> dict[str, Any]:
        """每日重置各策略已用资金（由定时任务或人工触发）。"""
        svc: AllocationService = _state(app, "allocation")
        svc.reset_daily_usage()
        return {"reset": True}

    # --- Octop · AI 对话（主入口）----------------------------------------

    @app.post("/api/chat")
    async def chat(body: dict[str, Any]) -> dict[str, Any]:
        """和首席量化交易员 Octop 对话。

        body: {"message": "买入 600000 1000 股"}
        返回：reply（文本）、tool_calls（工具调用轨迹）、advice_card（建议卡片，如有）
        """
        agent: AgentService = _state(app, "agent")
        message = str(body.get("message", ""))
        resp = await agent.chat(message)
        return {
            "reply": resp.reply,
            "tool_calls": [
                {"name": c.name, "args": c.args, "result": c.result,
                 "ok": c.ok, "duration_ms": c.duration_ms}
                for c in resp.tool_calls
            ],
            "advice_card": resp.advice_card,
        }

    # --- 交易规则引擎（方案 4.6）--------------------------------------------

    @app.get("/api/trading-rules")
    async def trading_rules_get() -> dict[str, Any]:
        return _state(app, "trading_rules").summary()

    @app.put("/api/trading-rules")
    async def trading_rules_update(body: dict[str, Any]) -> dict[str, Any]:
        """更新 A 股交易规则配置（方案 4.6）。

        可开关项：t_plus_1 / price_limit / suspend / stamp_duty / transfer_fee / qty_round
        可调项：commission_rate / stamp_duty_rate / price_limit_pct / st_price_limit_pct
        默认配置 = 真实 A 股规则。
        """
        rules: TradingRules = _state(app, "trading_rules")
        bool_fields = ("t_plus_1", "price_limit", "suspend",
                       "stamp_duty", "transfer_fee", "qty_round")
        float_fields = ("commission_rate", "stamp_duty_rate",
                        "transfer_fee_rate", "price_limit_pct", "st_price_limit_pct")
        for f in bool_fields:
            if f in body:
                attr = f"enable_{f}"
                setattr(rules, attr, bool(body[f]))
        for f in float_fields:
            if f in body and body[f] is not None:
                setattr(rules, f, float(body[f]))
        return rules.summary()

    # --- 紧急处置（方案 4.7）-----------------------------------------------

    async def _run_emergency(action: str, coro: Any) -> dict[str, Any]:
        try:
            result = await coro
        except EmergencyCooldownError as exc:
            raise HTTPException(
                429, str(exc),
                headers={"Retry-After": str(exc.remaining)}) from exc
        _state(app, "hub").publish({
            "type": "emergency", "action": action, "result": result})
        return result

    @app.post("/api/emergency/all-stop")
    async def emergency_all_stop() -> dict[str, Any]:
        return await _run_emergency(
            "all_stop", _state(app, "emergency").all_stop(_state(app, "strategy")))

    @app.post("/api/emergency/all-close")
    async def emergency_all_close(channel: str = "guling",
                                  price_source: str | None = None) -> dict[str, Any]:
        """一键全平。

        ``channel=fqgate`` 时必须转限价单：取不到最新价的标的会**跳过并计入 no_price**，
        绝不凭猜的价格发单。默认 ``guling`` 行为与原来完全一致（IOC + 空价）。
        """
        client = _read_client(app, channel)
        return await _run_emergency(
            "all_close",
            _state(app, "emergency").all_close(
                client, channel=channel, price_source=price_source,
                quote_last=lambda symbol: _quote_last_price(app, symbol)))

    @app.post("/api/emergency/cancel")
    async def emergency_cancel(channel: str = "guling") -> dict[str, Any]:
        client = _read_client(app, channel)
        return await _run_emergency(
            "cancel",
            _state(app, "emergency").emergency_cancel(
                client, channel=channel, security_of=_security_of_order))

    @app.post("/api/emergency/tighten")
    async def emergency_tighten() -> dict[str, Any]:
        return await _run_emergency(
            "tighten", _state(app, "emergency").tighten_risk(_state(app, "risk")))

    @app.get("/api/emergency/audit")
    async def emergency_audit() -> dict[str, Any]:
        return {"log": _state(app, "emergency").audit_log()}

    # --- 策略级风控（方案 4.5.5）-------------------------------------------

    @app.get("/api/strategy-risk/{strategy_id}")
    async def strategy_risk_status(strategy_id: str) -> dict[str, Any]:
        gates: dict = _state(app, "strategy_risk_gates")
        gate = gates.get(strategy_id)
        if gate is None:
            return {"strategy_id": strategy_id, "status": "未配置策略级风控"}
        return {"strategy_id": strategy_id, "status": gate.status()}

    @app.post("/api/strategy-risk/{strategy_id}/check")
    async def strategy_risk_check(strategy_id: str, body: dict[str, Any]) -> dict[str, Any]:
        gates: dict = _state(app, "strategy_risk_gates")
        if strategy_id not in gates:
            gates[strategy_id] = StrategyRiskGate(StrategyRiskConfig())
        gate = gates[strategy_id]
        result = gate.check_signal(
            body.get("symbol", ""), float(body.get("value", 0)),
            float(body.get("total_asset", 0)))
        return {"ok": result.ok, "reason": result.reason}

    # --- 模拟盘 Paper Trading（方案 4.5.6）---------------------------------

    def _paper_account_for(request: Request) -> PaperTradingAccount:
        """按归属取模拟盘账本：在线账号只看到自己那本，单机/游客沿用旧账本。"""
        book: PaperAccountBook = _state(app, "paper_book")
        owner = get_owner_context(request)
        return book.get(owner.owner_scope, owner.owner_id)

    @app.get("/api/paper-trading/summary")
    async def paper_summary(request: Request) -> dict[str, Any]:
        account = _paper_account_for(request)
        data = account.summary()
        data["ownerScope"] = get_owner_context(request).owner_scope
        return data

    @app.post("/api/paper-trading/buy")
    async def paper_buy(body: dict[str, Any], request: Request) -> dict[str, Any]:
        account: PaperTradingAccount = _paper_account_for(request)
        return account.buy(body.get("symbol", ""), int(body.get("qty", 0)),
                           float(body.get("price", 0)))

    @app.post("/api/paper-trading/sell")
    async def paper_sell(body: dict[str, Any], request: Request) -> dict[str, Any]:
        account: PaperTradingAccount = _paper_account_for(request)
        return account.sell(body.get("symbol", ""), int(body.get("qty", 0)),
                            float(body.get("price", 0)))

    @app.post("/api/paper-trading/settle")
    async def paper_settle(request: Request) -> dict[str, Any]:
        """即时刷新交易日与 T+1 可用量（不推进天数、不解锁当日买入）。

        模拟交易日现在由日历推算（见 ``_trading_days_since``），按钮只做一次刷新，
        不再能靠点击堆出「模拟满 20 个交易日」。
        顺带用 FQGate 交易日历修正本地节假日文件：取不到网关时沿用原日历，
        不会把天数抹掉（``sync_holidays`` 内部 fail-open）。
        """
        account: PaperTradingAccount = _paper_account_for(request)
        calendar = await sync_holidays(getattr(app.state, "fqgate", None), account)
        return {"settled": True, "trading_days": account.sync_day(),
                "calendar": calendar}

    @app.post("/api/paper-trading/deposit")
    async def paper_deposit(body: dict[str, Any],
                            request: Request) -> dict[str, Any]:
        """模拟盘入金（不改实盘、不改券商账户，只动本地纸面账本）。"""
        account: PaperTradingAccount = _paper_account_for(request)
        result = account.deposit(body.get("amount", 0),
                                 str(body.get("note") or ""))
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("reason"))
        return result

    @app.post("/api/paper-trading/withdraw")
    async def paper_withdraw(body: dict[str, Any],
                             request: Request) -> dict[str, Any]:
        account: PaperTradingAccount = _paper_account_for(request)
        result = account.withdraw(body.get("amount", 0),
                                  str(body.get("note") or ""))
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("reason"))
        return result

    @app.post("/api/paper-trading/reset")
    async def paper_reset(body: dict[str, Any],
                          request: Request) -> dict[str, Any]:
        """重置模拟盘：清空持仓与成交，按新本金重来。

        破坏性操作，必须显式 ``confirm=true``，避免误触把历史模拟记录清掉。
        """
        if body.get("confirm") is not True:
            raise HTTPException(status_code=400, detail="重置需要 confirm=true")
        account: PaperTradingAccount = _paper_account_for(request)
        result = account.reset(body.get("initial_cash", 1_000_000),
                               str(body.get("note") or ""))
        if not result.get("ok"):
            raise HTTPException(status_code=400, detail=result.get("reason"))
        return result

    @app.get("/api/paper-trading/can-go-live")
    async def paper_can_go_live(request: Request, min_days: int = 20,
                                backtest_win_rate: float = 0.0) -> dict[str, Any]:
        account: PaperTradingAccount = _paper_account_for(request)
        # 天数按日历推算：先刷新一次，避免门槛用到上次打开页面时的旧值
        account.refresh_availability()
        return account.can_go_live(min_days=min_days,
                                   backtest_win_rate=backtest_win_rate)

    # --- 本机脉搏：本机账本 / 本机实盘结算，不经过云端 ------------------------
    #
    # 单机模式只看本机，在线模式看「本机 + 云端」。云端面板（/quant/monitor/*）
    # 只认云端成交流水，本机模拟盘与 guling 实盘运行不在云端台账里，所以这里
    # 用本机数据按同一口径重放一份，供前端拆成两个区域展示。

    def _local_curve_metrics(points: list[dict[str, Any]]) -> dict[str, Any]:
        """净值点 → 与云端同构的指标；算不出来的一律 null，不拿 0 顶替。"""
        navs = [float(p["nav"]) for p in points if p.get("nav") is not None]
        metrics: dict[str, Any] = {
            "cumReturn": None, "maxDrawdown": None,
            "pointCount": len(points), "volatility": None, "sharpe": None}
        if not navs:
            return metrics
        metrics["cumReturn"] = round((navs[-1] - 1.0) * 100, 4)
        peak = navs[0]
        drawdown = 0.0
        for nav in navs:
            peak = max(peak, nav)
            if peak > 0:
                drawdown = max(drawdown, (peak - nav) / peak)
        metrics["maxDrawdown"] = round(drawdown * 100, 4)
        if len(navs) >= 2:
            returns = [navs[i] / navs[i - 1] - 1.0
                       for i in range(1, len(navs)) if navs[i - 1]]
            if returns:
                mean = sum(returns) / len(returns)
                var = sum((r - mean) ** 2 for r in returns) / len(returns)
                std = math.sqrt(var)
                metrics["volatility"] = round(std * math.sqrt(252) * 100, 4)
                if std > 1e-12:
                    metrics["sharpe"] = round(mean / std * math.sqrt(252), 4)
        return metrics

    def _replay_equity(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """按日重放「现金 + 持仓成本」得到净值曲线（成本法，不含浮动盈亏）。

        事件 kind：deposit / withdraw / buy / sell。现金与本金基数同步变动，
        入金/出金当天 nav 不会凭空跳一下；买入只扣费用、卖出只加成交净额。
        首个事件日补一个 nav=1.0 的起点，只有一天成交时也能画出线。
        """
        dated = [e for e in events if (e.get("ts") or "")[:10]]
        if not dated:
            return []
        dated.sort(key=lambda e: str(e.get("ts")))
        by_day: dict[str, list[dict[str, Any]]] = {}
        for e in dated:
            by_day.setdefault(str(e["ts"])[:10], []).append(e)

        cash = 0.0
        base = 0.0
        positions: dict[str, list[float]] = {}
        points: list[dict[str, Any]] = [
            {"date": str(dated[0]["ts"])[:10], "nav": 1.0}]
        for day in sorted(by_day):
            for e in by_day[day]:
                kind = e.get("kind")
                amount = float(e.get("amount") or 0.0)
                if kind == "deposit":
                    cash += amount
                    base += amount
                elif kind == "withdraw":
                    cash -= amount
                    base = max(0.0, base - amount)
                elif kind in ("buy", "sell"):
                    qty = float(e.get("qty") or 0)
                    value = float(e.get("value") or 0.0)
                    fee = float(e.get("fee") or 0.0)
                    symbol = str(e.get("symbol") or "")
                    if kind == "buy":
                        cash -= value + fee
                        held, avg = positions.get(symbol, [0.0, 0.0])
                        total = held + qty
                        positions[symbol] = [
                            total, (avg * held + value) / total if total else 0.0]
                    else:
                        cash += value - fee
                        held, avg = positions.get(symbol, [0.0, 0.0])
                        left = max(0.0, held - qty)
                        if left <= 1e-9:
                            positions.pop(symbol, None)
                        else:
                            positions[symbol] = [left, avg]
            equity = cash + sum(q * a for q, a in positions.values())
            nav = equity / base if base > 1e-9 else 1.0
            points.append({"date": day, "nav": round(nav, 6)})
        return points

    def _empty_curve(mode: str, base_capital: float,
                     note: str) -> dict[str, Any]:
        return {
            "hasData": False,
            "source": mode.lower(),
            "baseCapital": round(float(base_capital or 0.0), 2),
            "tradeCount": 0,
            "startDate": "",
            "endDate": "",
            "points": [],
            "metrics": _local_curve_metrics([]),
            "note": note,
        }

    def _curve_payload(points: list[dict[str, Any]], base_capital: float,
                       trade_count: int, source: str,
                       note: str) -> dict[str, Any]:
        if not points:
            return _empty_curve(source, base_capital, note)
        return {
            "hasData": True,
            "source": source,
            "baseCapital": round(float(base_capital or 0.0), 2),
            "tradeCount": trade_count,
            "startDate": points[0]["date"],
            "endDate": points[-1]["date"],
            "points": points,
            "metrics": _local_curve_metrics(points),
            "note": note,
        }

    def _sim_curve(account: PaperTradingAccount) -> dict[str, Any]:
        trades = list(account.trades)
        flows = list(account.cash_flows)
        note = "本机模拟账本按成交日重放，持仓按成本价计（不含浮动盈亏）"
        if not trades:
            return _empty_curve("SIM", account.initial_cash, note)
        events: list[dict[str, Any]] = []
        reset_idx = next((i for i, f in enumerate(flows) if f.kind == "reset"),
                         None)
        if reset_idx is None:
            # 当前本金 = 期初本金 + 入金 - 出金，反推期初本金，避免入金被算两遍
            deposits = sum(float(f.amount) for f in flows if f.kind == "deposit")
            withdraws = sum(float(f.amount) for f in flows if f.kind == "withdraw")
            principal = account.initial_cash - deposits + withdraws
            events.append({"ts": account.started_at, "kind": "deposit",
                           "amount": max(0.0, principal)})
        else:
            reset = flows[reset_idx]
            events.append({"ts": reset.timestamp, "kind": "deposit",
                           "amount": float(reset.amount)})
            flows = flows[reset_idx + 1:]
        for f in flows:
            if f.kind in ("deposit", "withdraw"):
                events.append({"ts": f.timestamp, "kind": f.kind,
                               "amount": float(f.amount)})
        for t in trades:
            events.append({"ts": t.timestamp, "kind": t.side,
                           "symbol": t.symbol, "qty": t.qty,
                           "value": t.value, "fee": t.cost})
        return _curve_payload(_replay_equity(events), account.initial_cash,
                              len(trades), "sim", note)

    def _live_runs(owner: OwnerContext) -> list:
        store: RunStore = _state(app, "run_store")
        return [r for r in store.list(owner_scope=owner.owner_scope,
                                      owner_id=owner.owner_id)
                if r.mode == "live"]

    def _live_filled_orders(runs: list) -> list[dict]:
        if not runs:
            return []
        store: RunStore = _state(app, "run_store")
        return [o for o in store.list_orders([r.id for r in runs])
                if int(o.get("filled_qty") or 0) > 0]

    def _live_curve(owner: OwnerContext) -> dict[str, Any]:
        runs = _live_runs(owner)
        base_capital = sum(float(r.capital or 0.0) for r in runs)
        note = "本机实盘运行按成交日重放，持仓按成本价计（不含手续费与浮动盈亏）"
        filled = _live_filled_orders(runs)
        if not filled:
            return _empty_curve("LIVE", base_capital, note)
        # 每个实盘实例的初始资金按创建日入账：实例上线当天 nav 不会被本金抬高
        events: list[dict[str, Any]] = [
            {"ts": r.created_at, "kind": "deposit",
             "amount": float(r.capital or 0.0)} for r in runs]
        for o in filled:
            qty = int(o.get("filled_qty") or 0)
            events.append({
                "ts": o.get("created_at") or "",
                "kind": "buy" if o.get("side") == "buy" else "sell",
                "symbol": o.get("symbol") or "",
                "qty": qty,
                "value": qty * float(o.get("price") or 0.0),
                "fee": 0.0,
            })
        return _curve_payload(_replay_equity(events), base_capital,
                              len(filled), "live", note)

    def _pulse_order_dist(entries: list[dict[str, Any]],
                          days: int) -> dict[str, Any]:
        """按标的聚合买/卖笔数与成交额；窗口按自然日（含今天）。"""
        days = max(1, int(days or 1))
        today = datetime.now().strftime("%Y-%m-%d")
        start = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
        buckets: dict[str, dict[str, Any]] = {}
        buy_count = sell_count = 0
        buy_amount = sell_amount = 0.0
        for e in entries:
            ts = str(e.get("ts") or "")
            if ts[:10] < start:
                continue
            qty = float(e.get("qty") or 0)
            if qty <= 0:
                continue
            amount = qty * float(e.get("price") or 0.0)
            symbol = str(e.get("symbol") or "—")
            bucket = buckets.setdefault(symbol, {
                "symbol": symbol, "count": 0, "buyCount": 0, "sellCount": 0,
                "amount": 0.0, "buyAmount": 0.0, "sellAmount": 0.0})
            bucket["count"] += 1
            bucket["amount"] += amount
            if str(e.get("side")) == "buy":
                buy_count += 1
                buy_amount += amount
                bucket["buyCount"] += 1
                bucket["buyAmount"] += amount
            else:
                sell_count += 1
                sell_amount += amount
                bucket["sellCount"] += 1
                bucket["sellAmount"] += amount
        rows = sorted(buckets.values(), key=lambda r: r["amount"], reverse=True)
        for row in rows:
            for key in ("amount", "buyAmount", "sellAmount"):
                row[key] = round(row[key], 2)
        return {
            "days": days,
            "fromDate": start,
            "toDate": today,
            "total": buy_count + sell_count,
            "buyCount": buy_count,
            "sellCount": sell_count,
            "buyAmount": round(buy_amount, 2),
            "sellAmount": round(sell_amount, 2),
            "bySymbol": rows,
            "updatedAt": datetime.now().isoformat(timespec="seconds"),
        }

    @app.get("/api/local-pulse/equity-curve")
    async def local_pulse_equity_curve(request: Request,
                                       mode: str = "SIM") -> dict[str, Any]:
        if mode.upper() == "LIVE":
            return _live_curve(get_owner_context(request))
        return _sim_curve(_paper_account_for(request))

    @app.get("/api/local-pulse/order-dist")
    async def local_pulse_order_dist(request: Request, mode: str = "SIM",
                                     days: int = 1) -> dict[str, Any]:
        if mode.upper() == "LIVE":
            orders = _live_filled_orders(_live_runs(get_owner_context(request)))
            entries = [{"ts": o.get("created_at"), "symbol": o.get("symbol"),
                        "side": o.get("side"), "qty": o.get("filled_qty"),
                        "price": o.get("price")} for o in orders]
            return _pulse_order_dist(entries, days)
        account = _paper_account_for(request)
        entries = [{"ts": t.timestamp, "symbol": t.symbol, "side": t.side,
                    "qty": t.qty, "price": t.price} for t in account.trades]
        return _pulse_order_dist(entries, days)

    # --- LLM 配置（个人中心 → LLM 模型） ------------------------------------

    @app.get("/api/llm/config")
    async def llm_get_config() -> dict[str, Any]:
        """读取 LLM 配置（API Key 脱敏）。"""
        svc: LlmConfigService = _state(app, "llm")
        return svc.get_masked()

    @app.put("/api/llm/config")
    async def llm_update_config(body: dict[str, Any]) -> dict[str, Any]:
        """更新 LLM 配置。

        - api_key 传空字符串或不传 → 保留原值（避免误清空）
        - 启用 LLM 时必须有 API Key（否则 400）
        - 切换供应商时自动填充默认 base_url / model（若用户未显式指定）
        """
        svc: LlmConfigService = _state(app, "llm")
        enabled = bool(body.get("enabled", svc.get().enabled))
        # 校验：启用时必须有 key（保留原值也算有）
        existing_key = svc.get().api_key
        new_key = body.get("api_key")
        has_key = bool(new_key) or bool(existing_key)
        if enabled and not has_key:
            raise HTTPException(400, "启用 LLM 时必须填写 API Key")
        svc.update(**body)
        return svc.get_masked()

    @app.post("/api/llm/test")
    async def llm_test_connection() -> dict[str, Any]:
        """测试 LLM 连通性：发一条最小 chat completion 请求。

        返回 {ok, latency_ms, model} 或 {ok: false, error}。
        走 OpenAI 兼容协议（DeepSeek / 通义 / 智谱 / Kimi / 自定义 均兼容）。
        """
        import time
        svc: LlmConfigService = _state(app, "llm")
        cfg = svc.get()
        if not cfg.api_key:
            return {"ok": False, "error": "未配置 API Key"}
        if not cfg.base_url or not cfg.model:
            return {"ok": False, "error": "base_url 或 model 未配置"}

        url = cfg.base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {cfg.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": cfg.model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 10,
            "temperature": 0,
        }
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, headers=headers, json=payload)
            latency_ms = int((time.perf_counter() - t0) * 1000)
            if resp.status_code != 200:
                detail = resp.text[:300]
                return {"ok": False, "error": f"HTTP {resp.status_code}: {detail}",
                        "latency_ms": latency_ms}
            data = resp.json()
            model = data.get("model") or cfg.model
            return {"ok": True, "latency_ms": latency_ms, "model": model}
        except httpx.ConnectError as exc:
            return {"ok": False, "error": f"连接失败：{exc}"}
        except httpx.TimeoutException:
            return {"ok": False, "error": "请求超时（15s）"}
        except Exception as exc:
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    # --- 实时事件流（受控端上下线/委托变化） ---------------------------------

    @app.websocket("/api/ws/events")
    async def events(ws: WebSocket) -> None:
        await ws.accept()
        hub: TraderHub = _state(app, "hub")
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        unsubscribe = hub.subscribe(lambda e: queue.put_nowait(e))
        try:
            await ws.send_json({"type": "hello", "sessions": hub.snapshot()})
            while True:
                event = await queue.get()
                await ws.send_json(event)
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            logger.debug("事件流断开：%s", exc)
        finally:
            unsubscribe()

    return app


app = create_app()
