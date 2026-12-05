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
from dataclasses import asdict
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
from ..clients import (
    FQGateUnavailable,
    KKDateClient,
    KKTradeClient,
    MarketService,
    MarketUnavailable,
    TraderClient,
    new_client_order_id,
)
from ..clients.fqgate_trade import infer_market, security_from_order_row
from ..clients.kktrade import KKTradeConfig
from ..config import get_settings
from ..core import (
    CONTRACT_GATE_ENFORCED,
    LIVE_CHANNELS,
    MARKET_SOURCE_OFFLINE,
    AdviceCreate,
    AdviceDecide,
    AdviceRevise,
    AdviceService,
    AdviceStateError,
    AgentService,
    AIEngine,
    AlertCreate,
    ChannelRegistry,
    DecayService,
    LlmClient,
    MemoryCreate,
    MemoryUpdate,
    MonitorEngine,
    PositionRow,
    RiskControlService,
    RiskGate,
    Rule,
    RuleEngine,
    RunManager,
    RunStore,
    SettleTask,
    StrategySignalCreate,
    apply_quotes,
    build_daily_review,
    build_risk_overview,
    build_weekly_review,
    ensure_default_rules,
    explain_alert,
    get_registry,
    make_advice_service,
    make_allocation_service,
    make_memory_service,
    make_plaza_service,
    make_strategy_control_service,
    make_strategy_service,
    make_trust_service,
    normalize_positions,
    sample_klines,
    sync_stop_loss_rules,
)
from ..core_launcher import ensure as ensure_core
from ..core_status import CoreStatus
from ..data import (
    DataRegistry,
    DataResolver,
    DataStore,
    attach_derived,
    probe_fqgate,
)
from ..data.bundle import build_bundle
from ..data.gate import gate_enabled
from ..data.importer import (
    FileImporter,
)
from ..data.manifest import ManifestError
from ..data.store import canonical_symbol
from ..emergency import EmergencyCooldownError, EmergencyService
from ..fees import FeeProfile
from ..fingerprint import BUILD_FINGERPRINT_ENGINE, log_startup_fingerprint
from ..llm_config import LlmConfigService
from ..local.adopt import AdoptError, adopt_guest_data, preview_guest_data
from ..local.business_sync import BusinessSyncBridge
from ..local.confirm import ConfirmError, ConfirmGuard
from ..local.guest_profile import audit as write_audit
from ..local.ops import ops_report, purge_all_local_data, purge_data_history, purge_synced
from ..local.order_gate import audit_actor, check_channel_order_access, check_order_source
from ..local.receipt import (
    ReceiptStore,
    build_receipt,
    position_view,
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
from ..paper_trading import PaperAccountBook, PaperTradingAccount
from ..presence import PresenceReporter, register_presence_api
from ..relay import READONLY_METHODS, TraderHub, ws_router
from ..relay import local_fqgate as lf  # noqa: F401  legacy 兼容：部分历史接口仍引用该模块
from ..relay import local_trader as lt  # noqa: F401  legacy 兼容：部分历史接口仍引用该模块
from ..relay.hub import TraderOffline, TraderTimeout
from ..rewards import RewardError, RewardStore
from ..strategy_risk import StrategyRiskConfig, StrategyRiskGate
from ..trading_calendar import sync_holidays
from ..trading_rules import TradingRules
from .context import OwnerContext, get_owner_context
from .routers import backtest as backtest_router
from .routers import data_capability as data_capability_router
from .routers import local_sync as local_sync_router
from .routers import strategy as strategy_router
from .routers import strategy_plaza as strategy_plaza_router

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
        cached = read_cache(Path(settings.data_dir) / "quant_desk.sqlite3")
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

    ``fqgate``（历史键，语义已是 KKTrade）→ ``KKTradeClient``（实现 TraderClient
    兼容只读接口 ``balance/position/orders_active/orders_filled/settlement/query_order``）；
    ``guling`` / ``relay`` / 空 → ``TraderClient``（legacy relay，仅历史数据回看）。

    未知或尚未实现只读的通道直接 400：宁可报"这接口不支持该通道"，
    也不要拿 relay 的持仓去冒充 KKTrade 的持仓。
    """
    code = (channel or "fqgate").strip().lower()
    if code == "fqgate":
        return _state(app, "fqgate_trade")
    if code in ("guling", "relay"):
        return _state(app, "trader")
    registry = getattr(app.state, "channel_registry", None)
    if registry is not None and registry.get(code) is not None:
        raise HTTPException(400, f"通道 {code} 暂未实现只读查询（资金/持仓/委托）")
    raise HTTPException(400, f"未知通道 {channel!r}")


# 6 位 A 股代码（relay 侧的「证券代码」列按这个校验，避免把合同编号当代码）
_SIX_DIGITS = re.compile(r"\d{6}")


async def _quote_last_price(app: FastAPI, symbol: str) -> float | None:
    """全平取价：行情最新价。行情不可用/没有该标的时返回 None，由调用方拒发。"""
    market: MarketService = _state(app, "market")
    try:
        snaps = await market.quote_snapshots([symbol])
    except Exception as exc:  # noqa: BLE001 - 取价失败只导致该标的跳过，不中断全平
        logger.warning("全平取价失败（%s）：%s", symbol, exc)
        return None
    for snap in snaps:
        try:
            price = float(snap.get("price") or 0)
        except (TypeError, ValueError):
            continue
        if price > 0:
            return price
    return None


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
            blockers.append("QD_KKTRADE_ALLOW_LIVE=false：客户端只预演，不下发到 kktrade")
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


async def _warm_data_capabilities(registry: DataRegistry, client: KKDateClient) -> None:
    """启动时后台探一遍 kkdate 能力，让设置页首屏直接有结论。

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
    core = ensure_core()
    app.state.core_status = core.status
    app.state.core_process = core
    hub = TraderHub(
        call_timeout_secs=settings.relay.call_timeout_secs,
        pair_code_ttl_secs=settings.relay.pair_code_ttl_secs,
    )
    kkdate = KKDateClient(settings.kkdate.base_url, settings.kkdate.timeout_secs)
    risk = RiskGate(settings.risk, settings.data_dir / "risk_state.json")
    trader = TraderClient(hub, risk)
    market = MarketService(kkdate)
    ai_engine = AIEngine(settings.ai, market)
    if settings.ai.enabled:
        ai_engine.load_default_model()
    else:
        logger.info("AI 推理已通过 QD_AI_ENABLED=false 关闭")
    advice_service, advice_store = make_advice_service(
        settings.data_dir / "quant_desk.sqlite3")
    memory_service, memory_store = make_memory_service(
        settings.data_dir / "quant_desk.sqlite3")
    trust_service = make_trust_service(settings.risk, advice_service, memory_service)
    strategy_service, strategy_store = make_strategy_service(
        settings.data_dir / "quant_desk.sqlite3")
    strategy_control_service = make_strategy_control_service(strategy_store)
    decay_service = DecayService(advice_service, strategy_service)
    account_service = AccountService(settings.data_dir / "accounts.json")
    plaza_service = make_plaza_service(settings.data_dir / "quant_desk.sqlite3")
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
    # http 模式下建议库归 kkcore，钩子已在 kkcore 侧挂好（写发生在那边）。
    if advice_store is not None:
        advice_store.on_change = BusinessSyncBridge(sync_outbox).emit_row
    allocation_service = make_allocation_service(settings.data_dir / "allocation.json")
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
        from ..core import MarketSnapshot, QuoteData
        snap = MarketSnapshot()
        snap.trader_online = False
        # 单机模式不依赖 guling 中继：实盘健康看 kktrade 网关是否可达。
        try:
            await kktrade_trade.health()
            snap.trader_online = True
        except Exception:
            snap.trader_online = False
        snap.trader_expected = bool(
            account_service.has_live_account()
            or any(getattr(r, "mode", "") == "live" for r in run_store.list()))
        try:
            await kkdate.health()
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
    app.state.fqgate = kkdate  # 兼容旧读取点：语义已是 kkdate
    app.state.kkdate = kkdate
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

    # 通道协议注册表：注入 kktrade 客户端，供 PreGate 探测。
    # 通道 code 仍是历史键 ``fqgate``，但实际发包与只读查询只走 kktrade。
    kktrade_cfg = KKTradeConfig(
        base_url=settings.kktrade.base_url,
        timeout_secs=settings.kktrade.timeout_secs,
        token=settings.kktrade.token,
        token_file=settings.kktrade.token_file,
        account_id=settings.kktrade.account_id,
        allow_live=settings.kktrade.allow_live,
    )
    kktrade_trade = KKTradeClient(kktrade_cfg, risk=risk)
    registry = get_registry()
    registry.configure(fqgate_client=kktrade_trade, guling_trader=trader)
    app.state.channel_registry = registry
    app.state.kktrade = kktrade_trade
    # 兼容旧读取点：``fqgate_trade`` 现在就是 kktrade 客户端
    app.state.fqgate_trade = kktrade_trade

    # 实盘发包开关恢复：env 未显式设置时以 trade_config.json 为准（UI 开关写的）。
    # 2.0.1 新键是 QD_KKTRADE_ALLOW_LIVE；旧键 QD_FQGATE_TRADE_ALLOW_LIVE 仍兼容读取。
    if os.environ.get("QD_KKTRADE_ALLOW_LIVE") is None:
        if os.environ.get("QD_FQGATE_TRADE_ALLOW_LIVE") is not None:
            kktrade_trade.cfg.allow_live = str(
                os.environ["QD_FQGATE_TRADE_ALLOW_LIVE"]).strip().lower() in (
                    "1", "true", "yes", "on")
        else:
            saved_allow = bool(_load_trade_config(settings).get("allow_live", False))
            kktrade_trade.cfg.allow_live = saved_allow
        if kktrade_trade.cfg.allow_live:
            logger.info("已恢复 KKTrade 实盘发包开关（allow_live=True）")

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
        paper_account=paper_account, fqgate_trade=kktrade_trade,
        trader=trader, registry=registry, rewards=reward_store,
        trading_rules=trading_rules, risk_control=risk_control,
        advice=advice_service, paper_book=paper_book,
        data_store=data_store, accounts=account_service)
    # 实盘兜底强平要读 run 的成本价并走同一条下单/风控链路，创建后回注
    risk_control.attach_runs(run_manager)
    app.state.runs = run_manager
    app.state.run_store = run_store
    app.state.rewards = reward_store
    app.state.risk_control = risk_control

    # 2.0.1 三端拆分：客户端不再自动拉起 guling-trader / FQGate。
    # 行情由 kkdate 负责、实盘由 kktrade 负责，二者由用户/安装器独立管理；
    # 客户端只连接并展示状态，避免「策略软件偷偷启动交易软件」的边界混乱。
    app.state.local_trader = {
        "enabled": False, "running": False,
        "reason": "2.0.1 起实盘统一走 kktrade，客户端不再拉起 guling-trader",
    }
    app.state.local_fqgate = {
        "enabled": False, "running": False,
        "reason": "2.0.1 起行情统一走 kkdate，客户端不再拉起 FQGate",
        "base_url": settings.kkdate.base_url,
    }
    app.state.local_kktrade = {
        "enabled": True, "base_url": settings.kktrade.base_url,
        "reason": "kktrade 由用户独立启动；客户端只连接",
    }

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
                _warm_data_capabilities(data_registry, kkdate))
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
        await monitor.stop()
        core.stop()
        await kkdate.aclose()
        await kktrade_trade.aclose()
        if advice_store is not None:
            advice_store.close()
        if strategy_store is not None:
            strategy_store.close()
        if memory_store is not None:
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


