"""kkdate 能力探测（PB-01 ~ PB-12）。

探测的目的是让“本机到底有什么数据”变成事实而不是猜测：不读文档、不看版本号，
用最小样本真打一遍，再把结果分类成六种可行动的状态（见 ``classify_exception``）。

约束（KKQ-IMP-DATA-001 7.2）：
- 只读：不登录、不下单、不订阅，失败不重试成风暴；
- 小样本：单票 + ``count=5``，目录只取 5 条；
- 总预算 8 秒；网关未启动时健康检查一失败就短路，不再逐项撞 12 次超时；
- 并发 2、相邻请求间隔 300ms，避免把本机网关打满。
"""
from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from .registry import (
    STATUS_ABSENT,
    STATUS_AUTH,
    STATUS_DEGRADED,
    STATUS_EMPTY,
    STATUS_ERROR,
    STATUS_OK,
    STATUS_THROTTLED,
    STATUS_TIMEOUT,
    STATUS_UNKNOWN,
    STATUS_UNSUPPORTED,
)

__all__ = ["ProbeResult", "probe_kkdate", "probe_fqgate", "probe_market_gateway",
           "probe_public_research", "probe_kkdate_research",
           "classify_exception", "PROBE_CASES", "PUBLIC_PROBE_CASES",
           "KKDATE_RESEARCH_PROBE_CASES"]

_SPACING_SECS = 0.3
_DEFAULT_BUDGET_SECS = 8.0
_HTTP_HINT = "kkdate"


@dataclass
class ProbeResult:
    case: str
    capability: str | None
    provider: str
    status: str
    latency_ms: int = 0
    error_class: str = ""
    error_msg: str = ""
    detail: str = ""
    retryable: bool | None = None

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "case": self.case,
            "capability": self.capability,
            "provider": self.provider,
            "status": self.status,
            "latencyMs": self.latency_ms,
            "errorClass": self.error_class,
            "errorMessage": self.error_msg,
            "detail": self.detail,
        }
        if self.retryable is not None:
            out["retryable"] = self.retryable
        return out


class ProbeEmpty(RuntimeError):
    """接口成功但样本为空：先按“可能非交易时段/无除权”处理，不直接判不支持。"""


def classify_exception(exc: BaseException) -> tuple[str, str]:
    """异常 → (能力状态, error_class)。顺序即优先级，别随意调整。

    判定依据是 ``clients/kkdate.py`` 的包装文案（它把 httpx 的异常统一转成
    ``KKDateUnavailable``），外加网关/业务错误的常见中文措辞。
    """
    if isinstance(exc, ProbeEmpty):
        return STATUS_EMPTY, "empty"
    if isinstance(exc, (ValueError, TypeError)):
        # 探测参数与契约不符，是代码 bug，不是网关能力问题
        return STATUS_ERROR, "bad_request"

    text = str(exc or "")
    lower = text.lower()

    if any(k in text for k in ("不可达", "未安装", "未启动", "拒绝连接")):
        return STATUS_ABSENT, "connect_refused"
    if any(k in text for k in ("未响应", "超时")) or "timeout" in lower:
        return STATUS_TIMEOUT, "timeout"
    # 限流/额度耗尽必须与普通异常分开：日限（retryable=false）不是故障，
    # 但也不能报成绿色可用；短时限频可退避重试。
    if any(k in text for k in ("限频", "限流", "额度耗尽", "配额耗尽", "429",
                               "4001", "throttl", "rate limit")) \
            or "too many requests" in lower:
        return STATUS_THROTTLED, "throttled"
    if any(k in text for k in ("401", "403", "未登录", "登录", "到期", "过期",
                               "鉴权", "权限", "授权")) or "auth" in lower:
        return STATUS_AUTH, "auth"
    # 「暂不提供该能力」是 kkdate 客户端自己的措辞（见 clients/kkdate.py），
    # 不能说成"不支持"就漏判成 error ——2.0.5 真机上三项能力就被误标成红「异常」。
    if any(k in text for k in ("404", "405", "不支持", "不提供", "未接入", "未实现")) \
            or "not supported" in lower or "unsupported" in lower:
        return STATUS_UNSUPPORTED, "unsupported"
    if any(k in text for k in ("400", "参数", "请求内容不完整", "缺少")):
        return STATUS_ERROR, "bad_request"
    if "degraded" in lower or "降级" in text:
        return STATUS_DEGRADED, "degraded"
    return STATUS_ERROR, "error"


