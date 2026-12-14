"""公共研究源客户端：财务报表 / 一致预期 / 公告 / 估值历史（P4）。

定位与 ``clients/market.py`` 相反：

- 行情只认 kkdate 一个来源，缺了就如实说不可用；
- 研究数据是**补缺口**的旁路。公开网页接口没有 SLA、字段会改版，所以默认关闭，
  开启后按单标的、按需抓一小段，返回统一信封（``ok/partial/failed`` +
  ``missing`` + ``errors``），由上层决定降级方式，而不是把异常抛到界面。

硬约束：

1. 只读 GET，不登录、不带 cookie、不翻页抓全量（默认 ≤ 20 条）；
2. 解析只认**核对过的字段名**；字段改版宁可返回 ``failed/bad_response``，不猜语义；
3. 单位不换算：金额原样「元」，比率原样「百分数」（与 ``calc`` 的「一律小数」不同，
   换算是调用方的事，这里保留来源原始口径，避免二次换算错）。

已核对（2026-12-14 实抓）的字段：

- 财务 ``RPT_LICO_FN_CPD``：REPORTDATE / TOTAL_OPERATE_INCOME / PARENT_NETPROFIT /
  WEIGHTAVG_ROE / YSTZ / SJLTZ / BASIC_EPS / BPS / NOTICE_DATE / DATATYPE
- 预期 ``RPT_WEB_RESPREDICT``：RATING_* / YEAR1-4 / YEAR_MARK1-4 / EPS1-4 /
  DEC_AIMPRICEMAX / DEC_AIMPRICEMIN
- 估值 ``RPT_VALUEANALYSIS_DET``：TRADE_DATE / PE_TTM / PE_LAR / PB_MRQ / PS_TTM /
  CLOSE_PRICE / TOTAL_MARKET_CAP
- 公告 ``np-anotice-stock``：data.list[].{title, notice_date, art_code,
  codes[0].stock_code, columns[0].column_name}
"""
from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

__all__ = [
    "ResearchFetch", "PublicResearchClient", "PublicResearchUnavailable",
    "CAPABILITIES", "SOURCE_ID", "parse_financials", "parse_estimates",
    "parse_pe_history", "parse_announcements", "code_of", "classify_error",
]

DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
ANNOUNCEMENT_URL = "https://np-anotice-stock.eastmoney.com/api/security/ann"
SOURCE_ID = "eastmoney_public"
SOURCE_LABEL = "东方财富公开接口"

#: 客户端负责的四类能力（与 catalog 的能力 ID 一一对应）
CAPABILITIES: tuple[str, ...] = (
    "fundamental.report",
    "estimate.consensus",
    "valuation.history",
    "news.announcement",
)

_DATACENTER_REPORTS = {
    "fundamental.report": ("RPT_LICO_FN_CPD", "REPORTDATE"),
    "estimate.consensus": ("RPT_WEB_RESPREDICT", "YEAR1"),
    "valuation.history": ("RPT_VALUEANALYSIS_DET", "TRADE_DATE"),
}

_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


class PublicResearchUnavailable(RuntimeError):
    """公共源不可用（网络/鉴权/结构改版）。消息带中文关键词，供 probe 分类。"""


@dataclass
class ResearchFetch:
    """一次抓取的统一信封。``items`` 里的每行都必须带 ``asOf``。"""

    capability: str
    symbol: str
    status: str                       # ok | partial | failed
    items: list[dict[str, Any]] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)
    source: str = SOURCE_ID
    url: str = ""
    latency_ms: int = 0
    fetched_at: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "capability": self.capability,
            "symbol": self.symbol,
            "status": self.status,
            "items": self.items,
            "missing": self.missing,
            "errors": self.errors,
            "source": self.source,
            "url": self.url,
            "latencyMs": self.latency_ms,
            "fetchedAt": self.fetched_at or _now(),
        }


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


# --- 纯函数：标的代码与数值归一 ------------------------------------------------

