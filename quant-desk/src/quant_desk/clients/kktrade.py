"""kktrade 本机交易网关客户端（2.0.1 起客户端唯一实盘通道）。

kktrade 负责通道编排与真实下单；本模块只做协议适配，把它的 REST 返回归一成
quant-desk 既有的 ``RpcResult`` contract v2 信封，从而复用现有 RiskGate、
advice_id 闸门、幂等语义和 Runner。

**不伪装**：kktrade 自己没开「允许写单」时返回的是 ``status=REJECTED`` 的
dry-run 视图（HTTP 202、``gateway_order_id=None``、``reject_reason=DRY_RUN...``），
这里必须映射成失败，绝不能当成功回执。
"""
from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx

from ..config import KKTradeConfig
from .trader import RpcResult, new_client_order_id

if TYPE_CHECKING:  # pragma: no cover
    from .risk_gate import RiskGate

logger = logging.getLogger(__name__)

__all__ = ["KKTradeClient", "KKTradeConfig", "KKTradeError", "KKTradeTimeout",
           "infer_market", "security_from_order_row"]

# 交易侧市场码与 6 位 A 股代码（与 kktrade 契约一致）
_MARKETS = ("XSHG", "XSHE", "XBSE")
_CODE_RE = re.compile(r"^[0-9]{6}$")


def infer_market(code: str, fallback: str = "") -> str:
    """由 6 位 A 股代码推断交易侧市场码。

    6xx → XSHG（含 688 科创）；0xx/3xx → XSHE（含 300 创业）；4xx/8xx → XBSE。
    推断不出来时返回 ``fallback``（默认空串 -> 调用方拒绝下单）。
    """
    code = (code or "").strip()
    if not _CODE_RE.fullmatch(code):
        return fallback
    head = code[0]
    if head == "6":
        return "XSHG"
    if head in ("0", "3"):
        return "XSHE"
    if head in ("4", "8"):
        return "XBSE"
    return fallback


def _code_from_row(row: dict[str, Any]) -> tuple[str, str] | None:
    """从委托行里提取 (market, code)。"""
    sec = row.get("security")
    market = ""
    code = ""
    if isinstance(sec, dict):
        market = str(sec.get("market") or "")
        code = str(sec.get("code") or "")
    if not code:
        for key in ("code", "stock_no", "stockCode", "symbol", "securityCode"):
            raw = str(row.get(key) or "")
            if _CODE_RE.fullmatch(raw):
                code = raw
                break
    if not code:
        return None
    market = market.upper() if market.upper() in _MARKETS else infer_market(code)
    return (market, code) if market in _MARKETS else None


def security_from_order_row(row: dict[str, Any]) -> dict[str, str] | None:
    """从委托行取 ``security{market,code}``；取不到返回 ``None``。

    这是**唯一一份**委托行字段口径（``code/stock_no/stockCode/symbol/securityCode``
    以及嵌套 ``security``）。调用方（``/api/emergency/cancel`` 等）必须调这里，
    不要另写一套字段表——两套口径必然会漂移。
    """
    found = _code_from_row(row) if isinstance(row, dict) else None
    return {"market": found[0], "code": found[1]} if found else None


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default).strip() or default


def _env_bool(key: str, default: bool) -> bool:
    raw = os.environ.get(key)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _env_float(key: str, default: float) -> float:
    try:
        return float(_env(key, str(default)))
    except ValueError:
        return default


def _default_token_file() -> str:
    local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    windows = Path(local) / "KK" / "KKTrade" / "local_token"
    if windows.exists():
        return str(windows)
    posix = Path.home() / ".kktrade" / "local_token"
    return str(posix)


class KKTradeError(RuntimeError):
    """网关不可达或返回不可解析内容。"""


class KKTradeTimeout(KKTradeError):
    """请求超时。写操作超时属于「真相不可知」，禁止换 id 重发。"""