def _throttle_retryable(text: str) -> bool:
    """日限/额度耗尽不可当日重试；其余 4001/429 视为短时限频可退避。"""
    lower = text.lower()
    if any(k in text for k in ("日限", "每日", "每天", "额度耗尽", "配额耗尽", "明天", "次日")) \
            or any(k in lower for k in ("daily", "per day", "per-day", "retryable=false")):
        return False
    return True


# --- 响应解析（只做探测需要的最小判断，不复刻业务层的完整归一化） -------------

def _payload(data: Any) -> Any:
    if isinstance(data, dict) and "data" in data and "code" in data:
        code = data.get("code")
        if code not in (0, None, "0"):
            raise RuntimeError(f"kkdate 业务失败 code={code}：{data.get('message', '')}")
        return data.get("data")
    return data


def _records(data: Any) -> list[dict[str, Any]]:
    payload = _payload(data)
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if not isinstance(payload, dict):
        return []
    records = payload.get("records")
    if isinstance(records, list):
        out: list[dict[str, Any]] = []
        for segment in records:
            if isinstance(segment, list):
                out.extend(r for r in segment if isinstance(r, dict))
            elif isinstance(segment, dict):
                out.append(segment)
        return out
    for key in ("rows", "items", "data", "klines", "result"):
        value = payload.get(key)
        if isinstance(value, list):
            return [r for r in value if isinstance(r, dict)]
    return []


def _cell(row: dict[str, Any], key: str) -> Any:
    node = row.get(key)
    if isinstance(node, dict):
        return node.get("value")
    return node


def _has_payload(data: Any) -> bool:
    payload = _payload(data)
    if payload is None:
        return False
    if isinstance(payload, (list, dict, str)):
        return len(payload) > 0
    return True


# --- 单个探测用例 -------------------------------------------------------------

async def _pb01_health(client: Any) -> str:
    data = await client.health()
    if not isinstance(data, dict) or not data:
        raise ProbeEmpty("health 返回为空")
    connected = data.get("connected")
    if connected is None:
        connected = data.get("quotes_connected")
    return "网关存活" + ("" if connected is None else f"，行情连接={connected}")


async def _pb02_quote(client: Any) -> str:
    data = await client.quote(["USHA600519", "USHA600000"])
    rows = _records(data)
    if not rows:
        raise ProbeEmpty("快照无记录")
    prices = []
    for row in rows:
        try:
            prices.append(float(_cell(row, "10") or 0))
        except (TypeError, ValueError):
            continue
    if not any(p > 0 for p in prices):
        raise ProbeEmpty("快照无有效最新价（可能非交易时段）")
    return f"{len(rows)} 条快照"


async def _pb03_mixed_market(client: Any) -> str:
    """沪+深混批：kkdate 支持同一批查询，返回行数即可。"""
    data = await client.quote(["USHA600519", "USZA000001"])
    rows = _records(data)
    if len(rows) < 2:
        raise ProbeEmpty(f"混市场批量只返回 {len(rows)} 条")
    return f"混市场批量返回 {len(rows)} 条（kkdate 支持混批）"


async def _pb04_klines_daily(client: Any) -> str:
    rows = await client.klines("USHA", "600519", count=5, interval="day")
    if not rows:
        raise ProbeEmpty("日线无记录")
    need = {"open", "high", "low", "close"}
    if not need <= set(rows[0].keys()):
        raise RuntimeError(f"日线字段缺失：{sorted(rows[0].keys())}")
    return f"{len(rows)} 根日线"


async def _pb05_klines_minute(client: Any) -> str:
    rows = await client.klines("USHA", "600519", count=5, interval="1")
    if not rows:
        raise ProbeEmpty("分钟线无记录")
    return f"{len(rows)} 根分钟线"


async def _pb06_depth(client: Any) -> str:
    data = await client.depth(["USHA600519"])
    if not _has_payload(data):
        raise ProbeEmpty("盘口无数据")
    return "五档盘口有返回"


async def _pb07_tick(client: Any) -> str:
    data = await client.tick("USHA", "600519")
    rows = _records(data)
    if not rows:
        raise ProbeEmpty("逐笔无记录（可能非交易时段）")
    return f"{len(rows)} 条逐笔"