def code_of(symbol: str) -> str:
    """``USHA600519`` / ``600519`` / ``600519.SH`` → ``600519``；不合法返回空串。"""
    text = str(symbol or "").strip().upper()
    if not text:
        return ""
    match = re.search(r"(\d{6})", text)
    return match.group(1) if match else ""


def _num(value: Any) -> float | None:
    if value is None or value == "" or value == "-":
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed and abs(parsed) != float("inf") else None


def _date(value: Any) -> str:
    text = str(value or "").strip()
    return text[:10] if len(text) >= 10 else ""


def _datacenter_rows(payload: Any) -> list[dict[str, Any]]:
    """``{"success": true, "result": {"data": [...]}}`` → 行列表。"""
    if not isinstance(payload, dict):
        raise ValueError("返回不是 JSON 对象")
    if payload.get("success") is False:
        raise ValueError(f"来源报错：{payload.get('message') or payload.get('code')}")
    result = payload.get("result")
    if not isinstance(result, dict):
        raise ValueError("返回缺少 result（报表名可能已变更）")
    rows = result.get("data")
    if not isinstance(rows, list):
        raise ValueError("返回 result.data 不是数组")
    return [row for row in rows if isinstance(row, dict)]


# --- 纯函数：四类解析 ----------------------------------------------------------