# 引擎能力契约版本：客户端拿 /api/health 的这个值判断「运行时包是不是旧版本」。
# 1 = 一期单机/在线数据域（storage_state / run_target / outbox local_only）；
# 2 = 二期：cloud-link 的 409 SYNC_CONFLICT（known_cloud_rev）与 outbox 策略白名单。
# 只增不减：新增能力时抬这个数，并在这里写清「第几版包含什么」。
API_CONTRACT = 2


def create_app() -> FastAPI:
    settings = get_settings()
    # 构建指纹（版权哨兵）：见 docs/ip-watch/FINGERPRINTS.md
    log_startup_fingerprint(logger)
    app = FastAPI(title="QuantDesk", version="0.1.0", lifespan=lifespan)
    app.state.health_cache = {"ts": 0.0, "value": None}
    app.state.core_status = CoreStatus("inproc", True, "内核运行于本进程")

    @app.middleware("http")
    async def guard_core_ready(request: Request, call_next):
        """内核未就绪时降级为只读：写请求直接 503，避免半可用状态下误下单。"""
        status = app.state.core_status
        write = request.method in {"POST", "PUT", "PATCH", "DELETE"}
        if write and not status.ready and not request.url.path.startswith(("/api/health", "/api/local/")):
            return JSONResponse(
                status_code=503,
                content={"code": "CORE_UNAVAILABLE", "msg": "内核服务未就绪", "detail": status.reason},
            )
        return await call_next(request)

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

    # P2b-2：网关自报凭证注入（仅回环，token 只在内存；缺失期间不上报）
    presence_reporter = PresenceReporter()

    def _presence_status() -> dict[str, Any]:
        """自报状态取本机 Provider 实测缓存，不写死「未知」（C4）。"""
        try:
            market_snapshot = _state(app, "market").availability() or {}
            market_status = str(market_snapshot.get("status") or "UNKNOWN")
        except Exception:  # noqa: BLE001 - 探测异常按不可用上报
            market_status = "UNAVAILABLE"
        trade_status = str(getattr(app.state, "execution_status", "UNKNOWN") or "UNKNOWN")
        return {
            "marketStatus": market_status,
            "tradeStatus": trade_status,
            "capabilities": {"source": "quant-desk"},
        }

    presence_reporter.set_status_provider(_presence_status)
    register_presence_api(app, presence_reporter)
    presence_reporter.start()
    app.state.presence_reporter = presence_reporter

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
        fqgate: KKDateClient = _state(app, "fqgate")
        kktrade: KKTradeClient = _state(app, "kktrade")

        # 并发探，且每项都封顶 3.5s：/api/health 被桌面壳按 6s 超时读取，
        # kktrade 的默认 15s 业务超时若直接套在这里，网关半死不活时引擎会被误杀重启。
        market_res, th_res, state_res = await asyncio.gather(
            asyncio.wait_for(fqgate.health(), timeout=3.0),
            asyncio.wait_for(kktrade.health(), timeout=3.0),
            asyncio.wait_for(kktrade.client_state(), timeout=3.5),
            return_exceptions=True,
        )
        if isinstance(market_res, Exception):
            market_ok, market_err = False, (str(market_res) or "kkdate 健康探测超时")[:200]
        else:
            market_ok, market_err = True, None

        trader_ok = False
        trader_err = None
        channel_state: dict[str, Any] = {}
        if isinstance(th_res, Exception):
            trader_err = str(th_res)[:200]
        else:
            trader_ok = True
            state = state_res
            if isinstance(state, Exception):
                trader_err = str(state)[:200]
            elif getattr(state, "ok", False) and isinstance(state.data, dict):
                # /api/health 被前端高频轮询：只带判活用的小字段，不能把 kktrade
                # /v1/status 的整包（含 channels 列表）塞进来，否则每次 10s 轮询都传几十 KB。
                src = state.data
                channel_state = {
                    key: src.get(key) for key in (
                        "running", "loggedIn", "selectedAccountName",
                        "selectedAccountId", "tradingMode", "allowLive",
                        "liveReady", "blockedReason",
                    )
                }
            elif getattr(state, "error", None):
                trader_err = str(state.error)[:200]
        payload = {
            "ok": True,
            # 能力契约版本：打包运行时包与源码不一致时（D-03），客户端据此提示
            # 「引擎需更新」，而不是等人上传到云端才发现冲突没被拦。
            "api_contract": API_CONTRACT,
            "core_backend": app.state.core_status.as_dict(),
            # 解释器自报家门：桌面壳靠它判断"端口上那个实例是不是我该复用的那个"，
            # 以及回测组件在不在（回退到没装依赖的解释器时，这里会明确说缺什么）
            "runtime": _runtime_info(),
            # 引擎代码指纹（桌面壳启动时经 KK_ENGINE_FP 注入）：升级客户端后随包
            # 源码变了，桌面壳凭它识别并替换仍在跑旧代码的实例，而不是盲目复用。
            "engine_fp": os.environ.get("KK_ENGINE_FP", ""),
            # 构建指纹（版权哨兵）：与源码同源的固定串，用于甄别同源复制
            "build_fp": BUILD_FINGERPRINT_ENGINE,
            "market": {"online": market_ok, "error": market_err,
                       "base_url": fqgate.base_url, "provider": "kkdate"},
            "trader": {
                "online": trader_ok, "error": trader_err,
                "provider": "kktrade", "base_url": kktrade.cfg.base_url,
                "channel_healthy": bool(channel_state.get("running")),
                "account_ready": bool(channel_state.get("loggedIn")),
                "live_ready": bool(channel_state.get("liveReady")),
                "blocked_reason": channel_state.get("blockedReason"),
            },
            # 旧字段保留形状，前端存量只读点不至于 KeyError；语义已切到新网关
            "local_trader": dict(_state(app, "local_trader")),
            "local_fqgate": {**dict(_state(app, "local_fqgate")),
                             "process_running": market_ok},
            "kkdate": {"online": market_ok, "base_url": fqgate.base_url},
            "kktrade": {"online": trader_ok, "base_url": kktrade.cfg.base_url,
                        "channel_state": channel_state},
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
        _state(app, "settings")
        fqgate_trade = _state(app, "fqgate_trade")
        return {
            "ok": True,
            "allowLive": bool(getattr(fqgate_trade.cfg, "allow_live", False)),
            "envOverride": os.environ.get("QD_KKTRADE_ALLOW_LIVE") is not None,
        }

    @app.post("/api/trade-config")
    async def update_trade_config(req: TradeConfigUpdate, request: Request) -> dict[str, Any]:
        """运行时翻转 KKTrade 实盘发包开关并持久化。

        这是客户端侧的第二道开关；kktrade 自身的 ``KKTRADE_ALLOW_LIVE`` 没开时，
        写单仍会被网关 dry-run 拒绝。仅限本机调用（X-KK-Local-Token）。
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

    async def _gateway_status() -> dict[str, Any]:
        kkdate: KKDateClient = _state(app, "kkdate")
        kktrade: KKTradeClient = _state(app, "kktrade")
        market_ok = False
        market_error = None
        try:
            await kkdate.health()
            market_ok = True
        except Exception as exc:
            market_error = str(exc)[:200]
        trade_ok = False
        trade_error = None
        try:
            await kktrade.health()
            trade_ok = True
        except Exception as exc:
            trade_error = str(exc)[:200]
        return {
            "kkdate": {"online": market_ok, "base_url": kkdate.base_url,
                       "error": market_error, "role": "行情取数"},
            "kktrade": {"online": trade_ok, "base_url": kktrade.cfg.base_url,
                        "error": trade_error, "role": "实盘下单"},
            "legacy": {
                "fqgate": {"enabled": False,
                           "reason": "2.0.1 起行情走 kkdate，客户端不再连接/拉起 FQGate"},
                "guling": {"enabled": False,
                           "reason": "2.0.1 起实盘走 kktrade，客户端不再连接/拉起 guling-trader"},
            },
        }

    @app.get("/api/local-gateways/status")
    async def local_gateways_status() -> dict[str, Any]:
        return {"ok": True, **(await _gateway_status())}

    @app.get("/api/local-fqgate/status")
    async def local_fqgate_status() -> dict[str, Any]:
        """兼容旧路径：返回 kkdate / kktrade 网关状态，不再返回 FQGate 进程。"""
        data = await _gateway_status()
        return {"ok": True, **data, "deprecated": True}

    @app.post("/api/local-fqgate/launch")
    async def local_fqgate_launch(request: Request) -> dict[str, Any]:
        """2.0.1 起不再由客户端拉起 FQGate；保留路径给出明确迁移提示。"""
        expected = os.environ.get("KK_LOCAL_TOKEN")
        if expected:
            provided = request.headers.get("X-KK-Local-Token", "")
            if not hmac.compare_digest(provided, expected):
                raise HTTPException(status_code=401, detail="invalid local token")
        return {
            "ok": False, "launched": False, "running": False,
            "reason": "deprecated",
            "message": "2.0.1 起行情由 kkdate 负责、实盘由 kktrade 负责；"
                       "请启动这两个网关，客户端不再拉起 FQGate。",
        }

    @app.get("/api/risk/overview")
    async def risk_overview(request: Request,
                            channel: str = "fqgate") -> dict[str, Any]:
        """风险三指标：集中度 / 今日盈亏 / 日内额度。

        三项出自同一份持仓快照（按 ``channel`` 取数：默认 fqgate / KKTrade，可传其他已注册通道），
        行情只取一次。行情不可用时今日盈亏返回 ``value=None`` + 原因——绝不写 0，
        界面据此显示「不可用」而不是「今天没亏」。
        """
        code_channel = (channel or "fqgate").strip().lower()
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
            # 空仓也是有效的模拟账户：工作台仍要显示现金与总资产，
            # 不能因为 rows 为空就把整个账户当成「不可用」。
            source = "paper"
            paper_account = {"cash": account.cash, "initial_cash": account.initial_cash}
        else:
            paper_account = None

        quotes_online = False
        quotes_error: str | None = None
        if rows:
            market: MarketService = _state(app, "market")
            try:
                # 必须走 quote_snapshots：它会把 FQGate 的 data.records /
                # 字段编号（5/6/10）归一成 symbol/price/prev_close。
                # 直接解析原始响应，会得到「行情在线但没有持仓报价」。
                snaps = await market.quote_snapshots(
                    [r.symbol for r in rows][:20], strict=True)
                apply_quotes(rows, snaps)
                quotes_online = bool(snaps)
                if not snaps:
                    quotes_error = "行情接口未返回持仓报价"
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
            extras={"live_error": live_error or None, "channel": code_channel,
                    "paper_account": paper_account},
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

    # --- P0 数据能力层：端点已拆到 api/routers/data_capability.py（批次 C2 第三刀）--
    app.include_router(data_capability_router.router)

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



    async def _enforce_data_gate(s, mode: str):
        """策略数据门禁实现已随策略路由迁出；运行实例创建仍要用它，这里只做委托。"""
        return await strategy_router._enforce_data_gate(app, s, mode)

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

    @app.post("/api/local/ops/purge-all")
    async def local_ops_purge_all() -> dict[str, Any]:
        """一键清空本机全部业务数据（策略/版本/回测/账本/台账/记忆/告警/配置）。

        高危不可逆：前端两步复核后调用；只清本机，不动云端副本。
        返回 restartRequired=True：后端内存态需重启引擎才彻底复位。
        """
        return await asyncio.to_thread(purge_all_local_data, _state(app, "settings").data_dir)

    # 云端增量拉取四点端已拆到 api/routers/local_sync.py（批次 C2 第一刀）。
    # 归属库路径以 state 注入，路由侧不再依赖 create_app 的闭包变量。
    app.state.adopt_db_path = _adopt_db_path
    app.include_router(local_sync_router.router)


    # --- 行情（FQGate 直连） -------------------------------------------------

    @app.get("/api/market/health")
    async def market_health() -> dict[str, Any]:
        """行情健康是状态查询，不是失败：FQGate 不可达时返回 online=false 而不是 500。

        红线条：界面必须能说「行情不可用」。抛 500 只会让前端拿到一句
        Internal Server Error，既分不清是引擎挂了还是行情源没启动，
        也容易让调用方回退到演示数据。
        """
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            data = await fqgate.health()
        except FQGateUnavailable as exc:
            return {"online": False, "error": str(exc), "base_url": fqgate.base_url}
        if not isinstance(data, dict):
            data = {"raw": data}
        data.setdefault("online", True)
        data.setdefault("base_url", fqgate.base_url)
        return data

    @app.get("/api/runtime/providers")
    async def runtime_providers(
        owner: OwnerContext = Depends(get_owner_context),
    ) -> dict[str, Any]:
        """本机 Provider 可用性快照：前端状态栏与 P2b 代报心跳统一消费。

        探测失败不是接口失败：始终 200，状态里如实写 UNAVAILABLE / SIM_ONLY，
        页面不得把「探测不到」显示成「在线」。
        """
        market: MarketService = _state(app, "market")
        if not market.availability().get("checked_at"):
            await market.probe()
        execution: dict[str, Any] = {
            "status": "UNAVAILABLE", "detail": "", "checked_at": None,
        }
        try:
            kktrade: KKTradeClient = _state(app, "kktrade")
            health = await kktrade.health()
            state = str(health.get("status") or health.get("code") or "").lower()
            execution = {
                "status": "LIVE_READY" if state in ("ok", "healthy", "ready") else "SIM_ONLY",
                "detail": str(health.get("status") or state or "unknown"),
                "checked_at": time.time(),
            }
        except Exception as exc:  # noqa: BLE001 - 探测失败必须如实降级
            execution["detail"] = str(exc)

        # 模式切换守卫（AC-12）：只查本机，不依赖云端
        live_runs: list = []
        unconfirmed_orders: list = []
        try:
            run_store: RunStore = _state(app, "run_store")
            live_runs = [
                r for r in run_store.list(
                    owner_scope=owner.owner_scope, owner_id=owner.owner_id
                )
                if str(getattr(r, "mode", "")).lower() == "live"
            ]
            if live_runs:
                rows = run_store.list_orders([r.id for r in live_runs])
                unconfirmed_orders = [
                    o for o in rows
                    if str(o.get("state") or o.get("status") or "").lower()
                    in ("submitted_unconfirmed", "unknown", "pending")
                ]
        except Exception as exc:  # noqa: BLE001
            logger.warning("模式切换守卫查询失败: %s", exc)
        guard = {
            "can_switch_to_standalone": not live_runs and not unconfirmed_orders,
            "live_run_count": len(live_runs),
            "unconfirmed_order_count": len(unconfirmed_orders),
            "reason": (
                "存在 LIVE 运行实例" if live_runs
                else ("存在未确认资金动作" if unconfirmed_orders else "")
            ),
        }
        # 供 presence 自报读取最近一次实测结论（C4：不写死状态）
        app.state.execution_status = execution["status"]
        return {
            "market": market.availability(),
            "execution": execution,
            "mode_guard": guard,
        }

    def _endpoints_file() -> Path:
        return _state(app, "settings").data_dir / "runtime_endpoints.json"

    def _saved_endpoints() -> dict[str, str]:
        try:
            raw = json.loads(_endpoints_file().read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except Exception:  # noqa: BLE001 - 配置文件不存在/损坏都按空处理
            return {}

    def _loopback_url(url: str) -> str:
        value = url.strip().rstrip("/")
        if not value.startswith(("http://127.0.0.1:", "http://localhost:", "http://[::1]:")):
            raise HTTPException(400, "仅允许本机回环地址（127.0.0.1 / localhost / ::1）")
        return value

    @app.get("/api/runtime/endpoints")
    async def runtime_endpoints_get() -> dict[str, Any]:
        kkdate: KKDateClient = _state(app, "kkdate")
        kktrade: KKTradeClient = _state(app, "kktrade")
        saved = _saved_endpoints()
        return {
            "kkdate_url": saved.get("kkdate_url") or kkdate.base_url,
            "kktrade_url": saved.get("kktrade_url") or kktrade.cfg.base_url,
            "defaults": {
                "kkdate_url": "http://127.0.0.1:8787",
                "kktrade_url": "http://127.0.0.1:17800",
            },
        }

    @app.post("/api/runtime/endpoints")
    async def runtime_endpoints_set(patch: dict[str, Any]) -> dict[str, Any]:
        saved = _saved_endpoints()
        if patch.get("kkdate_url") is not None:
            saved["kkdate_url"] = _loopback_url(str(patch["kkdate_url"]))
            _state(app, "kkdate").base_url = saved["kkdate_url"]
        if patch.get("kktrade_url") is not None:
            saved["kktrade_url"] = _loopback_url(str(patch["kktrade_url"]))
            kktrade: KKTradeClient = _state(app, "kktrade")
            kktrade.cfg.base_url = saved["kktrade_url"]
            await kktrade.aclose()  # base_url 变了必须重建 httpx client
        _endpoints_file().write_text(
            json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return await runtime_endpoints_get()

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
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            return await fqgate.trading_days(req.start_date, req.end_date)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/market/search-symbols")
    async def market_search_symbols(req: SearchSymbolsRequest) -> dict[str, Any]:
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            return await fqgate.search_symbols(req.pattern, req.need_market)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.post("/api/market/complete-code")
    async def market_complete_code(req: CompleteCodeRequest) -> dict[str, Any]:
        fqgate: KKDateClient = _state(app, "fqgate")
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
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            return await fqgate.stock_cn(req.limit, req.offset)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    # --- 会话登录（FQGate 直连） --------------------------------------------

    @app.post("/api/market/login")
    async def market_login(req: LoginRequest) -> dict[str, Any]:
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            return await fqgate.login(req.username, req.password)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/market/cached-login")
    async def market_cached_login(req: CachedLoginRequest) -> dict[str, Any]:
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            return await fqgate.cached_login(req.client_path)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/market/qr/begin")
    async def market_qr_begin() -> dict[str, Any]:
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            return await fqgate.qr_begin()
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.post("/api/market/qr/poll")
    async def market_qr_poll(req: QrPollRequest) -> dict[str, Any]:
        fqgate: KKDateClient = _state(app, "fqgate")
        try:
            return await fqgate.qr_poll(req.flow_id)
        except FQGateUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.delete("/api/market/session")
    async def market_logout() -> dict[str, Any]:
        fqgate: KKDateClient = _state(app, "fqgate")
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
    async def trader_balance(channel: str = "fqgate") -> dict[str, Any]:
        return await _query(_read_client(app, channel).balance)

    @app.get("/api/trader/position")
    async def trader_position(channel: str = "fqgate") -> dict[str, Any]:
        return await _query(_read_client(app, channel).position)

    @app.get("/api/trader/orders-active")
    async def trader_orders_active(channel: str = "fqgate") -> dict[str, Any]:
        return await _query(_read_client(app, channel).orders_active)

    @app.get("/api/trader/orders-filled")
    async def trader_orders_filled(channel: str = "fqgate") -> dict[str, Any]:
        return await _query(_read_client(app, channel).orders_filled)

    @app.get("/api/trader/watchlist")
    async def trader_watchlist(channel: str = "fqgate") -> dict[str, Any]:
        # fqgate 侧自选股属于行情账号（明确 unsupported），传 channel 就能看到真实原因，
        # 而不是继续拿 relay 的自选股冒充
        return await _query(_read_client(app, channel).watchlist)

    @app.get("/api/trader/accounts")
    async def trader_accounts(channel: str = "fqgate") -> dict[str, Any]:
        # fqgate 的 list_accounts 走插件交易通道的账户查询
        return await _query(_read_client(app, channel).list_accounts)

    @app.get("/api/trader/settlement")
    async def trader_settlement(date_range: str = "", channel: str = "fqgate") -> dict[str, Any]:
        # fqgate 侧 settlement 明确不支持（返回 failed + 原因），不做隐式兜底
        return await _query(lambda: _read_client(app, channel).settlement(date_range))

    @app.post("/api/trader/query-order")
    async def trader_query_order(req: QueryOrderRequest, channel: str = "fqgate") -> dict[str, Any]:
        if not req.client_order_id and not req.entrust_no:
            raise HTTPException(400, "client_order_id 与 entrust_no 至少给一个")
        return await _query(lambda: _read_client(app, channel).query_order(
            client_order_id=req.client_order_id, entrust_no=req.entrust_no,
            device_id=req.device_id))

    @app.get("/api/trader/tools")
    async def trader_tools(channel: str = "fqgate") -> dict[str, Any]:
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
        code_channel = (req.channel or "fqgate").strip().lower()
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
                code=req.stock_no, price=price_arg,
                amount=int(req.amount) if entry.spec.amount_type == "int"
                else str(int(req.amount)))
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

        client: KKTradeClient = _state(app, "fqgate_trade")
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
                code=req.stock_no, price=price_arg,
                amount=int(req.amount) if entry.spec.amount_type == "int"
                else str(int(req.amount)))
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
        code_channel = (req.channel or "fqgate").strip().lower()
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
            client: KKTradeClient = _state(app, "fqgate_trade")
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
                capital=float(req.get("capital", 0.0) or 0.0),
                commission_rate=float(req.get("commission_rate", 0.0003)),
                min_commission=float(req.get("min_commission", 5.0)),
                stamp_duty_rate=float(req.get("stamp_duty_rate", 0.001)),
                transfer_fee_rate=float(req.get("transfer_fee_rate", 0.00001)))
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

    # --- 回测端点已拆到 api/routers/backtest.py（批次 C2 第四刀）----------------
    app.include_router(backtest_router.router)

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
                        or "fqgate").strip().lower()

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
        accounts = _state(app, "accounts")
        out: list[dict[str, Any]] = []
        for sig in items:
            data = sig.model_dump()
            account = accounts.get(sig.account_slot) if sig.account_slot else None
            if not data.get("account_name") and account is not None:
                data["account_name"] = account.name or f"账户 {account.slot}"
            # 历史信号只有 price_ref：executed 的把参考价当成交价补上；未成交的
            # 仍保留"参考价"语义，金额只作预估。
            price = data.get("fill_price")
            if price is None and data.get("conflict_status") == "executed":
                price = data.get("price_ref")
                data["fill_price"] = price
            if data.get("amount") is None and price and sig.qty:
                data["amount"] = round(float(price) * int(sig.qty), 2)
            profile = FeeProfile(**data["fee_profile"]) if data.get("fee_profile") else (
                account.fee_profile() if account is not None else FeeProfile())
            data["fee_profile"] = profile.to_dict()
            if data.get("total_fee") is None and data.get("amount"):
                fee = profile.compute(float(data["amount"]), sig.side)
                data.update(fee.to_dict())
                data["fee_source"] = "estimated"
            elif data.get("total_fee") is not None and not data.get("fee_source"):
                data["fee_source"] = "paper" if sig.is_paper else "estimated"
            out.append(data)
        return {"count": len(out), "items": out}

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

    # 策略主体（产品线/版本/状态机/回测/衰减）与资金分配已拆到 api/routers/strategy.py（C2 第六刀）
    app.include_router(strategy_router.router)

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

    # 策略衰减端点已并入 api/routers/strategy.py

    # --- 策略广场端点已拆到 api/routers/strategy_plaza.py（批次 C2 第五刀）------
    # `_recent_quality_events` 是 create_app 内嵌函数，用 state 注入给路由。
    app.state.recent_quality_events = _recent_quality_events
    app.include_router(strategy_plaza_router.router)

    # 资金分配端点已并入 api/routers/strategy.py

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
    async def emergency_all_close(channel: str = "fqgate",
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
    async def emergency_cancel(channel: str = "fqgate") -> dict[str, Any]:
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

    async def _quote_map(symbols: list[str]) -> dict[str, float]:
        """持仓最新价；行情不可用就返回空，让曲线退回成本法而不是整条失败。"""
        pending = [s for s in symbols if s]
        if not pending:
            return {}
        market = getattr(app.state, "market", None)
        if market is None:
            return {}
        try:
            snaps = await asyncio.wait_for(
                market.quote_snapshots(pending), timeout=5.0)
        except Exception as exc:  # noqa: BLE001 - 取价失败只能降级，不能打断账本
            logger.warning("本机净值最新价获取失败，按成本价展示：%s", exc)
            return {}
        quotes: dict[str, float] = {}
        for snap in snaps or []:
            symbol = str(snap.get("symbol") or "")
            try:
                price = float(snap.get("price") or 0.0)
            except (TypeError, ValueError):
                continue
            if symbol and price > 0:
                quotes[symbol] = price
        return quotes

    def _mark_latest(points: list[dict[str, Any]], cash: float,
                     positions: dict[str, float], quotes: dict[str, float],
                     base_capital: float) -> bool:
        """把最后一点换成「现金 + 持仓 × 最新价」；缺价时不改，保持成本法。"""
        held = {s: float(q) for s, q in positions.items() if float(q) > 1e-9}
        if not points or not held or not quotes:
            return False
        if any(s not in quotes for s in held):
            return False
        market_value = sum(qty * quotes[sym] for sym, qty in held.items())
        base = float(base_capital or 0.0)
        if market_value <= 0 or base <= 1e-9:
            return False
        nav = (float(cash) + market_value) / base
        today = datetime.now().strftime("%Y-%m-%d")
        point = {"date": today, "nav": round(nav, 6)}
        if points[-1].get("date") == today:
            points[-1] = point
        else:
            points.append(point)
        return True

    async def _sim_curve(account: PaperTradingAccount) -> dict[str, Any]:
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
        points = _replay_equity(events)
        positions = {str(s): float(p.qty) for s, p in account.positions.items()}
        quotes = await _quote_map(list(positions))
        if _mark_latest(points, account.cash, positions, quotes,
                        account.initial_cash):
            note = "本机模拟账本：历史按成交日成本法，最新点按持仓现价估值（60 秒刷新）"
        return _curve_payload(points, account.initial_cash,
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

    async def _live_curve(owner: OwnerContext) -> dict[str, Any]:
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
        positions: dict[str, float] = {}
        cash = float(base_capital)
        for o in sorted(filled, key=lambda x: str(x.get("created_at") or "")):
            qty = float(o.get("filled_qty") or 0)
            value = qty * float(o.get("price") or 0.0)
            symbol = str(o.get("symbol") or "")
            events.append({
                "ts": o.get("created_at") or "",
                "kind": "buy" if o.get("side") == "buy" else "sell",
                "symbol": symbol,
                "qty": qty,
                "value": value,
                "fee": 0.0,
            })
            if o.get("side") == "buy":
                cash -= value
                positions[symbol] = positions.get(symbol, 0.0) + qty
            else:
                cash += value
                positions[symbol] = max(0.0, positions.get(symbol, 0.0) - qty)
        points = _replay_equity(events)
        quotes = await _quote_map([s for s, q in positions.items() if q > 0])
        if _mark_latest(points, cash, positions, quotes, base_capital):
            note = "本机实盘运行：历史按成交日成本法，最新点按持仓现价估值（60 秒刷新）"
        return _curve_payload(points, base_capital,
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
            return await _live_curve(get_owner_context(request))
        return await _sim_curve(_paper_account_for(request))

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