async def _pb08_corporate_action(client: Any) -> str:
    data = await client.corporate_action("USHA", "600519")
    # 无除权是正常业务结果，空列表也算能力可用
    return "除权除息有返回" if _has_payload(data) else "除权除息返回空（按无除权处理）"


async def _pb09_intraday(client: Any) -> str:
    data = await client.intraday("USHA", "600519")
    rows = _records(data)
    if not rows:
        raise ProbeEmpty("分时无数据（最近交易日也没有 1 分钟线）")
    payload = _payload(data)
    trade_date = str((payload or {}).get("trade_date") or "") \
        if isinstance(payload, dict) else ""
    return f"{trade_date or '最近交易日'} 分时 {len(rows)} 点"


async def _pb10_calendar(client: Any) -> str:
    """交易日历。先问网关日历端点，没有就按上证指数日线反推（指数不停牌，日期序列即交易日）。

    反推要标注出来：它证明「哪天开市」，但不能证明「哪天休市」——指数自己缺一天和休市
    分不开。能力矩阵据此不再把日历记成「该来源不支持」，而是记成「可用（反推）」。
    """
    end = datetime.now()
    start = end - timedelta(days=7)
    failure: Exception | None = None
    try:
        data = await client.trading_days(start.strftime("%Y%m%d"), end.strftime("%Y%m%d"))
        rows = _records(data)
        if rows:
            return f"近 7 天 {len(rows)} 个交易日"
        failure = ProbeEmpty("交易日历为空")
    except Exception as exc:  # noqa: BLE001 —— 端点不存在也走反推，不直接判失败
        failure = exc

    if hasattr(client, "klines"):
        try:
            bars = await client.klines(
                "SH", "000001",
                start_date=start.date().isoformat(), end_date=end.date().isoformat(),
                interval="day", adjust="none")
        except Exception:  # noqa: BLE001 —— 反推也失败就报原始原因，别拿第二条错盖住第一条
            bars = []
        days = {str((row or {}).get("date") or "")[:10] for row in bars or []
                if isinstance(row, dict)}
        days = {day for day in days if len(day) == 10}
        if days:
            return f"近 7 天 {len(days)} 个交易日（按上证指数日线反推）"

    if isinstance(failure, ProbeEmpty):
        raise failure
    raise failure if failure is not None else ProbeEmpty("交易日历为空")


async def _pb11_catalog(client: Any) -> str:
    data = await client.stock_cn(5, 0)
    rows = _records(data)
    if not rows:
        raise ProbeEmpty("证券目录为空")
    for row in rows:
        raw = str(_cell(row, "5") or "")
        if len(raw) >= 10 and raw[:4].isalpha() and raw[4:].isdigit():
            return f"目录返回 {len(rows)} 条"
    raise RuntimeError("目录字段无法解析出 市场码+代码")


async def _pb12_trading_status(client: Any) -> str:
    data = await client.trading_status("USHA", "600519")
    if not _has_payload(data):
        raise ProbeEmpty("交易状态为空")
    return "交易状态有返回"


CaseFn = Callable[[Any], Awaitable[str]]

# (用例号, 能力 ID, 单例预算秒, 执行函数)
PROBE_CASES: tuple[tuple[str, str | None, float, CaseFn], ...] = (
    ("PB-01", None, 1.0, _pb01_health),
    ("PB-02", "quote.snapshot", 2.0, _pb02_quote),
    ("PB-03", None, 2.0, _pb03_mixed_market),
    ("PB-04", "bar.daily", 3.0, _pb04_klines_daily),
    ("PB-05", "bar.minute", 3.0, _pb05_klines_minute),
    ("PB-06", "depth.l5", 3.0, _pb06_depth),
    ("PB-07", "tick.trade", 5.0, _pb07_tick),
    ("PB-08", "corporate.action", 3.0, _pb08_corporate_action),
    ("PB-09", "intraday.1m", 5.0, _pb09_intraday),
    ("PB-10", "calendar.trading", 2.0, _pb10_calendar),
    ("PB-11", "universe.cn", 3.0, _pb11_catalog),
    ("PB-12", None, 2.0, _pb12_trading_status),
)


