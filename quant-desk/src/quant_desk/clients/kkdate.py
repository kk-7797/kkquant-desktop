"""kkdate 本机行情网关客户端（2.0.1 起客户端唯一行情源）。

kkdate 的职责是「取数」：实时快照、历史 K 线、批量 K 线、交易日历。它**不提供**
目录、逐笔、除权除息、登录态等扩展接口。本模块把它们如实标成 ``UNSUPPORTED``，
绝不再偷偷回退到其它行情源或受控端——所有行情统一来源 kkdate 的硬约束。

为了少改存量行情消费方（``MarketService`` / 数据能力探测），``quote`` 仍返回
hxfile 形状的 ``records``（数字字段码），但数据完全来自 kkdate。
"""
from __future__ import annotations

import logging
import urllib.parse
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

logger = logging.getLogger(__name__)

__all__ = ["KKDateClient", "KKDateUnavailable", "UNSUPPORTED_MESSAGE"]

UNSUPPORTED_MESSAGE = "kkdate 行情网关暂不提供该能力"

#: kkdate 用量页按这个头认终端。中文必须 percent-encode：HTTP 头只能是
#: ISO-8859-1，直接塞中文会让 httpx 在发请求前抛错（kkdate 的 2.0.11 就是
#: 这么让整个桌面端连不上网关的）。
CLIENT_LABEL = "KK量化 桌面端"


def header_value(raw: str) -> str:
    """把任意标签编码成可以放进 HTTP 头的 ASCII 值。"""
    if all(0x20 <= ord(ch) <= 0x7E for ch in raw):
        return raw
    return urllib.parse.quote(raw, safe="")

# hxfile 行情字段码（只用于兼容存量解析，不改变数据来源）
_Q_SYMBOL = "5"
_Q_PRE_CLOSE = "6"
_Q_LAST = "10"
_Q_VOLUME = "13"
_Q_AMOUNT = "19"
_Q_NAME = "55"
_Q_TS = "ts"

_MARKET_TO_PREFIX = {
    "XSHG": "USHA", "SH": "USHA", "USHA": "USHA",
    "XSHE": "USZA", "SZ": "USZA", "USZA": "USZA",
    "XBEI": "USHB", "BJ": "USHB", "USHB": "USHB",
}
_PREFIX_TO_MARKET = {
    "USHA": "XSHG", "SH": "XSHG", "XSHG": "XSHG",
    "USZA": "XSHE", "SZ": "XSHE", "XSHE": "XSHE",
    "USHB": "XBEI", "BJ": "XBEI", "XBEI": "XBEI",
}

_INTERVAL_MAP = {
    "1": "1m", "1m": "1m", "5": "5m", "5m": "5m",
    "15": "15m", "15m": "15m", "30": "30m", "30m": "30m",
    "60": "60m", "60m": "60m",
    "day": "day", "1d": "day", "d": "day",
    "week": "week", "1w": "week", "w": "week",
    "month": "month", "1M": "month", "M": "month",
}
_ADJUST_MAP = {
    "": "forward", "none": "none", "None": "none", "NONE": "none",
    "forward": "forward", "qfq": "forward",
    "backward": "backward", "hfq": "backward",
}
_MINUTE_INTERVALS = {"1m", "5m", "15m", "30m", "60m"}
# 单日分钟 K 线的容量上限：1m 约 240 根，5m 48 根，15m 16 根，30m 8 根，60m 4 根。
# 网关（腾讯/新浪）只保证「单日」分钟线完整，跨日区间会被判 partial；所以分钟线
# 按交易日逐日取，再拼到够数，别再用一个 7~8 天的区间去碰运气。
_BARS_PER_DAY = {"1m": 240, "5m": 48, "15m": 16, "30m": 8, "60m": 4}


class KKDateUnavailable(RuntimeError):
    """kkdate 未启动、拒绝连接、超时或返回不可解析内容。"""

    def __init__(self, message: str = "kkdate 行情网关不可用") -> None:
        self.message = message
        super().__init__(message)


