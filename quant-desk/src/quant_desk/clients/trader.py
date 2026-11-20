"""guling-trader 执行客户端（Layer 3 执行层）。

封装内嵌 relay 的 RPC 调用，提供类型化方法，并在下单路径上强制风控闸门。

**最重要的一条语义**：``ok=False`` 不等于「未提交」。guling-trader 在超时/弹窗
场景下会返回 ``status=failed + code=submitted_unconfirmed``（真相不可知）。此时
唯一安全的重试方式是**用同一个 client_order_id 原样重发**（幂等，台账兜底），
绝不是换新 id 重下——否则会真的重复下单。
"""
from __future__ import annotations

import logging
import secrets
import time
from dataclasses import dataclass, field
from typing import Any

from ..relay.hub import TraderHub, TraderOffline, TraderTimeout
from ..risk.gate import RiskGate

logger = logging.getLogger(__name__)

__all__ = ["TraderClient", "TraderOffline", "TraderTimeout",
           "new_client_order_id", "RpcResult"]

# guling-trader dispatcher_constants.ORDER_TYPES
ORDER_TYPES = ("LIMIT", "FIVE_LEVEL_IOC")


def _uuid7() -> str:
    """生成 UUID v7（RFC 9562）。

    guling-trader 的 ``client_order_id`` 必须是 ``gl-<小写 UUID v7>``，正则严格：
    ``^gl-[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$``
    不满足会被 dispatcher **直接拒单**（invalid_params），所以这里自己实现，
    不依赖运行时是否提供 ``uuid.uuid7``。
    """
    ts_ms = int(time.time() * 1000) & 0xFFFFFFFFFFFF        # 48 bit 时间戳（bit 80..127）
    rand = int.from_bytes(secrets.token_bytes(10), "big")    # 80 bit 随机（bit 0..79）
    value = (ts_ms << 80) | rand
    # version 占据 time_hi_and_version 的高 4 位 = bit 76..79
    value = (value & ~(0xF << 76)) | (0x7 << 76)
    # variant 占据 clock_seq_hi_and_reserved 的高 2 位 = bit 62..63（**不是** 64..65：
    # bit 64..79 属于 time_hi_and_version，写错会让第 4 段首字母变成 0-7 而被拒单）
    value = (value & ~(0x3 << 62)) | (0x2 << 62)
    h = f"{value:032x}"
    return f"{h[0:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:32]}"


def new_client_order_id() -> str:
    """新的幂等委托 id：``gl-<uuid7>``。"""
    return f"gl-{_uuid7()}"


@dataclass
class RpcResult:
    """一次 RPC 的归一化结果。``envelope`` 是 contract v2 信封。"""

    ok: bool
    envelope: dict[str, Any]
    error: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def status(self) -> str:
        return str(self.envelope.get("status", "failed"))

    @property
    def code(self) -> str:
        return str(self.envelope.get("code", ""))

    @property
    def data(self) -> Any:
        return self.envelope.get("data")

    @property
    def error_class(self) -> str | None:
        err = self.envelope.get("error")
        return err.get("class") if isinstance(err, dict) else None

    @property
    def message(self) -> str:
        err = self.envelope.get("error")
        if isinstance(err, dict):
            return str(err.get("message") or self.error or "")
        return self.error or ""

    @property
    def unconfirmed(self) -> bool:
        """真相不可知：可能已提交。调用方不得换新 id 重发。"""
        return self.code == "submitted_unconfirmed" or self.error_class == "unknown_outcome"

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "status": self.status, "code": self.code,
                "data": self.data, "error_class": self.error_class,
                "message": self.message, "unconfirmed": self.unconfirmed}


