"""通道可达性前置校验（PreGate）。

每通道独立的 ``PreGate`` 实现，在写请求（下单/撤单/改单）之前探测通道可达性，
决定 ``live_allowed``——即使 ``ALLOW_LIVE=1`` + ``DRY_RUN=0``，
PreGate 也可以强制降级为 dry_run（如 kktrade 通道未就绪时）。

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
    from ..clients.kktrade import KKTradeClient


@dataclass
class PreGateResult:
    """PreGate 探测结果。"""

    status: str
    """
    ready / login_required / query_blocked / not_available
    - ready: 通道可达，查询可用，可放行实盘（受 RiskGate/DryRun 进一步约束）
    - login_required: 未登录
    - query_blocked: 登录但通道/账户未就绪（如 kktrade 未开启 allow_live）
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
# KKTradePreGate
# ────────────────────────────────────────────────────────────────

class KKTradePreGate:
    """kktrade 本机交易网关前置校验。

    kktrade 自己维护通道健康、账户选择和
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

_PREGATE_CLASSES = {"KKTradePreGate": KKTradePreGate}


def make_pregate(spec: TradeChannelSpec, **deps: Any) -> PreGate | None:
    """按 spec.pregate_class 创建 PreGate 实例。

    依赖项通过 kwargs 注入（``kktrade_client``）；未实现的通道返回 None。
    """
    cls = _PREGATE_CLASSES.get(spec.pregate_class)
    if cls is None:
        return None
    return cls(client=deps.get("kktrade_client"))  # type: ignore[arg-type]
