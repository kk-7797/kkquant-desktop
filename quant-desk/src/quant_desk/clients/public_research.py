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
    "CAPABILITIES", "SOURCE_ID", "SECTOR_CAPABILITY", "SECTOR_DIRECTORY_KEY",
    "MARKET_BREADTH", "MARKET_TURNOVER", "MARKET_KEY", "BREADTH_NOTE", "TURNOVER_NOTE",
    "parse_financials", "parse_estimates",
    "parse_pe_history", "parse_announcements",
    "parse_sector_directory", "parse_sector_members",
    "parse_market_breadth", "summarize_breadth", "parse_turnover_rank",
    "board_numeric", "code_of", "classify_error",
]

DATACENTER_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
ANNOUNCEMENT_URL = "https://np-anotice-stock.eastmoney.com/api/security/ann"
# 市场宽度两条来源都**不是**数据中心的报表接口：分布走 push2ex，成交额榜走新浪。
BREADTH_URL = "https://push2ex.eastmoney.com/getTopicZDFenBu"
TURNOVER_URL = ("https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                "Market_Center.getHQNodeData")
SOURCE_ID = "eastmoney_public"
SOURCE_LABEL = "东方财富公开接口"

#: 客户端负责的四类能力（与 catalog 的能力 ID 一一对应）
CAPABILITIES: tuple[str, ...] = (
    "fundamental.report",
    "estimate.consensus",
    "valuation.history",
    "news.announcement",
)

#: 按板块（不是按标的）取的第五类：行业目录 + 成分。
#: 它不进上面的按标的抓取路径：一个板块一次请求，键是板块代码。
SECTOR_CAPABILITY = "sector.member"
SECTOR_DIRECTORY_KEY = "DIRECTORY"
_INDUSTRY_REPORT = "RPT_INDUSTRY_LIST"
_MEMBER_REPORT = "RPT_F10_CORETHEME_BOARDTYPE"

#: 按市场取的第六、第七类：涨跌分布与成交额榜。同样不走 ``fetch`` 的按标的路径，
#: 落库键统一 ``MARKET``。这两个只用于展示市场宽度，不进策略数据线。
MARKET_BREADTH = "market.breadth"
MARKET_TURNOVER = "market.turnover"
MARKET_KEY = "MARKET"
BREADTH_NOTE = ("东财涨跌分布（push2ex）：档位以来源为准，11 为涨停、-11 为跌停、"
                "0 为平盘；只给家数，没有成分，不用于算个股涨跌幅")
TURNOVER_NOTE = ("成交额榜取新浪 hs_a 节点，单位元、按成交额降序；来源不给交易日期，"
                 "asOf 是取数当天。与东财口径不可拼接——两家的成交额统计范围不同")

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


# --- 纯函数：板块目录与成分（按板块取，不按标的） ------------------------------

def board_numeric(board: str) -> str:
    """``BK0896`` / ``bk896`` / ``896`` → ``896``；不是板块代码就返回空串。

    公开报表里的 ``BOARD_CODE`` 是不带前缀、也不带前导零的数字（``"475"``），
    而界面和本地仓用 ``BK0475`` 这种写法，两边靠这里对齐，不做第二张映射表。
    """
    text = str(board or "").strip().upper()
    if not text:
        return ""
    match = re.fullmatch(r"BK(\d{3,4})", text) or re.fullmatch(r"(\d{3,4})", text)
    if match is None:
        return ""
    return str(int(match.group(1)))


def _board_code(code: Any) -> str:
    """任意写法（``475`` / ``BK0475`` / ``bk475``）→ ``BK0475``；不是板块码给空串。"""
    digits = board_numeric(str(code or ""))
    if not digits:
        return ""
    return f"BK{int(digits):04d}"


def parse_sector_directory(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """行业目录（``RPT_INDUSTRY_LIST``，实测 40 条）。

    目录报表的 ``BOARD_CODE`` 实测是**带前缀**的 ``"BK0736"``，而成分报表给的是
    裸数字 ``"896"``——两者都经 ``_board_code`` 收敛成 ``BKxxxx``，免得下游各写一份。
    """
    today = datetime.now().strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    for row in _datacenter_rows(payload):
        code = _board_code(row.get("BOARD_CODE"))
        name = str(row.get("BOARD_NAME") or "").strip()
        if not code or not name:
            continue
        out.append({
            "asOf": today,
            "code": code,
            "name": name,
            # 这个字段是「口径最后变更日」，不是行情日；只作参考，不参与判定
            "latestDate": _date(row.get("LATEST_DATE")) or None,
        })
    return out, []


def parse_sector_members(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """板块成分（``RPT_F10_CORETHEME_BOARDTYPE`` 按 ``BOARD_CODE`` 过滤）。

    ``IS_PRECISE=1`` 表示主营/明确命中，``0`` 表示泛概念挂靠——做板块强弱时
    两者混用会把「沾边」算成「同板块」，所以原样带出来由调用方决定。
    """
    today = datetime.now().strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    for row in _datacenter_rows(payload):
        code = str(row.get("SECURITY_CODE") or "").strip()
        if not re.fullmatch(r"\d{6}", code):
            continue
        out.append({
            "asOf": today,
            "symbol": code,
            "name": str(row.get("SECURITY_NAME_ABBR") or "").strip(),
            "boardCode": _board_code(row.get("BOARD_CODE")),
            "boardName": str(row.get("BOARD_NAME") or "").strip(),
            "isPrecise": str(row.get("IS_PRECISE") or "").strip() == "1",
        })
    out.sort(key=lambda r: r["symbol"])
    missing: list[str] = []
    if out and all(not r["name"] for r in out):
        missing.append("name")
    return out, missing


# --- 市场宽度：涨跌分布与成交额榜（按市场取，不按标的）------------------------

def _iso_day(value: Any) -> str:
    """``20261215`` / ``2026-12-15`` → ``2026-12-15``；认不出给空串（不猜今天）。"""
    text = re.sub(r"\D", "", str(value or ""))[:8]
    if len(text) < 8:
        return ""
    iso = f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    try:
        datetime.fromisoformat(iso)
    except ValueError:
        return ""
    return iso


def parse_market_breadth(payload: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """涨跌分布（``push2ex/getTopicZDFenBu``）：23 档家数。

    档位是 -11…11 的整数：``11`` 涨停、``-11`` 跌停、``0`` 平盘，其余按 1 个
    百分点分段（``k>0`` 为上涨第 k 档）。来源只给家数不给成分，别拿它算个股。
    """
    if not isinstance(payload, dict):
        raise ValueError("返回不是 JSON 对象")
    if payload.get("rc") not in (0, "0", None):
        raise ValueError(f"来源报错：rc={payload.get('rc')}")
    data = payload.get("data")
    if not isinstance(data, dict):
        raise ValueError("返回缺少 data（接口可能已改版）")
    rows = data.get("fenbu")
    if not isinstance(rows, list):
        raise ValueError("返回缺少 fenbu（接口可能已改版）")
    # 空列表是「当前没有档位数据」（如非交易时段），交给调用方报 empty，
    # 不要和「字段改版」混成同一种错误。
    day = _iso_day(data.get("qdate"))
    out: list[dict[str, Any]] = []
    missing: list[str] = []
    for row in rows:
        if not isinstance(row, dict) or len(row) != 1:
            continue
        raw_bucket, raw_count = next(iter(row.items()))
        try:
            bucket = int(str(raw_bucket).strip())
            count = int(float(raw_count))
        except (TypeError, ValueError):
            continue
        if not -11 <= bucket <= 11 or count < 0:
            continue
        if bucket == 11:
            kind = "limit_up"
        elif bucket == -11:
            kind = "limit_down"
        elif bucket == 0:
            kind = "flat"
        else:
            kind = "up" if bucket > 0 else "down"
        out.append({"asOf": day, "bucket": bucket, "kind": kind, "count": count})
    if not day:
        missing.append("asOf")
    out.sort(key=lambda r: r["bucket"])
    return out, missing


def summarize_breadth(items: list[dict[str, Any]]) -> dict[str, Any]:
    """把 23 档折成一眼能看的几个数。算不出的比率给 ``None``，不填 0。"""
    counts = {int(row.get("bucket", 0)): int(row.get("count", 0)) for row in items}
    up = sum(c for b, c in counts.items() if 0 < b < 11)
    down = sum(c for b, c in counts.items() if -11 < b < 0)
    limit_up = counts.get(11, 0)
    limit_down = counts.get(-11, 0)
    flat = counts.get(0, 0)
    total = up + down + flat + limit_up + limit_down
    return {
        "total": total,
        "up": up + limit_up,
        "down": down + limit_down,
        "flat": flat,
        "limitUp": limit_up,
        "limitDown": limit_down,
        "upShare": round((up + limit_up) / total, 4) if total else None,
    }


def parse_turnover_rank(payload: Any, *,
                        as_of: str = "") -> tuple[list[dict[str, Any]], list[str]]:
    """成交额榜（新浪 ``Market_Center.getHQNodeData``）。

    新浪这个接口**不给交易日期**，只有 ``ticktime``（时分秒）。所以 ``asOf`` 由调用方
    用当天日期传入，并在返回里标 ``dateFromSource=False``——不能假装来源给了日期。
    成交额单位是元（原始值直传，不在这一层换算成「亿」）。
    """
    if not isinstance(payload, list):
        raise ValueError("返回不是列表（接口可能已改版）")
    day = _iso_day(as_of) or datetime.now().strftime("%Y-%m-%d")
    out: list[dict[str, Any]] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        code = str(row.get("code") or "").strip()
        amount = _num(row.get("amount"))
        if not re.fullmatch(r"\d{6}", code) or amount is None:
            continue
        out.append({
            "asOf": day,
            "symbol": code,
            "name": str(row.get("name") or "").strip(),
            "price": _num(row.get("trade")),
            "changePct": _num(row.get("changepercent")),
            "amount": amount,
            "turnoverRate": _num(row.get("turnoverratio")),
            "tickTime": str(row.get("ticktime") or "").strip() or None,
        })
    out.sort(key=lambda r: r["amount"] or 0, reverse=True)
    missing: list[str] = []
    if out and all(r["price"] is None for r in out):
        missing.append("price")
    return out, missing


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

    # -- 板块（按板块取，不走 fetch 的按标的路径） ------------------------------
    async def fetch_sector_directory(self, *, limit: int = 100) -> ResearchFetch:
        """行业目录：实测 40 个行业，一次请求取完。"""
        started = time.perf_counter()
        if not self.enabled:
            return self._sector_failed(
                SECTOR_DIRECTORY_KEY, "disabled",
                "公共研究源默认关闭：到「设置 → 数据能力」开启后再取数", started)
        params = {
            "reportName": _INDUSTRY_REPORT,
            "columns": "BOARD_CODE,BOARD_NAME,LATEST_DATE",
            "pageNumber": 1,
            "pageSize": max(1, min(int(limit), 200)),
            "source": "WEB",
            "client": "WEB",
        }
        return await self._sector_request(
            SECTOR_DIRECTORY_KEY, parse_sector_directory, params, started,
            empty_hint="行业目录返回 0 条：报表可能已改版")

    async def fetch_sector_members(self, board: str, *,
                                   limit: int = 400) -> ResearchFetch:
        """某板块的成分股；``board`` 收 ``BK0896`` 或 ``896``。"""
        started = time.perf_counter()
        code = board_numeric(board)
        if not self.enabled:
            return self._sector_failed(
                board or "", "disabled",
                "公共研究源默认关闭：到「设置 → 数据能力」开启后再取数", started)
        if not code:
            return self._sector_failed(
                board, "bad_request",
                f"板块代码格式应为 BK0896 或 896：{board}", started)
        params = {
            "reportName": _MEMBER_REPORT,
            "columns": "SECURITY_CODE,SECURITY_NAME_ABBR,BOARD_CODE,BOARD_NAME,IS_PRECISE",
            "filter": f'(BOARD_CODE="{code}")',
            "pageNumber": 1,
            "pageSize": max(1, min(int(limit), 500)),
            "sortColumns": "SECURITY_CODE",
            "sortTypes": 1,
            "source": "WEB",
            "client": "WEB",
        }
        return await self._sector_request(
            _board_code(code), parse_sector_members, params, started,
            empty_hint="该板块返回 0 个成分：代码可能已下线，或报表字段已改版")

    async def _sector_request(
        self, key: str, parser: Callable[[Any], tuple[list[dict[str, Any]], list[str]]],
        params: dict[str, Any], started: float, *, empty_hint: str,
    ) -> ResearchFetch:
        try:
            payload = await self._get_json(DATACENTER_URL, params)
        except Exception as exc:  # noqa: BLE001 - 网络/HTTP 失败一律落信封
            error_class, message = classify_error(exc)
            return self._sector_failed(key, error_class, message, started,
                                       url=DATACENTER_URL)
        try:
            items, missing = parser(payload)
        except ValueError as exc:
            error_class, message = classify_error(exc)
            return self._sector_failed(key, error_class, message, started,
                                       url=DATACENTER_URL)
        if not items:
            return self._sector_failed(key, "empty", empty_hint, started,
                                       url=DATACENTER_URL)
        return ResearchFetch(
            capability=SECTOR_CAPABILITY,
            symbol=key,
            status="partial" if missing else "ok",
            items=items,
            missing=missing,
            source=SOURCE_ID,
            url=DATACENTER_URL,
            latency_ms=int((time.perf_counter() - started) * 1000),
            fetched_at=_now(),
        )

    def _sector_failed(self, key: str, error_class: str, message: str,
                       started: float, *, url: str = "") -> ResearchFetch:
        return ResearchFetch(
            capability=SECTOR_CAPABILITY,
            symbol=key,
            status="failed",
            errors=[{"class": error_class, "message": message[:500]}],
            source=SOURCE_ID,
            url=url,
            latency_ms=int((time.perf_counter() - started) * 1000),
            fetched_at=_now(),
        )

    # -- 市场宽度（按市场取，键固定 MARKET） --------------------------------------
    async def fetch_market_breadth(self) -> ResearchFetch:
        """涨跌分布：一次请求拿 23 档家数，快照随盘中变化。"""
        started = time.perf_counter()
        if not self.enabled:
            return self._market_failed(MARKET_BREADTH, "disabled",
                                       "公共研究源默认关闭：到「设置 → 数据能力」开启后再取数",
                                       started)
        # ``ut`` 是公开页面自带的固定参数，不带会返回空
        params = {"ut": "7eea3edcaed734bea9cbfc24409ed989", "dpt": "wz.ztzt"}
        return await self._market_request(
            MARKET_BREADTH, parse_market_breadth, BREADTH_URL, params, started,
            empty_hint="涨跌分布返回 0 档：可能非交易时段，或接口参数已变更")

    async def fetch_turnover_rank(self, *, limit: int = 20) -> ResearchFetch:
        """成交额榜：新浪沪深 A 股节点，按成交额降序取前 N。"""
        started = time.perf_counter()
        if not self.enabled:
            return self._market_failed(MARKET_TURNOVER, "disabled",
                                       "公共研究源默认关闭：到「设置 → 数据能力」开启后再取数",
                                       started)
        params = {
            "page": 1,
            "num": max(1, min(int(limit), 100)),
            "sort": "amount",
            "asc": 0,
            "node": "hs_a",
            "symbol": "",
            "_s_r_a": "page",
        }
        return await self._market_request(
            MARKET_TURNOVER,
            lambda payload: parse_turnover_rank(
                payload, as_of=datetime.now().strftime("%Y-%m-%d")),
            TURNOVER_URL, params, started,
            empty_hint="成交额榜返回 0 条：可能非交易时段，或接口已改版")

    async def _market_request(
        self, capability: str, parser: Callable[[Any], tuple[list[dict[str, Any]], list[str]]],
        url: str, params: dict[str, Any], started: float, *, empty_hint: str,
    ) -> ResearchFetch:
        try:
            payload = await self._get_json(url, params)
        except Exception as exc:  # noqa: BLE001 - 网络/HTTP 失败一律落信封
            error_class, message = classify_error(exc)
            return self._market_failed(capability, error_class, message, started, url=url)
        try:
            items, missing = parser(payload)
        except ValueError as exc:
            error_class, message = classify_error(exc)
            return self._market_failed(capability, error_class, message, started, url=url)
        if not items:
            return self._market_failed(capability, "empty", empty_hint, started, url=url)
        return ResearchFetch(
            capability=capability,
            symbol=MARKET_KEY,
            status="partial" if missing else "ok",
            items=items,
            missing=missing,
            source=SOURCE_ID,
            url=url,
            latency_ms=int((time.perf_counter() - started) * 1000),
            fetched_at=_now(),
        )

    def _market_failed(self, capability: str, error_class: str, message: str,
                       started: float, *, url: str = "") -> ResearchFetch:
        return ResearchFetch(
            capability=capability,
            symbol=MARKET_KEY,
            status="failed",
            errors=[{"class": error_class, "message": message[:500]}],
            source=SOURCE_ID,
            url=url,
            latency_ms=int((time.perf_counter() - started) * 1000),
            fetched_at=_now(),
        )