def _cell(value: Any) -> dict[str, Any]:
    return {"type": "string", "value": value}


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _iso_day(value: str) -> str:
    """``20260105`` / ``2026-01-05`` / ``2026/01/05`` → ``2026-01-05``。

    kkdate 的日历端点只认 ISO；认不出来就原样传，让服务端按 400 明确报错，
    不要在这里猜一个日期顶上。
    """
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())[:8]
    if len(digits) != 8:
        return str(value or "").strip()
    return f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"


def _code6(text: str) -> str:
    """从 ``510300.SH`` / ``510300SH`` / ``USHA510300`` 里取出 6 位数字码。"""
    digits = "".join(ch for ch in text if ch.isdigit())
    if len(digits) != 6:
        raise ValueError(f"无法解析证券代码：{text!r}")
    return digits


def _split_security(item: str) -> tuple[str, str]:
    """``USHA600519`` / ``SH600519`` / ``510300.SH`` / ``510300`` → (market, code)。"""
    text = str(item or "").strip().upper()
    if len(text) > 6 and text[:4] in _PREFIX_TO_MARKET:
        return _PREFIX_TO_MARKET[text[:4]], _code6(text[4:])
    if len(text) > 6 and text[:2] in _PREFIX_TO_MARKET:
        return _PREFIX_TO_MARKET[text[:2]], _code6(text[2:])
    code = _code6(text)
    if code.startswith("920"):
        return "XBEI", code
    if code[0] in ("5", "6", "9"):
        return "XSHG", code
    if code[0] in ("4", "8"):
        return "XBEI", code
    return "XSHE", code


def _prefix_symbol(market: str, code: str) -> str:
    return f"{_MARKET_TO_PREFIX.get(str(market).upper(), 'USHA')}{code}"


def _recent_weekdays(anchor: date, limit: int) -> list[date]:
    """从 ``anchor`` 往回找工作日（周一~周五），最多 ``limit`` 个。

    只排周末，不查交易日历：节假日请求会返回空（网关 data_state=empty），
    调用方继续往前找即可；这里不做「猜哪天开市」的推断。
    """
    days: list[date] = []
    cursor = anchor
    while len(days) < max(1, limit):
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    return days


