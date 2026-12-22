"""通道可达性前置校验（PreGate）。

每通道独立的 ``PreGate`` 实现，在写请求（下单/撤单/改单）之前探测通道可达性，
决定 ``live_allowed``——即使 ``ALLOW_LIVE=1`` + ``DRY_RUN=0``，
PreGate 也可以强制降级为 dry_run（如 FQGate 当前查询阻塞时）。

设计原则：
- 只读探测，绝不下单
- 结果缓存 5s（与 health 缓存一致），``force=True`` 绕过
- ``live_allowed`` 由 ``spec.live_required_pregate_fields`` 驱动
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

from .specs import TradeChannelSpec, get_spec

if TYPE_CHECKING:
    from ..clients.fqgate_trade import FQGateTradeClient
    from ..clients.kktrade import KKTradeClient
    from ..clients.trader import TraderClient


@dataclass
class PreGateResult:
    """PreGate 探测结果。"""

    status: str
    """
    ready / login_required / query_blocked / not_available
    - ready: 通道可达，查询可用，可放行实盘（受 RiskGate/DryRun 进一步约束）
    - login_required: 未登录
    - query_blocked: 登录但查询不可用（如 FQGate 当前 profile_mismatch:102）
    - not_available: 通道未启动 / 客户端未注入
    """

    live_allowed: bool
    """是否允许放行实盘（Layer 2 之后真发包）"""

    fields: dict[str, bool] = field(default_factory=dict)
    """各前置字段探测结果（供 spec.live_required_pregate_fields 校验）"""

    details: dict[str, Any] = field(default_factory=dict)
    """探测细节（登录态、选中账户、阻塞原因等）"""

    block_reason: str | None = None
    """阻塞原因（status != ready 时必填）"""

    probed_at: float = field(default_factory=time.time)
    """探测时间戳"""

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "live_allowed": self.live_allowed,
            "fields": self.fields,
            "details": self.details,
            "block_reason": self.block_reason,
            "probed_at": self.probed_at,
        }


class PreGate(Protocol):
    """通道可达性前置校验协议。"""

    spec: TradeChannelSpec

    async def probe(self, *, force: bool = False) -> PreGateResult: ...


def _evaluate_live(spec: TradeChannelSpec, fields: dict[str, bool]) -> bool:
    """根据 spec.live_required_pregate_fields 判定 live_allowed。"""
    return all(fields.get(f, False) for f in spec.live_required_pregate_fields)


# ────────────────────────────────────────────────────────────────
# FQGatePreGate
# ────────────────────────────────────────────────────────────────

class FQGatePreGate:
    """FQGate 插件交易前置校验。

    探测链：
    1. ``client/state`` → ``loggedIn``
    2. ``summary`` → ``partial``（是否完整）
    3. ``xiadan/query(cmd_qu_zijin)`` → 是否 501 ``profile_mismatch:102``

    当前阻塞：查询返回 501 → ``query_available=False`` → ``live_allowed=False``。
    """

    spec = get_spec("kktrade")  # type: ignore[assignment]

    def __init__(self, client: FQGateTradeClient | None = None) -> None:
        self._client = client
        self._cache: PreGateResult | None = None
        self._cache_at: float = 0.0
        self._ttl: float = 5.0  # 与 health 缓存一致

    async def probe(self, *, force: bool = False) -> PreGateResult:
        if self._client is None:
            return PreGateResult(
                status="not_available",
                live_allowed=False,
                block_reason="FQGateTradeClient 未注入",
            )
        if not force and self._cache and (time.time() - self._cache_at) < self._ttl:
            return self._cache

        fields: dict[str, bool] = {}
        details: dict[str, Any] = {}
        block: str | None = None

        # 三个探测互不依赖，但各自都要连一次 FQGate 插件；交易端不在线时每次都要
        # 等到超时，串行实测 /api/trade-channels 要 6s+（通道页首屏就卡在那里）。
        # 先把三个请求都发出去，再按原顺序取结果，总耗时只取决于最慢的一次。
        state_task = asyncio.create_task(self._client.client_state())
        summary_task = asyncio.create_task(self._client.summary())
        query_task = asyncio.create_task(self._client.xiadan_query("cmd_qu_zijin"))

        # 1. client/state → loggedIn
        try:
            r = await state_task
            d = (r.data or {}).get("data", r.data) if isinstance(r.data, dict) else {}
            logged_in = bool(d.get("loggedIn"))
            fields["logged_in"] = logged_in
            details["loggedIn"] = logged_in
            details["running"] = d.get("running")
            # client/state 真实字段是 selectedAccountName / selectedAccountId；
            # 只读 selectedAccount 会永远是 None，用户看不到"当前选中的是哪个账户"。
            details["selectedAccount"] = d.get("selectedAccountName") or d.get("selectedAccount")
            details["selectedAccountId"] = d.get("selectedAccountId")
            details["tradingMode"] = d.get("selectedTradingMode") or d.get("tradingMode")
            details["pendingQueueCount"] = d.get("pendingQueueCount")
        except Exception as exc:
            fields["logged_in"] = False
            details["client_state_error"] = str(exc)[:200]
            block = f"client/state 探测失败: {exc}"

        # 2. summary → partial
        try:
            r = await summary_task
            d = (r.data or {}).get("data", r.data) if isinstance(r.data, dict) else {}
            fields["summary_ok"] = r.ok and not (d.get("partial") if isinstance(d, dict) else True)
            details["summary_partial"] = d.get("partial") if isinstance(d, dict) else None
        except Exception as exc:
            fields["summary_ok"] = False
            details["summary_error"] = str(exc)[:200]

        # 3. xiadan/query → query_available（关键：当前 501 阻塞点）
        try:
            r = await query_task
            # 501 profile_mismatch → query_blocked
            query_ok = r.ok and r.code not in ("501", "host_limited")
            fields["query_available"] = query_ok
            if not query_ok:
                upstream = (r.data or {}).get("errorCode") or (r.data or {}).get("reason") or r.message
                details["query_error"] = str(upstream)[:200]
                if "profile_mismatch" in str(upstream).lower() or "102" in str(r.code):
                    block = "xiadan_native_profile_mismatch:102 — 客户端版本未验证，原生查询不可用"
                else:
                    block = f"原生查询失败: {upstream}"
            else:
                details["balance_preview"] = str(r.data)[:120] if r.data else None
        except Exception as exc:
            fields["query_available"] = False
            details["query_error"] = str(exc)[:200]
            block = f"xiadan/query 探测失败: {exc}"

        # 判定 status
        # 把"同花顺当前选中的是哪个账户、是否已登录"写进阻断原因：
        # 只报 host_limited 时用户没法知道该去登录哪个账户（实测踩过）。
        acct = details.get("selectedAccount")
        mode = details.get("tradingMode")
        if not fields.get("logged_in"):
            status = "login_required"
            if acct:
                # 选中的是模拟账户时，引导切到真实券商账户而不是在模拟账户上登录——
                # 在模拟账户登录也能让 loggedIn=true，但下单会进模拟盘，实盘绝不能走这里。
                is_sim = "模拟" in str(acct) or (isinstance(mode, str) and "sim" in mode.lower())
                guide = (
                    "该账户是模拟账户：实盘请在交易端切换到真实券商账户并完成登录"
                    if is_sim
                    else "先在该账户上完成登录"
                )
                suffix = f"（同花顺当前选中账户：{acct}，loggedIn=false，{guide}）"
            else:
                suffix = "（同花顺客户端 loggedIn=false）"
            block = (block or "同花顺交易端未登录") + suffix
        elif not fields.get("query_available"):
            status = "query_blocked"
        else:
            status = "ready"

        result = PreGateResult(
            status=status,
            live_allowed=_evaluate_live(self.spec, fields),
            fields=fields,
            details=details,
            block_reason=block,
        )
        self._cache = result
        self._cache_at = time.time()
        return result


# ────────────────────────────────────────────────────────────────
# GulingPreGate
# ────────────────────────────────────────────────────────────────

class GulingPreGate:
    """guling-trader 中继前置校验。

    探测链：
    1. ``TraderHub.online`` → 受控端是否配对
    2. ``TraderClient.is_available``（可选探针）→ 通道是否可用；该方法不存在时退回 hub 连接状态
    """

    spec = get_spec("guling")  # type: ignore[assignment]

    def __init__(self, trader: TraderClient | None = None) -> None:
        self._trader = trader
        self._cache: PreGateResult | None = None
        self._cache_at: float = 0.0
        self._ttl: float = 5.0

    async def probe(self, *, force: bool = False) -> PreGateResult:
        if self._trader is None:
            return PreGateResult(
                status="not_available",
                live_allowed=False,
                block_reason="TraderClient 未注入",
            )
        if not force and self._cache and (time.time() - self._cache_at) < self._ttl:
            return self._cache

        fields: dict[str, bool] = {}
        details: dict[str, Any] = {}
        block: str | None = None

        # 1. hub online
        #    TraderClient 把 hub 存成公开属性 `self.hub`（clients/trader.py），旧的
        #    `_hub` 只出现在单测里。只读 `_hub` 会让"已配对在线"的 guling 永远被判
        #    "TraderHub 不可访问"——实测 health.sessions=1 却显示通道不可用就是这个原因。
        hub = getattr(self._trader, "_hub", None) or getattr(self._trader, "hub", None)
        if hub is not None:
            hub_online = bool(getattr(hub, "online", False))
            fields["hub_online"] = hub_online
            details["hub_online"] = hub_online
            details["pair_state"] = getattr(hub, "pair_state", None)
            if not hub_online:
                block = "中继未配对（受控端未连接）"
        else:
            fields["hub_online"] = False
            block = "TraderHub 不可访问"

        # 2. trader is_available
        #    TraderClient（guling 中继）并没有 is_available 方法——直接调用会把"接口不存在"
        #    误报成"通道不可用"（实测 details.trader_error = "'TraderClient' object has no
        #    attribute 'is_available'"）。没有该探针时退回 hub 连接状态，并在 details 里标明来源。
        probe = getattr(self._trader, "is_available", None)
        if callable(probe):
            try:
                available = await probe()
                fields["trader_available"] = bool(available)
                details["trader_available"] = available
            except Exception as exc:
                fields["trader_available"] = False
                details["trader_error"] = str(exc)[:200]
                if not block:
                    block = f"TraderClient 探测失败: {exc}"
        else:
            fields["trader_available"] = bool(fields.get("hub_online"))
            details["trader_probe"] = "unsupported:fallback_to_hub"

        status = "ready" if (fields.get("hub_online") and fields.get("trader_available")) else "login_required"

        result = PreGateResult(
            status=status,
            live_allowed=_evaluate_live(self.spec, fields),
            fields=fields,
            details=details,
            block_reason=block,
        )
        self._cache = result
        self._cache_at = time.time()
        return result


# ────────────────────────────────────────────────────────────────
# KKTradePreGate
# ────────────────────────────────────────────────────────────────

class KKTradePreGate:
    """kktrade 本机交易网关前置校验。

    与旧 FQGate 插件的差别：kktrade 自己维护通道健康、账户选择和
    ``allow_live``。这里只读探测这四项，任何一项不满足都强制 dry_run；
    不猜测、不绕过 kktrade 自己的写单开关。
    """

    spec = get_spec("kktrade")  # type: ignore[assignment]

    def __init__(self, client: KKTradeClient | None = None) -> None:
        self._client = client
        self._cache: PreGateResult | None = None
        self._cache_at: float = 0.0
        self._ttl: float = 5.0

    async def probe(self, *, force: bool = False) -> PreGateResult:
        if self._client is None:
            return PreGateResult(status="not_available", live_allowed=False,
                                 block_reason="KKTradeClient 未注入")
        if not force and self._cache and (time.time() - self._cache_at) < self._ttl:
            return self._cache

        fields: dict[str, bool] = {}
        details: dict[str, Any] = {}
        block: str | None = None

        health_task = asyncio.create_task(self._client.health())
        state_task = asyncio.create_task(self._client.client_state())
        try:
            await health_task
            fields["gateway_reachable"] = True
            details["gateway_reachable"] = True
        except Exception as exc:
            fields["gateway_reachable"] = False
            details["gateway_error"] = str(exc)[:200]
            block = f"kktrade 网关不可达: {exc}"

        state: dict[str, Any] = {}
        try:
            r = await state_task
            state = r.data if isinstance(r.data, dict) else {}
            channel = state.get("channel") or {}
            account = state.get("account") or {}
            fields["channel_healthy"] = bool(state.get("running"))
            fields["account_ready"] = bool(state.get("loggedIn")) and bool(
                state.get("selectedAccountId"))
            fields["live_ready"] = bool(state.get("liveReady")) and bool(state.get("allowLive"))
            details.update({
                "channel": channel,
                "account": account,
                "selectedAccount": state.get("selectedAccountName"),
                "selectedAccountId": state.get("selectedAccountId"),
                "tradingMode": state.get("tradingMode"),
                "allowLive": state.get("allowLive"),
                "liveReady": state.get("liveReady"),
            })
            if state.get("blockedReason"):
                block = str(state.get("blockedReason"))
            elif not fields["channel_healthy"]:
                block = "kktrade 通道未就绪"
            elif not fields["account_ready"]:
                block = "kktrade 尚未选择并连接账户"
            elif not fields["live_ready"]:
                block = "kktrade 自身未开启 allow_live（KKTRADE_ALLOW_LIVE=0）"
        except Exception as exc:
            fields.setdefault("channel_healthy", False)
            fields.setdefault("account_ready", False)
            fields.setdefault("live_ready", False)
            details["state_error"] = str(exc)[:200]
            block = block or f"kktrade status 探测失败: {exc}"

        if not fields.get("gateway_reachable"):
            status = "not_available"
        elif not fields.get("account_ready"):
            status = "login_required"
        elif not (fields.get("channel_healthy") and fields.get("live_ready")):
            status = "query_blocked"
        else:
            status = "ready"

        result = PreGateResult(
            status=status,
            live_allowed=_evaluate_live(self.spec, fields),
            fields=fields,
            details=details,
            block_reason=block,
        )
        self._cache = result
        self._cache_at = time.time()
        return result


# ────────────────────────────────────────────────────────────────
# 工厂
# ────────────────────────────────────────────────────────────────

_PREGATE_CLASSES = {
    "FQGatePreGate": FQGatePreGate,
    "KKTradePreGate": KKTradePreGate,
    "GulingPreGate": GulingPreGate,
}


def make_pregate(spec: TradeChannelSpec, **deps: Any) -> PreGate | None:
    """按 spec.pregate_class 创建 PreGate 实例。

    依赖项通过 kwargs 注入（client / trader）。
    未实现的通道返回 None。
    """
    cls = _PREGATE_CLASSES.get(spec.pregate_class)
    if cls is None:
        return None
    if spec.code == "kktrade":
        return cls(client=deps.get("fqgate_client"))  # type: ignore[arg-type]
    if spec.code == "guling":
        return cls(trader=deps.get("guling_trader"))  # type: ignore[arg-type]
    return cls()  # type: ignore[call-arg]