async def _run_case(client: Any, case: tuple[str, str | None, float, CaseFn],
                    timeout: float, provider: str = "kkdate") -> ProbeResult:
    case_id, capability, _, fn = case
    started = time.perf_counter()
    try:
        detail = await asyncio.wait_for(fn(client), timeout=max(0.1, timeout))
        return ProbeResult(case=case_id, capability=capability, provider=provider,
                           status=STATUS_OK,
                           latency_ms=int((time.perf_counter() - started) * 1000),
                           detail=detail)
    except TimeoutError:
        return ProbeResult(case=case_id, capability=capability, provider=provider,
                           status=STATUS_TIMEOUT,
                           latency_ms=int((time.perf_counter() - started) * 1000),
                           error_class="timeout",
                           error_msg=f"超过 {timeout:.1f}s 预算")
    except Exception as exc:  # noqa: BLE001 - 单例失败不影响其余用例
        status, err = classify_exception(exc)
        retryable = _throttle_retryable(str(exc)) if status == STATUS_THROTTLED else None
        return ProbeResult(case=case_id, capability=capability, provider=provider,
                           status=status,
                           latency_ms=int((time.perf_counter() - started) * 1000),
                           error_class=err,
                           error_msg=str(exc)[:500],
                           retryable=retryable)


async def probe_market_gateway(client: Any, *,
                               budget_secs: float = _DEFAULT_BUDGET_SECS,
                               provider: str = "kkdate") -> list[ProbeResult]:
    """探测行情网关的 12 项能力，返回按用例顺序排列的结果。

    ``client`` 只要求有 ``health/quote/klines/depth/tick/corporate_action/
    intraday/trading_days/stock_cn/trading_status`` 这些异步方法——单测直接传
    stub，不需要真网关。
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(1.0, float(budget_secs))
    results: list[ProbeResult] = []

    # 健康检查先单独跑：网关没起来时它会在 0.5s 内拒绝，剩余 11 项直接短路，
    # 否则一轮探测要付 11 次 connect 超时（本机防火墙对未监听端口丢 SYN）。
    # 卡死（未响应）同样短路：健康检查都超时，后面各项只会把总预算烧光，
    # 留下一屏「unknown / timeout 混排」，用户看不出到底哪里坏了。
    health_case = PROBE_CASES[0]
    health = await _run_case(client, health_case, min(1.0, deadline - loop.time()))
    results.append(health)

    if health.status in (STATUS_ABSENT, STATUS_TIMEOUT):
        note = ("网关未响应（健康检查超时），本次未逐项探测（检查 kkdate 是否卡住）"
                if health.status == STATUS_TIMEOUT
                else "网关未就绪，本次未逐项探测（启动 kkdate 后重试）")
        for case in PROBE_CASES[1:]:
            results.append(ProbeResult(
                case=case[0], capability=case[1], provider=provider,
                status=health.status, error_class=health.error_class,
                error_msg=note,
            ))
        return results

    sem = asyncio.Semaphore(2)
    gate_lock = asyncio.Lock()
    next_start = [0.0]

    async def run(case: tuple[str, str | None, float, CaseFn]) -> ProbeResult:
        case_id, capability, budget, _ = case
        remaining = deadline - loop.time()
        if remaining <= 0.2:
            return ProbeResult(case=case_id, capability=capability,
                               provider=provider, status=STATUS_UNKNOWN,
                               error_class="budget_exhausted",
                               error_msg="本次探测总预算耗尽，未执行")
        async with sem:
            async with gate_lock:
                now = loop.time()
                wait = max(0.0, next_start[0] - now)
                next_start[0] = max(now, next_start[0]) + _SPACING_SECS
            if wait:
                await asyncio.sleep(wait)
            remaining = deadline - loop.time()
            if remaining <= 0.1:
                return ProbeResult(case=case_id, capability=capability,
                                   provider=provider, status=STATUS_UNKNOWN,
                                   error_class="budget_exhausted",
                                   error_msg="本次探测总预算耗尽，未执行")
            return await _run_case(client, case, min(budget, remaining))

    tail = await asyncio.gather(*(run(c) for c in PROBE_CASES[1:]))
    results.extend(tail)
    return results


# 兼容旧导入名：语义已是 kkdate 行情网关
probe_kkdate = probe_market_gateway
probe_fqgate = probe_kkdate


# --- 公共研究源探测（PB-13 ~ PB-18） -----------------------------------------
# 与行情探测分开：不同域名、不同预算（单请求就可能 2–3 秒），且只在用户
# 打开了「公共研究源」开关后才跑——关着的时候一次请求都不该发。

async def _public_fetch(client: Any, capability: str) -> tuple[Any, str]:
    fetch = await client.fetch(capability, "600519", limit=3)
    status = str(getattr(fetch, "status", "failed"))
    if status == "failed":
        error = (getattr(fetch, "errors", None) or [{}])[0]
        message = str(error.get("message") or "公共源取数失败")
        if str(error.get("class") or "") == "empty":
            raise ProbeEmpty(message)
        raise RuntimeError(message)
    return fetch, status


async def _pb13_financials(client: Any) -> str:
    fetch, status = await _public_fetch(client, "fundamental.report")
    first = (fetch.items or [{}])[0]
    period = str(first.get("reportPeriod") or "?")
    return f"{len(fetch.items)} 期财报（最新 {period}{'·部分字段缺失' if status == 'partial' else ''}）"


async def _pb14_estimates(client: Any) -> str:
    fetch, status = await _public_fetch(client, "estimate.consensus")
    item = (fetch.items or [{}])[0]
    years = len(item.get("epsForecast") or [])
    return f"评级 {item.get('ratings', {}).get('orgs') or '?'} 家、{years} 年 EPS" \
           + ("（部分字段缺失）" if status == "partial" else "")


async def _pb15_pe_history(client: Any) -> str:
    fetch, _ = await _public_fetch(client, "valuation.history")
    latest = (fetch.items or [{}])[0]
    return f"{len(fetch.items)} 个交易日估值（最新 {latest.get('asOf') or '?'}）"


async def _pb16_announcements(client: Any) -> str:
    fetch, _ = await _public_fetch(client, "news.announcement")
    latest = (fetch.items or [{}])[0]
    return f"{len(fetch.items)} 条公告（最近 {str(latest.get('asOf') or '?')[:10]}）"


def _sector_or_raise(fetch: Any) -> Any:
    """板块接口的空/失败信封转成异常，口径与 ``_public_fetch`` 一致。"""
    if str(getattr(fetch, "status", "failed")) == "failed":
        error = (getattr(fetch, "errors", None) or [{}])[0]
        message = str(error.get("message") or "公共源取数失败")
        if str(error.get("class") or "") == "empty":
            raise ProbeEmpty(message)
        raise RuntimeError(message)
    return fetch


# 探测固定用一个长期存在的行业板块做样本：白酒（实测 41 只）。探测要的是
# 「这条链路通不通」，不依赖当天的目录结果，避免目录挂了把成分也判成不明。
_PB_SECTOR_BOARD = "BK0896"


async def _pb17_sector_directory(client: Any) -> str:
    fetch = _sector_or_raise(await client.fetch_sector_directory(limit=100))
    first = (fetch.items or [{}])[0]
    return f"{len(fetch.items)} 个行业板块（如 {first.get('name') or first.get('code') or '?'}）"


async def _pb18_sector_members(client: Any) -> str:
    fetch = _sector_or_raise(
        await client.fetch_sector_members(_PB_SECTOR_BOARD, limit=400))
    precise = sum(1 for item in fetch.items if item.get("isPrecise"))
    return f"{len(fetch.items)} 只成分、其中精确 {precise} 只（{_PB_SECTOR_BOARD}）"


PUBLIC_PROBE_CASES: tuple[tuple[str, str | None, float, CaseFn], ...] = (
    ("PB-13", "fundamental.report", 10.0, _pb13_financials),
    ("PB-14", "estimate.consensus", 10.0, _pb14_estimates),
    ("PB-15", "valuation.history", 10.0, _pb15_pe_history),
    ("PB-16", "news.announcement", 10.0, _pb16_announcements),
    ("PB-17", "sector.member", 10.0, _pb17_sector_directory),
    ("PB-18", "sector.member", 10.0, _pb18_sector_members),
)


async def probe_public_research(client: Any, *,
                                budget_secs: float = 20.0) -> list[ProbeResult]:
    """探测公共研究源（PB-13~18：四类按标的 + 板块目录/成分）。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(2.0, float(budget_secs))

    async def run(case: tuple[str, str | None, float, CaseFn]) -> ProbeResult:
        case_id, capability, budget, _ = case
        remaining = deadline - loop.time()
        if remaining <= 0.2:
            return ProbeResult(case=case_id, capability=capability,
                               provider="public_research",
                               status=STATUS_UNKNOWN,
                               error_class="budget_exhausted",
                               error_msg="本次探测总预算耗尽，未执行")
        return await _run_case(client, case, min(budget, remaining),
                               provider="public_research")

    # 公共源在不同域名：并发 2 足够，且避免一次性四发被限流
    sem = asyncio.Semaphore(2)

    async def guarded(case: tuple[str, str | None, float, CaseFn]) -> ProbeResult:
        async with sem:
            return await run(case)

    return list(await asyncio.gather(*(guarded(c) for c in PUBLIC_PROBE_CASES)))