def parse_financials(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """财报：累计口径（三季报就是前三季），转单季交给 ``calc.series``。"""
    out: list[dict[str, Any]] = []
    for row in _datacenter_rows(payload):
        period = _date(row.get("REPORTDATE"))
        if not period:
            continue
        out.append({
            "asOf": period,
            "reportPeriod": period,
            "revenue": _num(row.get("TOTAL_OPERATE_INCOME")),
            "netProfit": _num(row.get("PARENT_NETPROFIT")),
            "roe": _num(row.get("WEIGHTAVG_ROE")),
            "revenueYoY": _num(row.get("YSTZ")),
            "profitYoY": _num(row.get("SJLTZ")),
            "eps": _num(row.get("BASIC_EPS")),
            "bps": _num(row.get("BPS")),
            "publishedAt": _date(row.get("NOTICE_DATE")),
            "periodLabel": str(row.get("DATATYPE") or ""),
        })
    out.sort(key=lambda r: r["reportPeriod"], reverse=True)
    # 缺口只报「核心字段整列为空」；debt_ratio 公共源本来就没有，
    # 把它算 missing 会让每次抓取都降级成 partial，反而看不出真正的问题。
    missing: list[str] = []
    if out and all(r["revenue"] is None for r in out):
        missing.append("revenue")
    if out and all(r["netProfit"] is None for r in out):
        missing.append("net_profit")
    return out, missing


def parse_estimates(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """一致预期是一张快照表（一行），按年展开成 EPS 序列。"""
    rows = _datacenter_rows(payload)
    if not rows:
        return [], []
    row = rows[0]
    today = datetime.now().strftime("%Y-%m-%d")
    eps = []
    for index in (1, 2, 3, 4):
        year = row.get(f"YEAR{index}")
        value = _num(row.get(f"EPS{index}"))
        if year is None or value is None:
            continue
        eps.append({
            "year": int(year) if str(year).isdigit() else year,
            "eps": value,
            "isEstimate": str(row.get(f"YEAR_MARK{index}") or "").upper() == "E",
        })
    target_min = _num(row.get("DEC_AIMPRICEMIN"))
    target_max = _num(row.get("DEC_AIMPRICEMAX"))
    item = {
        "asOf": today,
        "name": str(row.get("SECURITY_NAME_ABBR") or ""),
        "industry": str(row.get("INDUSTRY_BOARD") or ""),
        "ratings": {
            "orgs": _num(row.get("RATING_ORG_NUM")),
            "buy": _num(row.get("RATING_BUY_NUM")),
            "add": _num(row.get("RATING_ADD_NUM")),
            "neutral": _num(row.get("RATING_NEUTRAL_NUM")),
            "reduce": _num(row.get("RATING_REDUCE_NUM")),
        },
        "epsForecast": eps,
        "targetPrice": {"min": target_min, "max": target_max},
    }
    missing: list[str] = []
    if not eps:
        missing.append("eps_forecast")
    if target_min is None and target_max is None:
        missing.append("target_price")
    return [item], missing


def parse_pe_history(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    out: list[dict[str, Any]] = []
    for row in _datacenter_rows(payload):
        trade_date = _date(row.get("TRADE_DATE"))
        if not trade_date:
            continue
        out.append({
            "asOf": trade_date,
            "peTtm": _num(row.get("PE_TTM")),
            "peLyr": _num(row.get("PE_LAR")),
            "pb": _num(row.get("PB_MRQ")),
            "ps": _num(row.get("PS_TTM")),
            "close": _num(row.get("CLOSE_PRICE")),
            "marketCap": _num(row.get("TOTAL_MARKET_CAP")),
        })
    out.sort(key=lambda r: r["asOf"], reverse=True)
    return out, []


def parse_announcements(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = data.get("list") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise ValueError("公告返回缺少 data.list（接口可能已改版）")
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        art_code = str(row.get("art_code") or "")
        codes = row.get("codes") if isinstance(row.get("codes"), list) else []
        code = ""
        if codes and isinstance(codes[0], dict):
            code = str(codes[0].get("stock_code") or "")
        columns = row.get("columns") if isinstance(row.get("columns"), list) else []
        column = ""
        if columns and isinstance(columns[0], dict):
            column = str(columns[0].get("column_name") or "")
        notice_date = _date(row.get("notice_date") or row.get("display_time"))
        if not notice_date or not art_code:
            continue
        out.append({
            "asOf": notice_date,
            "title": str(row.get("title") or "").strip(),
            "type": column,
            "url": (f"https://data.eastmoney.com/notices/detail/{code}/{art_code}.html"
                    if code else ""),
            "artCode": art_code,
        })
    return out, []


_PARSERS: dict[str, Callable[[Any], tuple[list[dict[str, Any]], list[str]]]] = {
    "fundamental.report": parse_financials,
    "estimate.consensus": parse_estimates,
    "valuation.history": parse_pe_history,
    "news.announcement": parse_announcements,
}


# --- 异常分类：消息里带上 probe 能识别的中文关键词 ----------------------------

def classify_error(exc: BaseException) -> tuple[str, str]:
    """异常 → (error_class, 带关键词的消息)。顺序即优先级。"""
    text = str(exc or "")
    lower = text.lower()
    name = type(exc).__name__.lower()
    if isinstance(exc, TimeoutError) or "timeout" in name or "timeout" in lower \
            or "超时" in text:
        return "timeout", f"公共源超时：{text or name}"
    if "401" in text or "403" in text or "unauthorized" in lower or "forbidden" in lower:
        return "auth", f"HTTP 401/403 未授权：{text}"
    if "404" in text or "405" in text:
        return "unsupported", f"HTTP 404 来源不支持该接口：{text}"
    if isinstance(exc, ValueError):
        return "bad_response", f"返回结构无法解析：{text}"
    if "connect" in name or "connection" in lower or "不可达" in text \
            or "name or service" in lower or "getaddrinfo" in lower:
        return "absent", f"公共源不可达：{text or name}"
    return "error", f"公共源异常：{text or name}"


# --- 客户端 -------------------------------------------------------------------

Fetcher = Callable[[str, dict[str, Any]], Awaitable[Any]]


class PublicResearchClient:
    """按需抓取公共研究数据。

    ``enabled`` 是硬开关：默认 False 时 ``fetch`` 直接返回 ``disabled`` 失败
    信封，一个字节都不出网。仓库有「外部域名只允许出现在显式开启的模块」的
    守卫（``tests/test_zero_egress.py``），所以这里不能靠调用方自觉。
    """

    def __init__(self, transport: Fetcher | None = None, *,
                 timeout: float = 8.0, page_size: int = 20,
                 enabled: bool = False) -> None:
        self._transport = transport
        self.timeout = float(timeout)
        self.page_size = max(1, min(int(page_size), 100))
        self.enabled = bool(enabled)
        self._http: Any = None

    # -- 传输层 ---------------------------------------------------------------
    async def _get_json(self, url: str, params: dict[str, Any]) -> Any:
        if self._transport is not None:
            return await self._transport(url, params)
        import httpx  # noqa: PLC0415 - 只有真取数时才需要，导入期不拖依赖

        if self._http is None:
            self._http = httpx.AsyncClient(
                timeout=self.timeout,
                headers={"User-Agent": _UA, "Referer": "https://data.eastmoney.com/"},
            )
        response = await self._http.get(url, params=params)
        response.raise_for_status()
        return response.json()

    async def aclose(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    # -- 请求参数 -------------------------------------------------------------
    def _request_for(self, capability: str, code: str,
                     limit: int) -> tuple[str, dict[str, Any]]:
        if capability == "news.announcement":
            return ANNOUNCEMENT_URL, {
                "sr": -1,
                "page_size": limit,
                "page_index": 1,
                "ann_type": "A",
                "client_source": "web",
                "stock_list": code,
            }
        report, sort_column = _DATACENTER_REPORTS[capability]
        return DATACENTER_URL, {
            "reportName": report,
            "columns": "ALL",
            "filter": f'(SECURITY_CODE="{code}")',
            "pageNumber": 1,
            "pageSize": limit,
            "sortColumns": sort_column,
            "sortTypes": -1,
            "source": "WEB",
            "client": "WEB",
        }

    # -- 主入口 ---------------------------------------------------------------
    async def fetch(self, capability: str, symbol: str, *,
                    limit: int | None = None) -> ResearchFetch:
        cap = str(capability or "").strip()
        code = code_of(symbol)
        started = time.perf_counter()
        if not self.enabled:
            return self._failed(cap, symbol, "disabled",
                                "公共研究源默认关闭：到「设置 → 数据能力」开启后再取数",
                                started)
        if cap not in _PARSERS:
            return self._failed(cap, symbol, "unsupported",
                                f"该能力不由公共研究源提供：{cap}", started)
        if not code:
            return self._failed(cap, symbol, "bad_request",
                                f"代码格式应为 600519 或 USHA600519：{symbol}", started)
        url, params = self._request_for(cap, code, limit or self.page_size)
        try:
            payload = await self._get_json(url, params)
        except Exception as exc:  # noqa: BLE001 - 任何网络/HTTP 失败都落信封
            error_class, message = classify_error(exc)
            return self._failed(cap, code, error_class, message, started, url=url)
        try:
            items, missing = _PARSERS[cap](payload)
        except ValueError as exc:
            error_class, message = classify_error(exc)
            return self._failed(cap, code, error_class, message, started, url=url)
        if not items:
            return self._failed(cap, code, "empty",
                                "接口返回 0 条：代码可能不存在、已退市，或字段已改版",
                                started, url=url)
        return ResearchFetch(
            capability=cap,
            symbol=code,
            status="partial" if missing else "ok",
            items=items,
            missing=missing,
            source=SOURCE_ID,
            url=url,
            latency_ms=int((time.perf_counter() - started) * 1000),
            fetched_at=_now(),
        )

    def _failed(self, capability: str, symbol: str, error_class: str,
                message: str, started: float, *, url: str = "") -> ResearchFetch:
        return ResearchFetch(
            capability=capability,
            symbol=code_of(symbol) or symbol,
            status="failed",
            errors=[{"class": error_class, "message": message[:500]}],
            source=SOURCE_ID,
            url=url,
            latency_ms=int((time.perf_counter() - started) * 1000),
            fetched_at=_now(),
        )
