"""FQGate 插件交易客户端（Layer 3 执行层 · 可选后端）。

FQGate 2.0.7 打开「同花顺插件交易」开关后提供 ``/v2/trade/*``。本模块把它封装成与
:class:`~quant_desk.clients.trader.TraderClient` **完全相同的接口**，返回同一个
``RpcResult``，因此 ``/api/order``、``/api/order/cancel``、``/api/advice/{id}/receipt``
的 advice_id 闸门、RiskGate 与幂等语义都能原样复用，不需要新开下单入口。

与 guling-trader / relay 后端的差异（接入时必须逐条对齐）：
    =====================  ======================================================
    现有 relay              FQGate 插件交易 2.0
    =====================  ======================================================
    client_order_id        clientRequestId（8-128 字符，``gl-<uuid7>`` 合规）
    stock_no               security: {market, code}，market ∈ XSHG/XSHE/XBSE
    price: float / int     price / amount 都是 **ASCII 十进制字符串**
    buy / sell             cash_buy / cash_sell（市价未实现）
    entrust_no             contractNumber（撤单必填，orderId 不能替代）
    submitted_unconfirmed  HTTP 504 / result_state=unknown / 请求超时
    =====================  ======================================================

注意：行情侧北交所是 ``XBEI``，交易侧是 ``XBSE``，两套市场码不可混用。

**安全默认值**：``allow_live=False``。任何写请求只本地预演、不发包；接真实柜台前必须
显式设置 ``QD_FQGATE_TRADE_ALLOW_LIVE=1`` 且关闭 ``QD_RISK_DRY_RUN``。即便如此，
``RiskGate`` 仍是第二道闸门，两者都通过才会发出委托。
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, Any

import httpx

from .trader import RpcResult, new_client_order_id

if TYPE_CHECKING:  # pragma: no cover - 仅用于类型标注
    from ..risk.gate import RiskGate

logger = logging.getLogger(__name__)

__all__ = ["FQGateTradeClient", "FQGateTradeConfig", "FQGateTradeError",
           "FQGateTradeTimeout", "infer_market"]

# /v2/trade/xiadan/query 的只读命令（与 MCP fqgate_plugin_trade_query 的枚举一致）
QUERY_COMMANDS = {
    "balance": "cmd_qu_zijin",
    "position": "cmd_qu_gupiao",
    "orders": "cmd_qu_weituo",
    "filled": "cmd_qu_chengjiao",
    "cancelable": "cmd_qu_chedan",
    "account_info": "cmd_qu_khxx",
    "fund_info": "cmd_qu_jjinfo",
    "fund_position": "cmd_qu_jjcc",
}

_ACTIONS = {"buy": "cash_buy", "sell": "cash_sell"}
_MARKETS = ("XSHG", "XSHE", "XBSE")
_CODE_RE = re.compile(r"^[0-9]{6}$")
_DECIMAL_RE = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")


class FQGateTradeError(RuntimeError):
    """网关不可达或返回了无法解析的内容。"""


class FQGateTradeTimeout(FQGateTradeError):
    """请求超时。写操作超时时结果属于「真相不可知」，绝不能换新 id 重发。"""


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


def _env_int(key: str, default: int) -> int:
    try:
        return int(_env(key, str(default)))
    except ValueError:
        return default


@dataclass
class FQGateTradeConfig:
    """插件交易连接配置，全部可用环境变量覆盖。"""

    # 与行情共用一个宿主；容器部署需换成 host.docker.internal + 回环放行
    base_url: str = field(default_factory=lambda: _env(
        "QD_FQGATE_TRADE_URL", "http://127.0.0.1:17281"))
    # 省略时网关自动选插件实例；**不能指向原生 SDK 实例**
    instance_id: str = field(default_factory=lambda: _env("QD_FQGATE_TRADE_INSTANCE_ID", ""))
    # 省略时使用宿主当前已选中的交易账户
    account_id: str = field(default_factory=lambda: _env("QD_FQGATE_TRADE_ACCOUNT_ID", ""))
    timeout_secs: float = field(default_factory=lambda: _env_float("QD_FQGATE_TRADE_TIMEOUT", 15.0))
    request_timeout_ms: int = field(default_factory=lambda: _env_int("QD_FQGATE_TRADE_HOST_TIMEOUT_MS", 0))
    transport: str = field(default_factory=lambda: _env("QD_FQGATE_TRADE_TRANSPORT", "auto"))
    # 双保险：即使调用方忘了传 RiskGate，也不会误发真实委托
    allow_live: bool = field(default_factory=lambda: _env_bool("QD_FQGATE_TRADE_ALLOW_LIVE", False))
    # 6 位代码无法推断市场时的兜底；留空表示严格拒绝，不猜
    default_market: str = field(default_factory=lambda: _env("QD_FQGATE_TRADE_DEFAULT_MARKET", ""))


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


def _decimal_str(value: Any, *, name: str) -> str:
    """把 price/amount 转成网关要求的 ASCII 正十进制字符串，禁止浮点科学计数法。"""
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{name} 必须是正数，收到 {value!r}")
    # 字符串输入严格校验并原样保留：网关允许无损前导零与小数尾零，但拒绝
    # 科学计数法/别名/带空格等「需要隐式转换」的写法，避免精度语义漂移。
    if isinstance(value, str):
        text = value.strip()
        if not _DECIMAL_RE.fullmatch(text):
            raise ValueError(f"{name} 不是 ASCII 十进制字符串：{value!r}")
        if Decimal(text) <= 0:
            raise ValueError(f"{name} 必须是正数：{value!r}")
        return text
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{name} 不是合法的十进制数：{value!r}") from exc
    if not dec.is_finite() or dec <= 0:
        raise ValueError(f"{name} 必须是有限正数：{value!r}")
    text = format(dec, "f")
    if not _DECIMAL_RE.fullmatch(text):
        raise ValueError(f"{name} 含非 ASCII 十进制字符：{text!r}")
    return text


def _check_request_id(value: str) -> str:
    """clientRequestId：8-128 字符、非全空白、不含 CR/LF/NUL。"""
    text = (value or "").strip()
    if not (8 <= len(text) <= 128):
        raise ValueError("client_order_id / clientRequestId 长度必须为 8-128")
    if not text.strip() or any(ch in text for ch in ("\r", "\n", "\x00")):
        raise ValueError("client_order_id 含非法字符或全为空白")
    return text


def _find_rows(node: Any, needle: str) -> list[dict[str, Any]]:
    """在 xiadan 返回的自由结构里，宽松地找出包含指定编号的行。

    官方未公布 ``/v2/trade/xiadan/query`` 的正文 schema（OpenAPI 里 data 是
    ``additionalProperties: true``），所以只做保守的启发式匹配，匹配不到就如实返回空。
    """
    hits: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if any(needle in str(v) for v in node.values()):
            hits.append(node)
        for v in node.values():
            hits.extend(_find_rows(v, needle))
    elif isinstance(node, list):
        for v in node:
            hits.extend(_find_rows(v, needle))
    return hits


def security_from_order_row(row: dict[str, Any]) -> dict[str, str] | None:
    """从插件委托行取 ``security{market,code}``；取不到返回 ``None``。

    这是**唯一一份**插件行字段口径（``code/stock_no/stockCode/symbol/securityCode``
    以及嵌套 ``security``）。调用方（``/api/emergency/cancel`` 等）必须调这里，
    不要另写一套字段表——两套口径必然会漂移。
    """
    found = _code_from_row(row) if isinstance(row, dict) else None
    return {"market": found[0], "code": found[1]} if found else None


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


class FQGateTradeClient:
    """与 ``TraderClient`` 同接口的插件交易后端。

    ``risk`` 传入现有的 :class:`RiskGate` 即可复用四道风控闸门；``allow_live`` 为假时
    所有写请求只返回 ``dry_run`` 预演结果，不发任何 HTTP 写包。
    """

    def __init__(self, cfg: FQGateTradeConfig | None = None,
                 risk: "RiskGate | None" = None) -> None:
        self.cfg = cfg or FQGateTradeConfig()
        self.risk = risk
        self._client: httpx.AsyncClient | None = None

    # --- HTTP 层 -----------------------------------------------------------

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.cfg.base_url.rstrip("/"),
                timeout=self.cfg.timeout_secs,
                headers={"Accept": "application/json"},
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def _request(self, method: str, path: str,
                       payload: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        client = await self._get_client()
        headers: dict[str, str] = {}
        if self.cfg.instance_id:
            headers["X-FQGate-Instance-Id"] = self.cfg.instance_id
        if self.cfg.request_timeout_ms > 0:
            headers["X-Request-Timeout-Ms"] = str(self.cfg.request_timeout_ms)
        try:
            if payload is None:
                resp = await client.request(method, path, headers=headers)
            else:
                resp = await client.request(method, path, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise FQGateTradeTimeout(f"FQGate 交易请求超时（{self.cfg.timeout_secs}s）") from exc
        except httpx.HTTPError as exc:
            raise FQGateTradeError(f"FQGate 交易请求失败：{exc}") from exc
        try:
            body = resp.json() if resp.content else {}
        except ValueError:
            body = {"raw": resp.text[:500]}
        if not isinstance(body, dict):
            body = {"raw": body}
        return resp.status_code, body

    # --- 归一化 ------------------------------------------------------------

    @staticmethod
    def _unconfirmed(message: str, raw: dict[str, Any],
                     client_order_id: str = "") -> RpcResult:
        """504 / 超时 / result_state=unknown：可能已提交，只允许原 id 重查或原样重发。"""
        return RpcResult(
            ok=False,
            envelope={
                "status": "failed",
                "code": "submitted_unconfirmed",
                "data": {"submitted": None, "client_order_id": client_order_id,
                         "retryable": False, "next_action": "query_order_with_same_id"},
                "error": {"class": "unknown_outcome", "broker_msg": None,
                          "message": message},
                "contract_version": "2",
            },
            error=message, raw=raw)

    @staticmethod
    def _failed(code: str, message: str, *, raw: dict[str, Any] | None = None,
                error_class: str = "broker_rejected", data: Any = None) -> RpcResult:
        return RpcResult(
            ok=False,
            envelope={"status": "failed", "code": code,
                      "data": data if data is not None else {"submitted": False},
                      "error": {"class": error_class, "broker_msg": None,
                                "message": message},
                      "contract_version": "2"},
            error=message, raw=raw or {})

    def _result(self, status: int, body: dict[str, Any], *, write: bool = False,
                client_order_id: str = "") -> RpcResult:
        """把 FQGate 响应统一成 contract v2 信封。"""
        payload_data = body.get("data")
        inner_state = (payload_data.get("resultState") or payload_data.get("result_state")
                       if isinstance(payload_data, dict) else None)
        if write and (status == 504 or body.get("result_state") == "unknown"
                      or inner_state == "unknown"):
            return self._unconfirmed("网关回执状态未知，禁止换 id 重发", body, client_order_id)
        code = body.get("code", 0)
        ok = status < 400 and (code == 0 or code == "0")
        data = body.get("data")
        if not isinstance(data, (dict, list)):
            data = {}
        if ok:
            return RpcResult(
                ok=True,
                envelope={"status": "success", "code": "ok", "data": data,
                          "error": None, "contract_version": "2"},
                raw=body)
        upstream = body.get("upstream_error") or {}
        upstream_code = str(upstream.get("code") or "") if isinstance(upstream, dict) else ""
        message = str(body.get("message") or "插件交易请求失败")
        if upstream_code:
            message = f"{message} [{upstream_code}] {upstream.get('message', '')}"
        return self._failed(
            str(code) if code not in (0, "0", None) else f"http_{status}",
            message, raw=body,
            error_class=upstream_code or "plugin_trade_error",
            data={"submitted": False, "upstream_status": status,
                  "retryable": bool(body.get("retryable", False))})

    async def _safe(self, method: str, path: str,
                    payload: dict[str, Any] | None = None, *,
                    write: bool = False, client_order_id: str = "") -> RpcResult:
        try:
            status, body = await self._request(method, path, payload)
        except FQGateTradeTimeout as exc:
            if write:
                return self._unconfirmed(str(exc), {}, client_order_id)
            return self._failed("upstream_timeout", str(exc))
        except FQGateTradeError as exc:
            return self._failed("upstream_unavailable", str(exc))
        return self._result(status, body, write=write,
                            client_order_id=client_order_id)

    def _dry_run(self, payload: dict[str, Any], note: str) -> RpcResult:
        logger.warning("[FQGateTrade] dry-run 拦截写请求：%s", note)
        return self._failed("risk_dry_run",
                            "QD_FQGATE_TRADE_ALLOW_LIVE 未开启：只审计不提交。",
                            error_class="risk_blocked",
                            data={"submitted": False, "would_send": payload})

    # --- 只读状态 ----------------------------------------------------------

    async def client_state(self) -> RpcResult:
        return await self._safe("GET", "/v2/trade/client/state")

    async def accounts_list(self) -> RpcResult:
        return await self._safe("POST", "/v2/trade/accounts/list", {})

    async def summary(self) -> RpcResult:
        return await self._safe("GET", "/v2/trade/summary")

    async def xiadan_query(self, command: str) -> RpcResult:
        if command not in QUERY_COMMANDS.values():
            raise ValueError(f"未知 xiadan 命令：{command}")
        payload: dict[str, Any] = {"command": command}
        if self.cfg.transport:
            payload["transport"] = self.cfg.transport
        if self.cfg.request_timeout_ms > 0:
            payload["timeoutMs"] = self.cfg.request_timeout_ms
        return await self._safe("POST", "/v2/trade/xiadan/query", payload)

    async def is_available(self) -> bool:
        state = await self.client_state()
        data = state.data if isinstance(state.data, dict) else {}
        return bool(data.get("running")) and bool(data.get("loggedIn"))

    # --- TraderClient 兼容接口（只读） --------------------------------------

    async def balance(self, **kw: Any) -> RpcResult:
        return await self.xiadan_query(QUERY_COMMANDS["balance"])

    async def position(self, **kw: Any) -> RpcResult:
        return await self.xiadan_query(QUERY_COMMANDS["position"])

    async def orders_active(self, **kw: Any) -> RpcResult:
        return await self.xiadan_query(QUERY_COMMANDS["orders"])

    async def orders_filled(self, **kw: Any) -> RpcResult:
        return await self.xiadan_query(QUERY_COMMANDS["filled"])

    async def list_accounts(self, **kw: Any) -> RpcResult:
        return await self.accounts_list()

    async def settlement(self, date_range: str = "", **kw: Any) -> RpcResult:
        return self._failed("unsupported", "插件交易不提供 settlement 查询")

    async def watchlist(self, **kw: Any) -> RpcResult:
        return self._failed("unsupported", "自选股属于行情账号，请用 FQGateClient")

    async def tools(self, **kw: Any) -> RpcResult:
        return RpcResult(ok=True, envelope={
            "status": "success", "code": "ok",
            "data": {"backend": "fqgate-plugin-trade",
                     "read_only": sorted(QUERY_COMMANDS),
                     "write": ["cash_buy", "cash_sell", "cancel", "modify"]},
            "error": None, "contract_version": "2"})

    async def query_order(self, client_order_id: str | None = None,
                          entrust_no: str | None = None, **kw: Any) -> RpcResult:
        """幂等核验：网关没有按 clientRequestId 直查的接口，只能拉委托列表本地匹配。

        查询通道本身失败时（例如当前 ``xiadan_native_profile_mismatch``）如实透传，
        调用方必须把结果视为「真相不可知」，禁止换 id 重发。
        """
        result = await self.orders_active()
        if not result.ok:
            return result
        needle = str(client_order_id or entrust_no or "").strip()
        rows = _find_rows(result.data, needle) if needle else []
        return RpcResult(ok=True, envelope={
            "status": "success", "code": "ok",
            "data": {"matched": rows, "needle": needle,
                     "coverage": "unknown",
                     "note": "来自客户端缓存；未确认柜台刷新完成"},
            "error": None, "contract_version": "2"}, raw=result.raw)

    async def call(self, method: str, params: dict[str, Any] | None = None,
                   device_id: str | None = None,
                   timeout: float | None = None) -> RpcResult:
        """兼容 ``/api/rpc`` 的只读白名单转发。"""
        mapping = {
            "balance": self.balance, "position": self.position,
            "orders_active": self.orders_active, "orders_filled": self.orders_filled,
            "list_accounts": self.list_accounts, "settlement": self.settlement,
            "watchlist": self.watchlist, "tools/list": self.tools,
            "query_order": self.query_order,
        }
        fn = mapping.get(method)
        if fn is None:
            return self._failed("unsupported", f"插件交易后端不支持只读方法 {method}")
        return await fn(**(params or {}))

    # --- TraderClient 兼容接口（写） ----------------------------------------

    def _order_payload(self, side: str, stock_no: str, amount: Any, price: Any,
                       client_order_id: str | None) -> dict[str, Any]:
        code = (stock_no or "").strip()
        market = infer_market(code, self.cfg.default_market)
        if not _CODE_RE.fullmatch(code) or market not in _MARKETS:
            raise ValueError(f"无法推断 {code!r} 的交易市场码（XSHG/XSHE/XBSE）")
        amount_s = _decimal_str(amount, name="amount")
        if Decimal(amount_s) != Decimal(amount_s).to_integral_value():
            raise ValueError("amount 必须是整数股数")
        if int(amount_s) > 2147483647:
            raise ValueError("amount 超过 2147483647")
        if price is None:
            raise ValueError("插件交易当前只支持限价单，price 不能为空")
        coid = _check_request_id(client_order_id or new_client_order_id())
        payload: dict[str, Any] = {
            "action": _ACTIONS[side],
            "security": {"market": market, "code": code},
            "price": _decimal_str(price, name="price"),
            "amount": amount_s,
            "clientRequestId": coid,
            "transport": self.cfg.transport,
        }
        if self.cfg.account_id:
            payload["accountId"] = self.cfg.account_id
        return payload

    async def _order(self, side: str, stock_no: str, amount: Any, price: Any,
                     order_type: str, client_order_id: str | None,
                     device_id: str | None) -> RpcResult:
        coid = client_order_id or new_client_order_id()
        if order_type not in ("LIMIT", ""):
            return self._failed("unsupported_order_type",
                                f"插件交易只支持限价单，收到 {order_type}")
        if self.risk is not None:
            try:
                qty = int(amount)
                risk_price = float(price) if price is not None else None
            except (TypeError, ValueError):
                qty, risk_price = 0, None
            verdict = self.risk.check(side=side, symbol=(stock_no or "").strip(),
                                      amount=qty, price=risk_price)
            if not verdict.allowed:
                logger.warning("[RISK] 拦截 %s %s×%s @%s：%s",
                               side, stock_no, amount, price, verdict.reason)
                return self._failed(f"risk_{verdict.code}", verdict.reason,
                                    error_class="risk_blocked",
                                    data={"submitted": False, "client_order_id": coid,
                                          "risk": verdict.as_dict()})
        try:
            payload = self._order_payload(side, stock_no, amount, price, coid)
        except ValueError as exc:
            return self._failed("invalid_params", str(exc),
                                error_class="invalid_params",
                                data={"submitted": False, "client_order_id": coid})
        if not self.cfg.allow_live:
            return self._dry_run(payload, f"{side} {stock_no}")
        result = await self._safe("POST", "/v2/trade/orders/place", payload,
                                  write=True, client_order_id=coid)
        if result.ok and price is not None and self.risk is not None:
            self.risk.record(symbol=(stock_no or "").strip(),
                             amount=int(payload["amount"]), price=float(price))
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
                     device_id: str | None = None,
                     security: dict[str, str] | None = None) -> RpcResult:
        """撤单。网关要求精确 ``contractNumber`` + ``security``，两者缺一不可。

        ``/api/order/cancel`` 目前只传 entrust_no，因此接线时必须给 CancelRequest
        补上 market/code；本方法也支持从委托列表反查，查不到就明确报错而不是猜。
        """
        contract = str(entrust_no or "").strip()
        coid = client_order_id or new_client_order_id()
        if not contract:
            return self._failed("invalid_params", "撤单必须提供 contractNumber")
        sec = security
        if sec is None:
            orders = await self.orders_active()
            if orders.ok:
                for row in _find_rows(orders.data, contract):
                    found = _code_from_row(row)
                    if found:
                        sec = {"market": found[0], "code": found[1]}
                        break
        if not sec or sec.get("market") not in _MARKETS or not _CODE_RE.fullmatch(sec.get("code", "")):
            return self._failed(
                "security_required",
                "撤单必须带 security={market,code}；请在 /api/order/cancel 请求里补齐，"
                "或先让 cmd_qu_weituo 查询通道恢复以便反查。",
                error_class="invalid_params",
                data={"submitted": False, "client_order_id": coid})
        try:
            rid = _check_request_id(coid)
        except ValueError as exc:
            return self._failed("invalid_params", str(exc))
        payload: dict[str, Any] = {
            "contractNumber": contract,
            "security": sec,
            "clientRequestId": rid,
        }
        if self.cfg.account_id:
            payload["accountId"] = self.cfg.account_id
        if not self.cfg.allow_live:
            return self._dry_run(payload, f"cancel {contract}")
        return await self._safe("POST", "/v2/trade/orders/cancel", payload,
                                write=True, client_order_id=rid)

    async def modify(self, contract_number: str, new_price: Any,
                     security: dict[str, str], **kw: Any) -> RpcResult:
        """改单（TraderClient 无此方法，插件交易额外能力）。"""
        payload: dict[str, Any] = {
            "contractNumber": str(contract_number),
            "security": security,
            "newPrice": _decimal_str(new_price, name="newPrice"),
            "clientRequestId": _check_request_id(kw.get("client_order_id") or new_client_order_id()),
        }
        if not self.cfg.allow_live:
            return self._dry_run(payload, f"modify {contract_number}")
        return await self._safe("POST", "/v2/trade/orders/modify", payload,
                                write=True, client_order_id=payload["clientRequestId"])

    async def select_account(self, account_id: str) -> RpcResult:
        """选择交易账户（写操作；默认只在 UI 里做，不由策略调用）。"""
        payload = {"accountId": account_id}
        if not self.cfg.allow_live:
            return self._dry_run(payload, f"select_account {account_id}")
        return await self._safe("POST", "/v2/trade/accounts/select", payload, write=True)

    async def switch_account(self, slot: int, device_id: str | None = None) -> RpcResult:
        return self._failed("unsupported",
                            "插件交易按 accountId 选择账户，请用 select_account()")

    async def confirm_external_cancel(self, confirmation_token: str,
                                      entrust_no: str | None = None,
                                      client_order_id: str | None = None,
                                      device_id: str | None = None) -> RpcResult:
        return self._failed("unsupported", "插件交易没有两步确认撤单机制")

    # --- 行情兜底（交给 FQGateClient，不由交易客户端承担） --------------------

    async def market_quote(self, securities: list[str], market_group: str = "cn",
                           device_id: str | None = None) -> RpcResult:
        return self._failed("unsupported", "行情请用 FQGateClient / MarketService")

    async def market_klines(self, market: str, code: str, **kw: Any) -> RpcResult:
        return self._failed("unsupported", "行情请用 FQGateClient / MarketService")