def _read_token(cfg: KKTradeConfig) -> str:
    if cfg.token:
        return cfg.token.strip()
    path = Path(cfg.token_file or _default_token_file()).expanduser()
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _money(value: Any) -> str | None:
    number = _float_or_none(value)
    return None if number is None else f"{number:.2f}"


class KKTradeClient:
    """与 ``TraderClient`` 同接口的 kktrade 适配器（下单统一通道）。"""

    def __init__(self, cfg: KKTradeConfig | None = None,
                 risk: RiskGate | None = None) -> None:
        self.cfg = cfg or KKTradeConfig()
        self.risk = risk
        self._client: httpx.AsyncClient | None = None
        self._account_cache: str = self.cfg.account_id

    # --- HTTP 层 -----------------------------------------------------------

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.cfg.base_url.rstrip("/"),
                timeout=httpx.Timeout(self.cfg.timeout_secs, connect=0.8),
                headers={"Accept": "application/json"},
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        token = _read_token(self.cfg)
        if token:
            headers["X-KK-Local-Token"] = token
            # 在线模式需要 Bearer；本地模式多带一个 Authorization 也不会被误判，
            # 但只有 token 形似会话令牌时才带，避免把本地 token 当 Bearer 发。
            if token.startswith("Bearer "):
                headers["Authorization"] = token
        return headers

    async def _request(self, method: str, path: str,
                       params: dict[str, Any] | None = None,
                       payload: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        client = await self._get_client()
        try:
            resp = await client.request(method, path, params=params,
                                        json=payload, headers=self._headers())
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # 端口没开时 httpx 抛 ConnectError/ConnectTimeout；别把它说成"请求超时
            # 15 秒"，用户会以为是网关卡住，实际是根本没启动。
            detail = "连接超时" if isinstance(exc, httpx.ConnectTimeout) else "连接被拒绝"
            raise KKTradeError(
                f"kktrade 不可达（{self.cfg.base_url}）：{detail}（服务可能没启动）") from exc
        except httpx.TimeoutException as exc:
            raise KKTradeTimeout(f"kktrade 请求超时（{self.cfg.timeout_secs}s）") from exc
        except httpx.HTTPError as exc:
            raise KKTradeError(
                f"kktrade 不可达（{self.cfg.base_url}）：{str(exc) or type(exc).__name__}") from exc
        try:
            body = resp.json() if resp.content else {}
        except ValueError:
            body = {"raw": resp.text[:500]}
        if not isinstance(body, dict):
            body = {"raw": body}
        return resp.status_code, body

    # --- 归一化 ------------------------------------------------------------

    @staticmethod
    def _ok(data: Any, raw: dict[str, Any] | None = None) -> RpcResult:
        return RpcResult(ok=True, envelope={
            "status": "success", "code": "ok", "data": data,
            "error": None, "contract_version": "2"}, raw=raw or {})

    @staticmethod
    def _failed(code: str, message: str, *, raw: dict[str, Any] | None = None,
                error_class: str = "kktrade_error", data: Any = None) -> RpcResult:
        return RpcResult(ok=False, envelope={
            "status": "failed", "code": code,
            "data": data if data is not None else {"submitted": False},
            "error": {"class": error_class, "broker_msg": None, "message": message},
            "contract_version": "2"}, error=message, raw=raw or {})

    @staticmethod
    def _unconfirmed(message: str, raw: dict[str, Any],
                     client_order_id: str = "") -> RpcResult:
        return RpcResult(ok=False, envelope={
            "status": "failed", "code": "submitted_unconfirmed",
            "data": {"submitted": None, "client_order_id": client_order_id,
                     "retryable": False, "next_action": "query_order_with_same_id"},
            "error": {"class": "unknown_outcome", "broker_msg": None,
                      "message": message},
            "contract_version": "2"}, error=message, raw=raw)

    def _failure(self, status: int, body: dict[str, Any], *,
                 write: bool = False, client_order_id: str = "") -> RpcResult:
        code = str(body.get("code") or f"http_{status}")
        message = str(body.get("message") or body.get("detail") or f"kktrade HTTP {status}")
        if write and status == 504:
            return self._unconfirmed(message, body, client_order_id)
        return self._failed(code, message, raw=body, data={
            "submitted": False, "upstream_status": status,
            "detail": body.get("detail"),
        })

    # --- 只读状态 ----------------------------------------------------------

    async def health(self) -> dict[str, Any]:
        status, body = await self._request("GET", "/v1/health")
        if status >= 400:
            raise KKTradeError(f"kktrade health HTTP {status}")
        return body

    async def raw_status(self, *, refresh: bool = False,
                         deep: bool = False) -> dict[str, Any]:
        status, body = await self._request("GET", "/v1/status",
                                           params={"refresh": str(bool(refresh)).lower(),
                                                   "deep": str(bool(deep)).lower()})
        if status >= 400:
            raise KKTradeError(str(body.get("message") or f"kktrade status HTTP {status}"))
        return body

    async def channels(self) -> dict[str, Any]:
        status, body = await self._request("GET", "/v1/channels")
        if status >= 400:
            raise KKTradeError(str(body.get("message") or f"kktrade channels HTTP {status}"))
        return body

    async def is_available(self) -> bool:
        try:
            await self.health()
            body = await self.raw_status()
        except (KKTradeError, KKTradeTimeout):
            return False
        channel = body.get("channel") or {}
        return bool(channel.get("healthy"))

    async def client_state(self) -> RpcResult:
        try:
            body = await self.raw_status()
        except KKTradeTimeout as exc:
            return self._failed("upstream_timeout", str(exc))
        except KKTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        channel = body.get("channel") or {}
        account = body.get("account") or {}
        data = {
            "running": bool(channel.get("healthy")),
            "loggedIn": bool(account.get("status") == "CONNECTED"),
            "selectedAccountName": account.get("name"),
            "selectedAccountId": account.get("account_id"),
            "tradingMode": channel.get("mode"),
            "allowLive": bool((body.get("security") or {}).get("allow_live")),
            "liveReady": bool(channel.get("live_ready")),
            "blockedReason": channel.get("blocked_reason"),
            "channel": channel,
            "account": account,
            "raw": body,
        }
        return self._ok(data, raw=body)

    async def summary(self) -> RpcResult:
        """资金/持仓快照，字段与 /api/channel/account 的 account 保持一致。"""
        try:
            body = await self.raw_status(refresh=True)
        except KKTradeTimeout as exc:
            return self._failed("upstream_timeout", str(exc))
        except KKTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        account = body.get("account") or {}
        balance = account.get("balance") or {}
        positions = [p for p in (account.get("positions") or []) if isinstance(p, dict)]
        total = _float_or_none(balance.get("total_asset"))
        available = _float_or_none(balance.get("available"))
        market_value = _float_or_none(balance.get("market_value"))
        partial = bool(account.get("portfolio_error")) or bool(account.get("positions_error"))
        warnings = [w for w in (account.get("portfolio_error"),
                                account.get("positions_error")) if w]
        data = {
            "accountId": account.get("account_id"),
            "accountName": account.get("name"),
            "tradingMode": (body.get("channel") or {}).get("mode"),
            "loggedIn": bool(account.get("status") == "CONNECTED"),
            "totalAsset": total,
            "availableAmount": available,
            "cash": available,
            "marketValue": market_value,
            "dayProfit": None,
            "totalProfit": None,
            "positionRowCount": len(positions),
            "positions": positions,
            "partial": partial,
            "missingFields": [k for k, v in (
                ("totalAsset", total), ("availableAmount", available),
                ("marketValue", market_value)) if v is None],
            "warnings": warnings,
            "observedAtUtc": account.get("portfolio_checked_at"),
            "channel": body.get("channel"),
            "allowLive": bool((body.get("security") or {}).get("allow_live")),
        }
        if not data["loggedIn"]:
            return self._failed(
                "channel_not_ready",
                (body.get("channel") or {}).get("blocked_reason") or "kktrade 通道未就绪",
                raw=body, data=data)
        return self._ok(data, raw=body)

    # --- TraderClient 兼容接口（只读） --------------------------------------

    async def balance(self, **_: Any) -> RpcResult:
        result = await self.summary()
        if not result.ok:
            return result
        data = dict(result.data)
        data.update({
            "available_cash": data.get("availableAmount"),
            "total_asset": data.get("totalAsset"),
            "market_value": data.get("marketValue"),
        })
        return self._ok(data, raw=result.raw)

    async def position(self, **_: Any) -> RpcResult:
        result = await self.summary()
        if not result.ok:
            return result
        rows = result.data.get("positions") if isinstance(result.data, dict) else []
        return self._ok({"positions": rows or [], "items": rows or []}, raw=result.raw)

    async def orders_active(self, **_: Any) -> RpcResult:
        try:
            status, body = await self._request("GET", "/v1/orders", params={"limit": 200})
        except KKTradeTimeout as exc:
            return self._failed("upstream_timeout", str(exc))
        except KKTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        if status >= 400:
            return self._failure(status, body)
        items = body.get("items") if isinstance(body.get("items"), list) else []
        active = [o for o in items if isinstance(o, dict)
                  and str(o.get("status") or "").upper()
                  in ("ACCEPTED", "SENT", "PARTIAL", "UNKNOWN")]
        return self._ok({"items": active, "records": active}, raw=body)

    async def orders_filled(self, **_: Any) -> RpcResult:
        try:
            status, body = await self._request("GET", "/v1/orders", params={"limit": 200})
        except KKTradeTimeout as exc:
            return self._failed("upstream_timeout", str(exc))
        except KKTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        if status >= 400:
            return self._failure(status, body)
        items = body.get("items") if isinstance(body.get("items"), list) else []
        filled = [o for o in items if isinstance(o, dict)
                  and str(o.get("status") or "").upper() == "FILLED"]
        return self._ok({"items": filled, "records": filled}, raw=body)

    async def accounts_list(self) -> RpcResult:
        try:
            status, body = await self._request("GET", "/v1/accounts")
        except KKTradeTimeout as exc:
            return self._failed("upstream_timeout", str(exc))
        except KKTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        if status >= 400:
            return self._failure(status, body)
        return self._ok(body, raw=body)

    async def list_accounts(self) -> RpcResult:
        return await self.accounts_list()

    async def settlement(self, date_range: str = "", **_: Any) -> RpcResult:
        return self._failed("unsupported", "kktrade 暂不提供 settlement 查询")

    async def watchlist(self, **_: Any) -> RpcResult:
        return self._failed("unsupported", "自选股属于行情层，请用 kkdate")

    async def tools(self, **_: Any) -> RpcResult:
        return self._ok({"backend": "kktrade", "write": ["buy", "sell", "cancel"]})

    async def query_order(self, client_order_id: str | None = None,
                          entrust_no: str | None = None, **_: Any) -> RpcResult:
        """幂等核验：优先按 client_order_id 查；没有就按委托号在活动委托里找。"""
        needle = str(client_order_id or "").strip()
        if needle:
            try:
                status, body = await self._request(
                    "GET", "/v1/orders/lookup", params={"client_order_id": needle})
            except KKTradeTimeout as exc:
                return self._failed("upstream_timeout", str(exc))
            except KKTradeError as exc:
                return self._failed("upstream_unavailable", str(exc))
            if status == 404:
                return self._ok({"matched": [], "needle": needle,
                                 "coverage": "kktrade", "note": "该 client_order_id 不存在"})
            if status >= 400:
                return self._failure(status, body)
            return self._ok({"matched": [body], "needle": needle,
                             "coverage": "kktrade", "order": body}, raw=body)
        target = str(entrust_no or "").strip()
        if not target:
            return self._failed("invalid_params", "client_order_id 与 entrust_no 至少给一个")
        result = await self.orders_active()
        if not result.ok:
            return result
        rows = [o for o in (result.data or {}).get("items", [])
                if isinstance(o, dict)
                and target in (str(o.get("gateway_order_id") or ""),
                               str(o.get("contract_number") or ""))]
        return self._ok({"matched": rows, "needle": target, "coverage": "active_orders"},
                        raw=result.raw)

    async def call(self, method: str, params: dict[str, Any] | None = None,
                   device_id: str | None = None,
                   timeout: float | None = None) -> RpcResult:
        mapping = {
            "balance": self.balance, "position": self.position,
            "orders_active": self.orders_active, "orders_filled": self.orders_filled,
            "list_accounts": self.list_accounts, "settlement": self.settlement,
            "watchlist": self.watchlist, "tools/list": self.tools,
            "query_order": self.query_order,
        }
        fn = mapping.get(method)
        if fn is None:
            return self._failed("unsupported", f"kktrade 不支持只读方法 {method}")
        return await fn(**(params or {}))

    # --- 写 ----------------------------------------------------------------

    async def _account_id(self) -> str:
        if self._account_cache:
            return self._account_cache
        body = await self.raw_status()
        account = body.get("account") or {}
        account_id = str(account.get("account_id") or "").strip()
        if not account_id:
            raise KKTradeError("kktrade 未返回已选账户")
        self._account_cache = account_id
        return account_id

    def _dry_run(self, payload: dict[str, Any], note: str) -> RpcResult:
        logger.warning("[KKTrade] dry-run 拦截写请求：%s", note)
        return self._failed(
            "risk_dry_run", "QD_KKTRADE_ALLOW_LIVE 未开启：只审计不提交。",
            error_class="risk_blocked",
            data={"submitted": False, "would_send": payload})

    async def _order(self, side: str, stock_no: str, amount: int | str,
                     price: float | str | None, order_type: str,
                     client_order_id: str | None,
                     device_id: str | None) -> RpcResult:
        coid = client_order_id or new_client_order_id()
        symbol = "".join(ch for ch in str(stock_no or "") if ch.isdigit())[-6:]
        if len(symbol) != 6:
            return self._failed("invalid_params", f"无法解析 6 位证券代码：{stock_no!r}",
                                data={"submitted": False, "client_order_id": coid})
        try:
            qty = int(amount)
        except (TypeError, ValueError):
            return self._failed("invalid_params", f"amount 必须是整数股数：{amount!r}")
        if qty <= 0:
            return self._failed("invalid_params", "amount 必须大于 0")
        if price is None:
            return self._failed("unsupported_order_type", "kktrade 当前只支持下限价单")
        price_text = _money(price)
        if price_text is None or float(price_text) <= 0:
            return self._failed("invalid_params", f"price 必须为正数：{price!r}")
        action = "BUY" if side == "buy" else "SELL"
        payload: dict[str, Any] = {
            "client_order_id": coid,
            "symbol": symbol,
            "side": action,
            "position_effect": "OPEN" if side == "buy" else "CLOSE",
            "qty": qty,
            "price": price_text,
            "order_type": "LIMIT" if order_type in ("LIMIT", "") else order_type,
            "time_in_force": "DAY",
        }
        try:
            payload["account_id"] = await self._account_id()
        except (KKTradeError, KKTradeTimeout) as exc:
            return self._failed("channel_not_ready", str(exc))
        if self.risk is not None:
            verdict = self.risk.check(side=side, symbol=symbol, amount=qty,
                                      price=float(price_text))
            if not verdict.allowed:
                return self._failed(f"risk_{verdict.code}", verdict.reason,
                                    error_class="risk_blocked",
                                    data={"submitted": False, "client_order_id": coid,
                                          "risk": verdict.as_dict()})
        if not self.cfg.allow_live:
            return self._dry_run(payload, f"{side} {symbol}")

        try:
            status, body = await self._request("POST", "/v1/orders", payload=payload)
        except KKTradeTimeout as exc:
            return self._unconfirmed(str(exc), {}, coid)
        except KKTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        if status >= 400:
            return self._failure(status, body, write=True, client_order_id=coid)
        if not body.get("gateway_order_id"):
            reason = str(body.get("reject_reason") or "kktrade 未返回委托号")
            return self._failed("kktrade_dry_run" if "DRY_RUN" in reason else "rejected",
                                reason, raw=body,
                                data={"submitted": False, "client_order_id": coid,
                                      "order": body})
        if self.risk is not None:
            self.risk.record(symbol=symbol, amount=qty, price=float(price_text))
        return self._ok({
            "submitted": True,
            "client_order_id": body.get("client_order_id") or coid,
            "entrust_no": body.get("gateway_order_id"),
            "contract_number": body.get("contract_number"),
            "order": body,
        }, raw=body)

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
                     device_id: str | None = None,
                     security: dict[str, str] | None = None) -> RpcResult:
        target = str(entrust_no or "").strip()
        if not target:
            return self._failed("invalid_params", "撤单必须提供委托号")
        gateway_id = target if target.startswith("gw-") else ""
        if not gateway_id and client_order_id:
            found = await self.query_order(client_order_id=client_order_id)
            if found.ok:
                order = (found.data or {}).get("order") if isinstance(found.data, dict) else None
                if isinstance(order, dict):
                    gateway_id = str(order.get("gateway_order_id") or "")
        if not gateway_id:
            listed = await self.orders_active()
            if listed.ok:
                for row in (listed.data or {}).get("items", []):
                    if isinstance(row, dict) and target in (
                            str(row.get("gateway_order_id") or ""),
                            str(row.get("contract_number") or "")):
                        gateway_id = str(row.get("gateway_order_id") or "")
                        break
        if not gateway_id:
            return self._failed("order_not_found",
                                f"kktrade 找不到委托 {target} 对应的 gateway_order_id",
                                error_class="invalid_params")
        cancel_id = client_order_id or new_client_order_id()
        if not self.cfg.allow_live:
            return self._dry_run({"gateway_order_id": gateway_id}, f"cancel {gateway_id}")
        try:
            status, body = await self._request(
                "POST", f"/v1/orders/{gateway_id}/cancel",
                payload={"cancel_request_id": cancel_id, "reason": "USER_CANCEL"})
        except KKTradeTimeout as exc:
            return self._unconfirmed(str(exc), {}, cancel_id)
        except KKTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        if status >= 400:
            return self._failure(status, body, write=True, client_order_id=cancel_id)
        return self._ok(body, raw=body)

    async def modify(self, *args: Any, **kwargs: Any) -> RpcResult:
        return self._failed("unsupported", "kktrade 当前通道不支持改单")

    async def select_account(self, account_id: str) -> RpcResult:
        if not self.cfg.allow_live:
            return self._dry_run({"account_id": account_id}, f"select_account {account_id}")
        status, body = await self._request("POST", "/v1/accounts/select",
                                          payload={"account_id": account_id})
        if status >= 400:
            return self._failure(status, body, write=True)
        self._account_cache = account_id
        return self._ok(body, raw=body)

    async def switch_account(self, slot: int, device_id: str | None = None) -> RpcResult:
        return self._failed("unsupported", "kktrade 按 account_id 选择账户，请用 select_account()")

    async def confirm_external_cancel(self, confirmation_token: str,
                                      entrust_no: str | None = None,
                                      client_order_id: str | None = None,
                                      device_id: str | None = None) -> RpcResult:
        return self._failed("unsupported", "kktrade 没有两步确认撤单机制")

    # --- 行情不归交易网关 --------------------------------------------------

    async def market_quote(self, securities: list[str], market_group: str = "cn",
                           device_id: str | None = None) -> RpcResult:
        return self._failed("unsupported", "行情请用 kkdate")

    async def market_klines(self, market: str, code: str, **kw: Any) -> RpcResult:
        return self._failed("unsupported", "行情请用 kkdate")