class KKDateClient:
    """轻量异步行情客户端；失败统一抛 :class:`KKDateUnavailable`。"""

    def __init__(self, base_url: str = "http://127.0.0.1:8787",
                 timeout_secs: float = 8.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_secs = timeout_secs
        self._client: httpx.AsyncClient | None = None
        # 账号与令牌由上层在登录/切换用户时注入；空表示这次调用没有身份。
        self._account = ""
        self._token = ""

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            # 不设这几项时 httpx 会发 python-httpx/… ，kkdate 的用量页只能把它
            # 归成「Python 脚本」，一台机器和一段脚本分不开。
            "User-Agent": "kkquant-desktop/0.1",
            "X-KKDate-Client": header_value(CLIENT_LABEL),
        }
        if self._account:
            headers["X-KKDate-Account"] = header_value(self._account)
        if self._token:
            headers["X-KKDate-Token"] = header_value(self._token)
        return headers

    def set_session(self, *, token: str | None = None, account: str = "") -> None:
        """登记当前登录身份；已建好的连接复用同一组头，立即生效。

        ``token=None`` 表示「不动令牌」：桌面端登录后只会告诉引擎账号，若这里顺手
        把令牌清空，就会把之前换来的会话令牌一起抹掉。
        """
        if token is not None:
            self._token = (token or "").strip()
        self._account = (account or "").strip()
        if self._client is not None and not self._client.is_closed:
            self._client.headers.update(self._headers())

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=httpx.Timeout(self.timeout_secs, connect=0.8),
                headers=self._headers(),
            )
        return self._client

    async def aclose(self) -> None:
        if self._client is not None and not self._client.is_closed:
            await self._client.aclose()

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        client = await self._get_client()
        try:
            resp = await client.post(path, json=payload)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # 端口没开时也会抛 ConnectTimeout（它属于 TimeoutException），必须先拦：
            # 否则用户看到「请求超时 8s」，会以为网关卡住，其实服务根本没启动。
            detail = "连接超时" if isinstance(exc, httpx.ConnectTimeout) else "连接被拒绝"
            raise KKDateUnavailable(
                f"kkdate 不可达（{self.base_url}）：{detail}（服务可能没启动）") from exc
        except httpx.TimeoutException as exc:
            raise KKDateUnavailable(f"kkdate 请求超时（{self.timeout_secs}s）") from exc
        except httpx.HTTPError as exc:
            raise KKDateUnavailable(
                f"kkdate 不可达（{self.base_url}）：{str(exc) or type(exc).__name__}") from exc
        try:
            body = resp.json() if resp.content else {}
        except ValueError as exc:
            raise KKDateUnavailable(
                f"kkdate 返回非 JSON（HTTP {resp.status_code}）：{resp.text[:200]}") from exc
        if not isinstance(body, dict):
            raise KKDateUnavailable(f"kkdate 返回结构异常：{type(body).__name__}")
        if resp.status_code >= 400:
            message = body.get("message") or body.get("detail") or resp.text[:200]
            raise KKDateUnavailable(f"kkdate HTTP {resp.status_code}：{message}")
        if body.get("code") not in (0, None, "0"):
            raise KKDateUnavailable(
                f"kkdate 业务失败 code={body.get('code')}：{body.get('message', '')}")
        return body

    async def _get(self, path: str) -> dict[str, Any]:
        client = await self._get_client()
        try:
            resp = await client.get(path)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            detail = "连接超时" if isinstance(exc, httpx.ConnectTimeout) else "连接被拒绝"
            raise KKDateUnavailable(
                f"kkdate 不可达（{self.base_url}）：{detail}（服务可能没启动）") from exc
        except httpx.TimeoutException as exc:
            raise KKDateUnavailable(f"kkdate 请求超时（{self.timeout_secs}s）") from exc
        except httpx.HTTPError as exc:
            raise KKDateUnavailable(
                f"kkdate 不可达（{self.base_url}）：{str(exc) or type(exc).__name__}") from exc
        try:
            body = resp.json() if resp.content else {}
        except ValueError as exc:
            raise KKDateUnavailable(
                f"kkdate 返回非 JSON（HTTP {resp.status_code}）：{resp.text[:200]}") from exc
        if resp.status_code >= 400:
            if isinstance(body, dict):
                message = body.get("message") or body.get("detail") or body.get("error") or ""
                code = body.get("code") or body.get("error_code") or ""
                detail = f"{code}：{message}" if code else str(message)
            else:
                detail = resp.text[:200]
            raise KKDateUnavailable(
                f"kkdate HTTP {resp.status_code}：{detail or resp.text[:200]}")
        return body if isinstance(body, dict) else {"data": body}

    # --- 健康 ---------------------------------------------------------------

    async def health(self) -> dict[str, Any]:
        data = await self._get("/v1/health")
        data.setdefault("online", True)
        data.setdefault("base_url", self.base_url)
        # 兼容旧调用方读取的字段；kkdate 没有「行情连接」概念，用网关存活代替
        data.setdefault("connected", True)
        data.setdefault("quotes_connected", True)
        return data

    async def is_available(self) -> bool:
        try:
            data = await self.health()
        except KKDateUnavailable:
            return False
        return str(data.get("status") or "") == "ok"

    async def capabilities(self) -> dict[str, Any]:
        """kkdate 当前已注册 provider 与数据集能力清单（只读）。"""
        return await self._get("/v1/capabilities")

    # --- 实时快照 -----------------------------------------------------------

    async def quote(self, securities: list[str],
                    market_group: str = "cn") -> dict[str, Any]:
        if not securities:
            return {"code": 0, "message": "ok", "data": {"records": []}}
        items: list[dict[str, Any]] = []
        for sec in securities:
            market, code = _split_security(sec)
            items.append({"market": market, "code": code})
        body = await self._post("/v2/market/quote", {"securities": items})
        payload = body.get("data") if isinstance(body.get("data"), dict) else {}
        rows: list[dict[str, Any]] = []
        for item in payload.get("items") or []:
            if not isinstance(item, dict):
                continue
            market = str(item.get("market") or "")
            code = str(item.get("code") or "")
            if not code:
                continue
            last = _num(item.get("last") or item.get("last_price"))
            if last <= 0:
                continue
            rows.append({
                _Q_SYMBOL: _cell(_prefix_symbol(market, code)),
                _Q_PRE_CLOSE: _cell(_num(item.get("pre_close"))),
                _Q_LAST: _cell(last),
                _Q_VOLUME: _cell(_num(item.get("volume"))),
                _Q_AMOUNT: _cell(_num(item.get("transaction_amount"))),
                _Q_NAME: _cell(str(item.get("name") or "")),
                _Q_TS: _cell(item.get("timestamp") or ""),
            })
        return {"code": 0, "message": "ok",
                "data": {"records": [rows], "source": payload.get("source"),
                         "dataState": payload.get("data_state")}}

    # --- 历史 K 线 ----------------------------------------------------------

    @staticmethod
    def _interval(value: str | None) -> str:
        raw = str(value or "day").strip()
        return _INTERVAL_MAP.get(raw, _INTERVAL_MAP.get(raw.lower(), "day"))

    @staticmethod
    def _adjust(value: str | None) -> str:
        raw = str(value or "forward").strip()
        return _ADJUST_MAP.get(raw, "forward")

    async def _bars_once(self, market: str, code: str, interval: str,
                         start: date, end: date, adjustment: str) -> list[dict[str, Any]]:
        body = await self._post("/v2/market/bars", {
            "security": {"market": market, "code": code},
            "interval": interval,
            "range": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "adjustment": adjustment,
        })
        payload = body.get("data") if isinstance(body.get("data"), dict) else {}
        state = str(payload.get("data_state") or "")
        rows = payload.get("items") or []
        if state and state not in ("present", "partial"):
            if state == "empty_indeterminate":
                coverage = payload.get("coverage") or {}
                raise KKDateUnavailable(
                    "kkdate 无法确认该区间是否覆盖完整："
                    f"{coverage.get('status') or coverage.get('limitation') or state}")
            if state == "empty":
                return []
        return [r for r in rows if isinstance(r, dict)]

    async def klines(self, market: str, code: str, *,
                     count: int | None = None,
                     start_date: str | None = None, end_date: str | None = None,
                     interval: str = "day", adjust: str = "forward", **_: Any) -> list[dict[str, Any]]:
        if not str(code or "").strip():
            raise ValueError("code 不能为空")
        # 回测/信号有时把 ``510300.SH`` 整体塞进 code，导致 V2 网关把点号
        # 当成非法字符。统一在客户端边界拆成 market + 6 位数字码。
        market_code, code = _split_security(f"{market or ''}{code}")
        freq = self._interval(interval)
        adj = self._adjust(adjust)
        if freq in _MINUTE_INTERVALS and adj != "none":
            # 分钟线不做复权：网关没有分钟级复权因子，传 forward 会被判
            # partial/empty_indeterminate（探测里 5 根 1 分钟线就是这么挂的）。
            adj = "none"

        if start_date and end_date:
            start = datetime.strptime(start_date.replace("-", "")[:8], "%Y%m%d").date()
            end = datetime.strptime(end_date.replace("-", "")[:8], "%Y%m%d").date()
            rows = await self._bars_once(market_code, code, freq, start, end, adj)
            return [self._bar_row(r, freq) for r in rows]

        want = max(1, int(count or 1))
        if freq in _MINUTE_INTERVALS:
            return await self._klines_minute_by_day(
                market_code, code, freq, adj, want)

        if freq == "week":
            span_days = max(30, want * 10)
        elif freq == "month":
            span_days = max(90, want * 45)
        else:
            span_days = max(14, want * 2)

        end = date.today()
        rows: list[dict[str, Any]] = []
        for _ in range(6):
            start = end - timedelta(days=span_days)
            rows = await self._bars_once(market_code, code, freq, start, end, adj)
            if len(rows) >= want:
                break
            span_days *= 2
        out = [self._bar_row(r, freq) for r in rows]
        return out[-want:] if len(out) > want else out

    async def _klines_minute_by_day(self, market: str, code: str, freq: str,
                                    adjustment: str, want: int
                                    ) -> list[dict[str, Any]]:
        """分钟线逐交易日取：网关只保证单日完整，跨日区间会被判 partial。

        以前的写法把 5 根 1 分钟线换算成 7~8 天区间，网关直接回
        ``empty_indeterminate``（东财那条源 UPSTREAM_ERROR），探测和分时都
        跟着报错。改成从最近的工作日往前逐日取，够数就停；某一天拿不到就
        保留已取到的部分，一根都没有才把原始错误抛出去。
        """
        per_day = _BARS_PER_DAY.get(freq, 240)
        days = _recent_weekdays(date.today(), min(20, want // per_day + 3))
        rows: list[dict[str, Any]] = []
        error: KKDateUnavailable | None = None
        failures = 0
        for day in days:
            try:
                chunk = await self._bars_once(market, code, freq, day, day,
                                              adjustment)
            except KKDateUnavailable as exc:
                # 冷缓存时网关偶尔把单日判成 partial/indeterminate，先往前换一天；
                # 连续失败或明显是网络问题才放弃，避免 20 天 × 8s 空转。
                error = exc
                failures += 1
                if failures >= 3 or "超时" in str(exc) or "不可达" in str(exc):
                    break
                continue
            failures = 0
            if chunk:
                rows = chunk + rows
            if len(rows) >= want:
                break
        if not rows and error is not None:
            raise error
        out = [self._bar_row(r, freq) for r in rows]
        return out[-want:] if len(out) > want else out

    @staticmethod
    def _bar_row(row: dict[str, Any], freq: str) -> dict[str, Any]:
        trading_date = str(row.get("trading_date") or "")
        if freq in _MINUTE_INTERVALS:
            raw_time = str(row.get("start_time") or "")
            stamp = raw_time
            try:
                stamp = (datetime.fromisoformat(raw_time.replace("Z", "+00:00"))
                         .astimezone(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M"))
            except ValueError:
                stamp = raw_time.replace("T", " ").replace("Z", "")[:16]
            date_value = stamp or f"{trading_date} 09:30"
        else:
            date_value = trading_date
        return {
            "date": date_value,
            "open": _num(row.get("open")),
            "high": _num(row.get("high")),
            "low": _num(row.get("low")),
            "close": _num(row.get("close")),
            "volume": _num(row.get("volume")),
            "amount": _num(row.get("transaction_amount")),
        }

    # --- 盘口 / 分时 / 状态（能从 kkdate 现有数据派生） ----------------------

    async def depth(self, securities: list[dict[str, str]] | list[str]) -> dict[str, Any]:
        """五档盘口：kkdate 的 quote 已带 bids/asks，直接归一。"""
        symbols: list[str] = []
        for sec in securities:
            if isinstance(sec, dict):
                symbols.append(f"{sec.get('market') or 'USHA'}{sec.get('code') or ''}")
            else:
                symbols.append(str(sec))
        items = []
        for sec in symbols:
            market, code = _split_security(sec)
            body = await self._post("/v2/market/quote",
                                    {"security": {"market": market, "code": code}})
            payload = body.get("data") if isinstance(body.get("data"), dict) else {}
            for item in payload.get("items") or []:
                if isinstance(item, dict):
                    items.append({
                        "symbol": _prefix_symbol(item.get("market") or market,
                                                 item.get("code") or code),
                        "bids": item.get("bids") or [],
                        "asks": item.get("asks") or [],
                        "timestamp": item.get("timestamp"),
                    })
        return {"code": 0, "message": "ok", "data": {"items": items}}

    async def intraday(self, market: str, code: str) -> dict[str, Any]:
        """当日分时：取最近一个交易日的 1 分钟线。

        原来固定筛 ``date.today()``，周末/收盘后/跨零点必然空，探测还会因为
        跨日区间被判 partial 而报「异常」。现在按工作日往前找，哪天的 1 分钟
        线有数据就用哪天，返回里带 ``trade_date`` 说明实际是哪天。
        """
        error: KKDateUnavailable | None = None
        failures = 0
        for day in _recent_weekdays(date.today(), 5):
            try:
                rows = await self.klines(
                    market, code, start_date=day.isoformat(),
                    end_date=day.isoformat(), interval="1m", adjust="none")
            except KKDateUnavailable as exc:
                error = exc
                failures += 1
                if failures >= 2 or "超时" in str(exc) or "不可达" in str(exc):
                    break
                continue
            failures = 0
            points = [r for r in rows
                      if str(r.get("date") or "").startswith(day.isoformat())]
            if points:
                return {"code": 0, "message": "ok", "data": {
                    "items": points, "derived_from": "1m_bars",
                    "trade_date": day.isoformat(),
                }}
        if error is not None:
            raise error
        return {"code": 0, "message": "ok", "data": {
            "items": [], "derived_from": "1m_bars", "trade_date": ""}}

    async def trading_status(self, market: str, code: str) -> dict[str, Any]:
        """交易状态：kkdate 只给 suspended，其余按有无报价近似。"""
        market_code, digits = _split_security(f"{market}{code}")
        body = await self._post("/v2/market/quote",
                                {"security": {"market": market_code, "code": digits}})
        payload = body.get("data") if isinstance(body.get("data"), dict) else {}
        items = payload.get("items") or []
        row = items[0] if items and isinstance(items[0], dict) else {}
        suspended = bool(row.get("suspended"))
        return {"code": 0, "message": "ok", "data": {
            "market": market_code, "code": digits,
            "suspended": suspended,
            "status": "suspended" if suspended else "trading",
            "timestamp": row.get("timestamp"),
        }}

    # --- 明确不支持（不再回退其它行情源） ------------------------------------

    @staticmethod
    def _unsupported(label: str):
        raise KKDateUnavailable(f"{UNSUPPORTED_MESSAGE}：{label}")

    async def tick(self, market: str, code: str) -> Any:
        self._unsupported("逐笔成交")

    async def corporate_action(self, market: str, code: str) -> Any:
        self._unsupported("除权除息")

    async def trading_days(self, start_date: str, end_date: str) -> Any:
        """交易日历：``/v1/market/calendar/trading-days``。

        调用方（模拟盘）习惯传 ``YYYYMMDD``，端点只认 ISO，这里统一。
        返回原始 body 交给 ``trading_calendar`` 解析：那边同时认「摘要式」
        （``data[0].trading_days``，kkdate 2.0.14 起的形状）与「行式」
        （每行带 ``date`` 的旧网关形状）。取不到就抛，让调用方走指数反推。
        """
        start = _iso_day(start_date)
        end = _iso_day(end_date)
        return await self._get(
            f"/v1/market/calendar/trading-days?start={start}&end={end}")

    async def stock_cn(self, limit: int = 50, offset: int = 0) -> Any:
        self._unsupported("A 股证券目录")

    async def search_symbols(self, pattern: str, need_market: bool = False) -> Any:
        self._unsupported("证券搜索")

    async def complete_code(self, code: str) -> Any:
        self._unsupported("代码补全")

    async def complete_codes(self, codes: list[str]) -> Any:
        self._unsupported("代码补全")

    async def login(self, username: str, password: str) -> Any:
        self._unsupported("登录（kkdate 无账号体系）")

    async def cached_login(self, client_path: str | None = None) -> Any:
        self._unsupported("缓存登录")

    async def qr_begin(self) -> Any:
        self._unsupported("扫码登录")

    async def qr_poll(self, flow_id: str) -> Any:
        self._unsupported("扫码登录")

    async def logout(self) -> Any:
        self._unsupported("登出")

    async def watchlist(self, **_: Any) -> Any:
        self._unsupported("自选股")