class TraderClient:
    """类型化的受控端调用门面。"""

    def __init__(self, hub: TraderHub, risk: RiskGate | None = None) -> None:
        self.hub = hub
        self.risk = risk

    # --- 底层 ---------------------------------------------------------------

    async def call(self, method: str, params: dict[str, Any] | None = None,
                   device_id: str | None = None,
                   timeout: float | None = None) -> RpcResult:
        reply = await self.hub.call(method, params, device_id=device_id, timeout=timeout)
        ok = bool(reply.get("ok"))
        envelope = reply.get("result") if isinstance(reply.get("result"), dict) else {}
        return RpcResult(ok=ok, envelope=envelope,
                         error=reply.get("error"), raw=reply)

    # --- 查询类（只读，不进幂等台账） ---------------------------------------

    async def balance(self, **kw: Any) -> RpcResult:
        return await self.call("balance", {}, **kw)

    async def position(self, **kw: Any) -> RpcResult:
        return await self.call("position", {}, **kw)

    async def orders_active(self, **kw: Any) -> RpcResult:
        return await self.call("orders_active", {}, **kw)

    async def orders_filled(self, **kw: Any) -> RpcResult:
        return await self.call("orders_filled", {}, **kw)

    async def settlement(self, date_range: str = "", **kw: Any) -> RpcResult:
        return await self.call("settlement", {"date_range": date_range}, **kw)

    async def watchlist(self, **kw: Any) -> RpcResult:
        return await self.call("watchlist", {}, **kw)

    async def list_accounts(self, **kw: Any) -> RpcResult:
        return await self.call("list_accounts", {}, **kw)

    async def query_order(self, client_order_id: str | None = None,
                          entrust_no: str | None = None, **kw: Any) -> RpcResult:
        params = {k: v for k, v in (("client_order_id", client_order_id),
                                    ("entrust_no", entrust_no)) if v}
        return await self.call("query_order", params, **kw)

    async def tools(self, **kw: Any) -> RpcResult:
        return await self.call("tools/list", {}, **kw)

    # --- 交易类（进幂等台账，强制风控闸门） ---------------------------------

    async def _order(self, side: str, stock_no: str, amount: int,
                     price: float | None, order_type: str,
                     client_order_id: str | None,
                     device_id: str | None) -> RpcResult:
        coid = client_order_id or new_client_order_id()
        symbol = (stock_no or "").strip()

        if self.risk is not None:
            verdict = self.risk.check(side=side, symbol=symbol,
                                      amount=amount, price=price)
            if not verdict.allowed:
                logger.warning("[RISK] 拦截 %s %s×%s @%s：%s",
                               side, symbol, amount, price, verdict.reason)
                return RpcResult(
                    ok=False,
                    envelope={"status": "failed", "code": f"risk_{verdict.code}",
                              "data": {"submitted": False, "client_order_id": coid,
                                       "risk": verdict.as_dict()},
                              "error": {"class": "risk_blocked",
                                        "broker_msg": None,
                                        "message": verdict.reason},
                              "contract_version": "2"},
                    error=verdict.reason)

        if order_type not in ORDER_TYPES:
            raise ValueError(f"order_type 必须是 {ORDER_TYPES} 之一")

        params: dict[str, Any] = {
            "stock_no": symbol,
            "amount": int(amount),
            "price": price,
            "client_order_id": coid,
            "order_type": order_type,
        }
        result = await self.call(side, params, device_id=device_id)
        if result.ok and price is not None and self.risk is not None:
            self.risk.record(symbol=symbol, amount=int(amount), price=price)
        return result

    async def buy(self, stock_no: str, amount: int, price: float | None = None,
                  order_type: str = "LIMIT", client_order_id: str | None = None,
                  device_id: str | None = None) -> RpcResult:
        return await self._order("buy", stock_no, amount, price, order_type,
                                 client_order_id, device_id)

    async def sell(self, stock_no: str, amount: int, price: float | None = None,
                   order_type: str = "LIMIT", client_order_id: str | None = None,
                   device_id: str | None = None) -> RpcResult:
        return await self._order("sell", stock_no, amount, price, order_type,
                                 client_order_id, device_id)

    async def cancel(self, entrust_no: str, client_order_id: str | None = None,
                     device_id: str | None = None) -> RpcResult:
        """撤单。``client_order_id`` 留空时会自动生成——**重撤必须复用原 id**。"""
        coid = client_order_id or new_client_order_id()
        return await self.call("cancel",
                               {"entrust_no": str(entrust_no).strip(),
                                "client_order_id": coid},
                               device_id=device_id)

    async def confirm_external_cancel(self, confirmation_token: str,
                                      entrust_no: str | None = None,
                                      client_order_id: str | None = None,
                                      device_id: str | None = None) -> RpcResult:
        """两步确认撤单（本地 GUI 券商撤未登记单时必须）。"""
        coid = client_order_id or new_client_order_id()
        params: dict[str, Any] = {"confirmation_token": confirmation_token,
                                  "client_order_id": coid}
        if entrust_no:
            params["entrust_no"] = str(entrust_no).strip()
        return await self.call("confirm_external_cancel", params, device_id=device_id)

    async def switch_account(self, slot: int, device_id: str | None = None) -> RpcResult:
        return await self.call("switch_account", {"slot": int(slot)}, device_id=device_id)

    # --- 受控端代理的行情（FQGate 直连失败时的兜底） -------------------------

    async def market_quote(self, securities: list[str],
                           market_group: str = "cn",
                           device_id: str | None = None) -> RpcResult:
        return await self.call("market.quote",
                               {"securities": securities, "market_group": market_group},
                               device_id=device_id)

    async def market_klines(self, market: str, code: str, **kw: Any) -> RpcResult:
        params: dict[str, Any] = {"market": market, "code": code}
        params.update(kw)
        return await self.call("market.klines", params)