# --- kkdate 研究数据能力探测（PB-19 ~ PB-21，经 kkdate /v1/capabilities）-----
# kkquant 不直连 Fuyao、不保存 Key：只检查 kkdate 当前已注册的数据集 provider。
# 默认关闭的 Fuyao 数据源不会被注册，因此这里必须报「不支持/未启用」而不是可用。

async def _kkdate_dataset_providers(client: Any) -> set[str]:
    caps = await client.capabilities()
    if not isinstance(caps, dict):
        raise RuntimeError("kkdate 能力清单返回结构异常")
    declared_datasets = {
        str(row.get("dataset_id") or "")
        for row in (caps.get("datasets") or [])
        if isinstance(row, dict)
    }
    providers: set[str] = set()
    for row in caps.get("capabilities") or []:
        if not isinstance(row, dict) or row.get("capability") != "dataset":
            continue
        for item in row.get("providers") or []:
            if isinstance(item, dict) and item.get("code"):
                providers.add(str(item["code"]))
    # 既要在数据集中声明，也要有 provider 真实注册（默认关闭的源不会注册）。
    match = {
        "valuation_snapshot": "fuyao_valuation",
        "index_catalog": "fuyao_index",
        "index_constituents": "fuyao_index",
        "financial_statement": "fuyao_financial",
        "financial_indicator": "fuyao_financial",
    }
    return {
        code for dataset_id, code in match.items()
        if dataset_id in declared_datasets and code in providers
    }


