"""FQGate 行情客户端（Layer 3 数据层）。

FQGate 是本机闭源行情网关（默认 ``http://127.0.0.1:17281``），其主程序同时也是一个
MCP Server。本模块走它的 HTTP API——比 MCP 更适合被本工程的 REST/WS 后端复用，
且路径与 guling-trader 的 ``fqgate_proxy.py`` 完全一致，避免两套契约漂移。

    market.health → GET  /v1/market/health
    market.quote  → POST /v1/market/realtime/{market_group}（默认 cn）
    market.klines → POST /v1/market/history/klines

市场码沿用 FQGate 实测契约：沪 A=USHA、深 A=USZA；日期 YYYYMMDD；
``count`` 与 ``start_date/end_date`` **互斥**。
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# 与 guling-trader fqgate_proxy 保持一致的复权枚举（对齐 FQGate v1.0.5 KlineAdjustment）
ADJUST_NONE = "None"        # 不复权
ADJUST_FORWARD = "forward"   # 前复权
ADJUST_BACKWARD = "backward"  # 后复权

_HTTP_ERROR_HINT = (
    "FQGate 不可达（未安装/未启动）。请先启动 FQGate 主程序并确认行情连接可用。"
)


# 同花顺 hxfile 历史 K 线字段码（日线/分钟线跨周期统一；实测 600000 日线吻合）
#   1=日期(YYYYMMDD) 7=开盘 8=最高 9=最低 11=收盘 13=成交量(股) 19=成交额(元)
_HX_KLINE_FIELDS = {
    1: "date",
    7: "open",
    8: "high",
    9: "low",
    11: "close",
    13: "volume",
    19: "amount",
}


def _hx_scalar(node: Any) -> Any:
    """hxfile 字段值形如 ``{"type": "float", "value": 9.78}``，也可能已是裸值。"""
    if isinstance(node, dict):
        return node.get("value")
    return node


def _fmt_hx_date(v: Any) -> str:
    s = str(v)
    if len(s) == 8 and s.isdigit():
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    return s


def _parse_hxfile_klines(data: Any) -> list[dict[str, Any]]:
    """把 FQGate ``/v1/market/history/klines`` 的 hxfile 原始响应解析成标准 OHLCV。

    hxfile 结构::

        {"code":0, "message":"...",
         "data": {"format":"hxfile", "records":[ [ {field_code:{"type":...,"value":...}}, ... ] ]}}

    ``records`` 可能是「分段数组→记录数组→字段字典」，字段字典的 key 是同花顺
    数字字段码（见 ``_HX_KLINE_FIELDS``），value 是 ``{type, value}`` 嵌套。
    若记录已是平铺对象（decoded/受控端格式），原样保留以兼容。
    """
    if not isinstance(data, dict):
        return []
    inner = data.get("data") if ("code" in data and "data" in data) else data
    if not isinstance(inner, dict):
        return []
    records = inner.get("records")
    if not isinstance(records, list) or not records:
        return []
    rows: list[dict[str, Any]] = []
    for segment in records:
        if not isinstance(segment, list):
            segment = [segment]
        for rec in segment:
            if not isinstance(rec, dict):
                continue
            keys = list(rec.keys())
            if keys and all(str(k).isdigit() for k in keys):
                row: dict[str, Any] = {}
                for code_str, node in rec.items():
                    field = _HX_KLINE_FIELDS.get(int(code_str))
                    if field is None:
                        continue
                    val = _hx_scalar(node)
                    if val is None:
                        continue
                    row[field] = _fmt_hx_date(val) if field == "date" else float(val)
                if row.get("date") and all(
                    row.get(k) is not None for k in ("open", "high", "low", "close")
                ):
                    rows.append(row)
            else:
                # 平铺对象：原样保留（兼容 decoded / 受控端返回）
                rows.append(rec)
    return rows


def _normalize_klines_response(data: Any) -> list[dict[str, Any]]:
    """把 klines 接口任意形态的返回统一成标准 OHLCV 列表。"""
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        return []
    parsed = _parse_hxfile_klines(data)
    if parsed:
        return parsed
    # 信封 / 普通 dict：尝试取 list 子字段（兼容受控端兜底等）
    inner = data.get("data") if ("code" in data and "data" in data) else data
    if isinstance(inner, list):
        return inner
    for key in ("klines", "data", "items", "result"):
        v = (inner if isinstance(inner, dict) else data).get(key)
        if isinstance(v, list):
            return v
    return [data]


class FQGateUnavailable(RuntimeError):
    """FQGate 未启动、拒绝连接或返回非 JSON。"""


# 连接预算（2026-11-28 实测）：FQGate 是本机回环服务，真起来时握手是毫秒级；没启动时
# 本机防火墙会对回环未监听端口丢 SYN，原始 socket 也要 2030ms 才 refused，默认 6s 预算
# 会真的把风控接口拖到 2 秒。这里单独把 connect 收紧到 0.5s。
_CONNECT_TIMEOUT_SECS = 0.5


class FQGateClient:
    """轻量异步行情客户端。所有方法在失败时抛 ``FQGateUnavailable``。"""

    def __init__(self, base_url: str = "http://127.0.0.1:17281", timeout_secs: float = 6.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_secs = timeout_secs
        self._client: httpx.AsyncClient | None = None

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                # connect 单独收紧，理由见 _CONNECT_TIMEOUT_SECS
                timeout=httpx.Timeout(self.timeout_secs, connect=_CONNECT_TIMEOUT_SECS),
                # 回环请求不跟着系统代理走（企业代理环境里回环请求也不该被代理接管）
                trust_env=False,
                headers={"Accept": "application/json",
                         "User-Agent": "quant-desk/0.1"},
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def _request(self, method: str, path: str,
                       payload: dict[str, Any] | None = None) -> Any:
        client = await self._get_client()
        try:
            if payload is None:
                resp = await client.request(method, path)
            else:
                resp = await client.request(method, path, json=payload)
        except httpx.ConnectError as exc:
            raise FQGateUnavailable(_HTTP_ERROR_HINT) from exc
        except httpx.TimeoutException as exc:
            raise FQGateUnavailable(
                f"FQGate 未响应（连接 {_CONNECT_TIMEOUT_SECS}s / 响应 {self.timeout_secs}s 内超时）"
            ) from exc
        except httpx.HTTPError as exc:
            raise FQGateUnavailable(f"FQGate 网络异常：{exc}") from exc

        if resp.status_code >= 400:
            raise FQGateUnavailable(
                f"FQGate 返回 HTTP {resp.status_code}：{resp.text[:300]}")
        if not resp.content:
            return None
        try:
            return resp.json()
        except ValueError as exc:
            raise FQGateUnavailable(f"FQGate 返回了非 JSON 内容：{exc}") from exc

    # --- 对外能力 ---------------------------------------------------------

    async def health(self) -> dict[str, Any]:
        """网关健康与行情连接状态。"""
        data = await self._request("GET", "/v1/market/health")
        return data if isinstance(data, dict) else {"raw": data}

    async def quote(self, securities: list[str],
                    market_group: str = "cn",
                    query_key: str | None = None) -> dict[str, Any]:
        """实时快照。securities 形如 ``USHA600000``（单次最多 100 个）。

        按 FQGate OpenAPI 契约，realtime 接口的 ``securities`` 是 ``MarketSecurity``
        **对象数组**（每项 ``{market, code}``），不是字符串数组——这里把
        ``USHA600000`` 拆成 ``{"market": "USHA", "code": "600000"}`` 再发送，否则
        FQGate 返回 HTTP 400「请求内容不完整」。
        """
        if not securities:
            raise ValueError("securities 不能为空")
        payload: dict[str, Any] = {
            "securities": [self._to_security(s) for s in securities],
        }
        if query_key:
            payload["query_key"] = query_key
        data = await self._request("POST", f"/v1/market/realtime/{market_group}", payload)
        return data if isinstance(data, dict) else {"raw": data}

    async def klines(
        self,
        market: str,
        code: str,
        *,
        count: int | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        interval: str = "day",
        adjust: str = ADJUST_NONE,
    ) -> list[dict[str, Any]]:
        """历史 K 线。``count`` 与 ``start_date``+``end_date`` 必须二选一。"""
        payload: dict[str, Any] = {"market": market, "code": code}
        if count is not None:
            if count <= 0:
                raise ValueError("count 必须为正整数")
            if start_date is not None or end_date is not None:
                raise ValueError("count 与 start_date/end_date 互斥（FQGate 契约）")
            payload["count"] = count
        else:
            if not start_date or not end_date:
                raise ValueError("必须提供 count 或 start_date+end_date 之一")
            payload["start_date"] = start_date
            payload["end_date"] = end_date
        if interval:
            payload["interval"] = interval
        if adjust:
            payload["adjust"] = adjust

        data = await self._request("POST", "/v1/market/history/klines", payload)
        # FQGate 返回 hxfile 原始嵌套格式，解析成标准 OHLCV 列表
        # （兼容受控端兜底 / 未来 decoded 格式：解析器会原样保留平铺对象）
        return _normalize_klines_response(data)
    # --- 信封与参数辅助 -----------------------------------------------------

    @staticmethod
    def _unwrap_envelope(data: Any) -> Any:
        """FQGate 信封 ``{code, message, data}``：``code != 0`` 抛错，否则返回 ``data``。

        部分端点（如 health）不走信封，原样返回。``data`` 为 ``None`` 时也原样返回，
        交由调用方判断。
        """
        if isinstance(data, dict) and "code" in data and "data" in data:
            code = data.get("code")
            if code not in (0, None, "0"):
                msg = data.get("message", "")
                raise FQGateUnavailable(f"FQGate 业务失败 code={code}：{msg}")
            return data.get("data")
        return data

    @staticmethod
    def _conn_params(conn: dict[str, Any]) -> dict[str, Any]:
        """过滤掉连接参数中的 None，避免覆盖 FQGate 默认值。"""
        return {k: v for k, v in conn.items() if v is not None}

    @staticmethod
    def _to_security(sec: dict[str, str] | str) -> dict[str, str]:
        """把 ``USHA600000`` 拆成 ``{market: USHA, code: 600000}``；dict 原样返回。"""
        if isinstance(sec, dict):
            return sec
        if not sec or len(sec) < 5:
            raise ValueError(f"无法解析证券标识：{sec!r}（期望形如 USHA600000）")
        return {"market": sec[:4], "code": sec[4:]}

    # --- 会话登录 -----------------------------------------------------------

    async def login(self, username: str, password: str, **conn: Any) -> Any:
        """账号密码登录。``conn`` 透传 MarketConnectionParams（均可选）。"""
        payload = {"username": username, "password": password}
        payload.update(self._conn_params(conn))
        data = await self._request("POST", "/v1/market/session/login", payload)
        return self._unwrap_envelope(data)

    async def qr_begin(self, **conn: Any) -> Any:
        """App 扫码登录：获取二维码。返回 ``{flow_id, qr_image_base64, ...}``。"""
        payload = self._conn_params(conn)
        data = await self._request("POST", "/v1/market/session/qr/begin", payload)
        return self._unwrap_envelope(data)

    async def qr_poll(self, flow_id: int) -> Any:
        """App 扫码登录：轮询扫码状态。``flow_id`` 由 :meth:`qr_begin` 返回。"""
        data = await self._request("POST", "/v1/market/session/qr/poll",
                                   {"flow_id": flow_id})
        return self._unwrap_envelope(data)

    async def cached_login(self, client_path: str, **conn: Any) -> Any:
        """本机快捷登录。``client_path`` 为同花顺安装目录绝对路径。"""
        payload = {"client_path": client_path}
        payload.update(self._conn_params(conn))
        data = await self._request("POST", "/v1/market/session/cached-login", payload)
        return self._unwrap_envelope(data)

    async def logout(self) -> Any:
        """退出登录。返回 ``{connected: false}`` 表示退出成功。"""
        data = await self._request("DELETE", "/v1/market/session")
        return self._unwrap_envelope(data)

    # --- 历史与实时行情扩展 -------------------------------------------------

    async def trading_status(self, market: str, code: str) -> Any:
        """交易状态（停牌/交易中/集合竞价等）。"""
        data = await self._request("POST", "/v1/market/realtime/trading-status",
                                   {"market": market, "code": code})
        return self._unwrap_envelope(data)

    async def depth(self, securities: list[dict[str, str]] | list[str]) -> Any:
        """五档盘口。``securities`` 元素可为 ``{market, code}`` 或 ``USHA600000`` 字符串。"""
        if not securities:
            raise ValueError("securities 不能为空")
        payload = {"securities": [self._to_security(s) for s in securities]}
        data = await self._request("POST", "/v1/market/history/depth", payload)
        return self._unwrap_envelope(data)

    async def tick(self, market: str, code: str) -> Any:
        """普通成交明细。"""
        data = await self._request("POST", "/v1/market/history/tick",
                                   {"market": market, "code": code})
        return self._unwrap_envelope(data)

    async def corporate_action(self, market: str, code: str) -> Any:
        """除权除息数据。"""
        data = await self._request("POST", "/v1/market/history/corporate-action",
                                   {"market": market, "code": code})
        return self._unwrap_envelope(data)

    async def intraday(self, market: str, code: str) -> Any:
        """当日分时数据。"""
        data = await self._request("POST", "/v1/market/history/intraday",
                                   {"market": market, "code": code})
        return self._unwrap_envelope(data)

    # --- 日历与目录 ---------------------------------------------------------

    async def trading_days(self, start_date: str, end_date: str) -> Any:
        """交易日历。日期格式 ``YYYYMMDD``。返回 ``{records: [...], row_count, ...}``。"""
        if not start_date or not end_date:
            raise ValueError("start_date 与 end_date 必须同时提供")
        data = await self._request("POST", "/v1/market/calendar/trading-days",
                                   {"start_date": start_date, "end_date": end_date})
        return self._unwrap_envelope(data)

    async def search_symbols(self, pattern: str,
                             need_market: str | None = None) -> Any:
        """搜索证券。``pattern`` 为名称或代码片段。"""
        if not pattern:
            raise ValueError("pattern 不能为空")
        payload: dict[str, Any] = {"pattern": pattern}
        if need_market:
            payload["need_market"] = need_market
        data = await self._request("POST", "/v1/market/catalog/search-symbols", payload)
        return self._unwrap_envelope(data)

    async def complete_code(self, code: str) -> Any:
        """证券代码补全（单个）。"""
        data = await self._request("POST", "/v1/market/catalog/complete-code",
                                   {"code": code})
        return self._unwrap_envelope(data)

    async def complete_codes(self, codes: list[str]) -> Any:
        """证券代码批量补全。"""
        if not codes:
            raise ValueError("codes 不能为空")
        data = await self._request("POST", "/v1/market/catalog/complete-code",
                                   {"codes": list(codes)})
        return self._unwrap_envelope(data)

    async def stock_cn(self, limit: int = 50, offset: int = 0) -> Any:
        """沪深证券目录。``limit`` 默认 50，``offset`` 默认 0。"""
        if limit <= 0:
            raise ValueError("limit 必须为正整数")
        if offset < 0:
            raise ValueError("offset 不能为负")
        data = await self._request("POST", "/v1/market/catalog/stock-cn",
                                   {"limit": limit, "offset": offset})
        return self._unwrap_envelope(data)