async def _pb19_valuation(client: Any) -> str:
    providers = await _kkdate_dataset_providers(client)
    if "fuyao_valuation" not in providers:
        raise RuntimeError("kkdate 未注册 fuyao_valuation（扶摇估值数据源未启用或该版本不支持）")
    return "kkdate 已注册 fuyao_valuation：估值快照（PE/PB/PS/PCF），非历史序列"


async def _pb20_index_members(client: Any) -> str:
    providers = await _kkdate_dataset_providers(client)
    if "fuyao_index" not in providers:
        raise RuntimeError("kkdate 未注册 fuyao_index（同花顺指数目录/成分未启用或该版本不支持）")
    return "kkdate 已注册 fuyao_index：同花顺指数目录与成分"


async def _pb21_financials(client: Any) -> str:
    providers = await _kkdate_dataset_providers(client)
    if "fuyao_financial" not in providers:
        raise RuntimeError("kkdate 未注册 fuyao_financial（扶摇财务报表/指标未启用或该版本不支持）")
    return "kkdate 已注册 fuyao_financial：财务报表与指标"


KKDATE_RESEARCH_PROBE_CASES: tuple[tuple[str, str | None, float, CaseFn], ...] = (
    ("PB-19", "valuation.history", 2.0, _pb19_valuation),
    ("PB-20", "sector.member", 2.0, _pb20_index_members),
    ("PB-21", "fundamental.report", 2.0, _pb21_financials),
)


async def probe_kkdate_research(client: Any, *,
                                budget_secs: float = 5.0) -> list[ProbeResult]:
    """探测 kkdate 经手的研究类（Fuyao）数据源，状态落在 ``kkdate_research``。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + max(1.0, float(budget_secs))
    results: list[ProbeResult] = []
    for case in KKDATE_RESEARCH_PROBE_CASES:
        remaining = deadline - loop.time()
        if remaining <= 0.2:
            results.append(ProbeResult(
                case=case[0], capability=case[1], provider="kkdate_research",
                status=STATUS_UNKNOWN, error_class="budget_exhausted",
                error_msg="本次探测总预算耗尽，未执行"))
            continue
        results.append(await _run_case(
            client, case, min(case[2], remaining), provider="kkdate_research"))
    return results

