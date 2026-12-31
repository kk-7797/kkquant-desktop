"""数据能力层路由（批次 C2 第三刀：从 ``api/app.py`` 抽出）。

范围：能力矩阵 / 探测 / 本地仓覆盖 / 日线预暖 / 质量事件 / 派生 / 文件导入。
全部为本机读取或显式探测，不出网；「数据层未就绪」统一返回 503 + 机器码，
不因单点失败让整页 500。

闭包解法与前两刀一致：``app.state`` 走 ``request.app``，``_state`` 延迟委托，
``_recent_quality_events`` 因仍被回测/门禁使用，保留在 ``api.app``。
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ...clients import MarketUnavailable
from ...clients.public_research import (
    BREADTH_NOTE,
    MARKET_BREADTH,
    MARKET_KEY,
    MARKET_TURNOVER,
    SECTOR_CAPABILITY,
    SECTOR_DIRECTORY_KEY,
    TURNOVER_NOTE,
    summarize_breadth,
)
from ...clients.public_research import CAPABILITIES as PUBLIC_CAPABILITIES
from ...data import (
    DataRegistry,
    DataStore,
    probe_kkdate,
    probe_kkdate_research,
    probe_public_research,
)
from ...data.adjust import check_forward_consistency
from ...data.calendar import calendar_view, sync_calendar
from ...data.derive import (
    LIMIT_RULE_VERSION,
    SecurityProfile,
    derive_adj_factors,
    derive_limit_pool,
    derive_profile,
)
from ...data.importer import FileImporter, FileImportError, supported_import_capabilities
from ...data.registry import CAPABILITY_SCHEMA_VERSION, PROBE_REUSE_SECS
from ...data.store import canonical_symbol
from ..schemas_data import DataDeriveReq, DataImportReq, DataProbeReq, DataSyncReq

router = APIRouter()
logger = logging.getLogger(__name__)


def _state(app, key):
    """延迟委托 ``api.app._state``：状态对象的创建与生命周期只留在 create_app。"""
    from ..app import _state as impl

    return impl(app, key)


def _kkdate_or_none(app):
    """读 kkdate 客户端；兼容只注入了历史键 ``app.state.fqgate`` 的读取点。"""
    client = getattr(app.state, "kkdate", None)
    return client if client is not None else getattr(app.state, "fqgate", None)


def _split_symbol(symbol: str):
    """延迟委托 ``api.app._split_symbol``：纯函数，但定义在 app 模块较后位置，避免导入期循环。"""
    from ..app import _split_symbol as impl

    return impl(symbol)


def _data_gate_on(app):
    """延迟委托 ``api.app._data_gate_on``：门禁开关读 settings，实现只留一处。"""
    from ..app import _data_gate_on as impl

    return impl(app)


# --- P0 数据能力层：能力矩阵与探测 --------------------------------------
# 只读面板 + 显式探测。探测本身有副作用（会打本机网关），所以只有用户点
# 「重新探测」或页面带 refresh=1 才触发；启动时的那次在 lifespan 后台跑。
def _data_registry_or_503(app) -> DataRegistry:
    registry = getattr(app.state, "data_registry", None)
    if registry is None:
        raise HTTPException(503, detail={
            "code": "DATA_LAYER_NOT_READY",
            "message": "数据能力层未初始化：引擎还没完成启动，稍后重试",
        })
    return registry


def _canonical_provider(provider_id: str) -> str:
    """历史键 ``fqgate`` 映射为 ``kkdate``（读侧兼容）。"""
    key = str(provider_id or "").strip()
    return "kkdate" if key == "fqgate" else key


def _public_sources_on(app) -> bool:
    registry = getattr(app.state, "data_registry", None)
    return bool(getattr(registry, "public_sources", False))


async def _run_data_probe(app, provider_ids: list[str],
                          *, allow_reuse: bool) -> dict[str, Any]:
    """跑一轮探测并落库；同一时刻只允许一轮（锁在 lifespan 里建）。

    ``allow_reuse`` 只给页面自动刷新用（10 秒内复用），用户手动点按钮时
    必须重新探测——否则刚启动 kkdate 的人 10 秒内点两次会以为没生效。
    """
    registry = _data_registry_or_503(app)
    provider = _canonical_provider(provider_ids[0] if provider_ids else "kkdate")
    if provider == "public_research" and not _public_sources_on(app):
        raise HTTPException(409, detail={
            "code": "PUBLIC_SOURCES_DISABLED",
            "message": ("公共研究源默认关闭：先到「设置 → 数据能力」打开开关，"
                        "并确认来源使用限制（仅本机自用，不得再分发）"),
        })
    lock = getattr(app.state, "data_probe_lock", None)
    if lock is None:
        lock = asyncio.Lock()
        app.state.data_probe_lock = lock
    async with lock:
        if allow_reuse:
            cached = registry.recent_run(provider, within_secs=PROBE_REUSE_SECS)
            if cached is not None:
                return cached
        if provider == "kkdate_research":
            results = await probe_kkdate_research(_state(app, "kkdate"))
        elif provider == "public_research":
            client = getattr(app.state, "public_research", None)
            if client is None:
                raise HTTPException(503, detail={
                    "code": "DATA_LAYER_NOT_READY",
                    "message": "公共研究源客户端未初始化：引擎还没完成启动",
                })
            results = await probe_public_research(client)
        else:
            results = await probe_kkdate(_state(app, "kkdate"))
        return registry.save_results(provider, results)


@router.get("/api/data/capabilities")
async def data_capabilities(request: Request, refresh: bool = False) -> dict[str, Any]:
    registry = _data_registry_or_503(request.app)
    probe: dict[str, Any] | None = None
    public_probe: dict[str, Any] | None = None
    error = ""
    if refresh:
        try:
            probe = await _run_data_probe(request.app, ["kkdate"], allow_reuse=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 面板不能因探测失败整页 500
            error = str(exc)
            logger.warning("数据能力探测失败：%s", exc)
        try:
            await _run_data_probe(request.app, ["kkdate_research"], allow_reuse=True)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - 研究源探测失败不影响行情面板
            logger.warning("kkdate 研究数据探测失败：%s", exc)
        if _public_sources_on(request.app):
            try:
                public_probe = await _run_data_probe(
                    request.app, ["public_research"], allow_reuse=True)
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 公共源失败不影响行情面板
                logger.warning("公共研究源探测失败：%s", exc)
    return {
        "ok": True,
        "schemaVersion": CAPABILITY_SCHEMA_VERSION,
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "summary": registry.summary(),
        "capabilities": registry.matrix(),
        "providers": registry.providers_snapshot(),
        "runs": registry.run_history(limit=10),
        "lastProbe": probe,
        "publicProbe": public_probe,
        "publicSourcesEnabled": _public_sources_on(request.app),
        "probeError": error,
        "gateEnabled": _data_gate_on(request.app),
    }


@router.post("/api/data/probe")
async def data_probe(request: Request, req: DataProbeReq) -> dict[str, Any]:
    requested = [_canonical_provider(p) for p in req.providers if p and p.strip()] or ["kkdate"]
    unknown = [p for p in requested
               if p not in {"kkdate", "kkdate_research", "public_research"}]
    if unknown:
        raise HTTPException(422, detail={
            "code": "PROVIDER_NOT_PROBEABLE",
            "message": f"暂不支持探测这些来源：{', '.join(unknown)}",
            "detail": {"supported": ["kkdate", "kkdate_research", "public_research"],
                       "requested": requested},
        })
    registry = _data_registry_or_503(request.app)
    run = await _run_data_probe(request.app, requested[:1], allow_reuse=False)
    return {
        "ok": True,
        "schemaVersion": CAPABILITY_SCHEMA_VERSION,
        "generatedAt": datetime.now().isoformat(timespec="seconds"),
        "run": run,
        "summary": registry.summary(),
        "capabilities": registry.matrix(),
        "providers": registry.providers_snapshot(),
        "publicSourcesEnabled": _public_sources_on(request.app),
        "gateEnabled": _data_gate_on(request.app),
    }

@router.get("/api/data/providers")
async def data_providers(request: Request) -> dict[str, Any]:
    registry = _data_registry_or_503(request.app)
    return {
        "ok": True,
        "providers": registry.providers_snapshot(),
        "runs": registry.run_history(limit=10),
    }


def _data_store_or_503(app) -> DataStore:
    store = getattr(app.state, "data_store", None)
    if store is None:
        raise HTTPException(503, detail={
            "code": "DATA_LAYER_NOT_READY",
            "message": "本地数据仓未初始化：引擎还没完成启动，稍后重试",
        })
    return store


# --- P4 公共研究源：按需抓取 --------------------------------------------------
def _research_client_or_503(app):
    client = getattr(app.state, "public_research", None)
    if client is None:
        raise HTTPException(503, detail={
            "code": "DATA_LAYER_NOT_READY",
            "message": "公共研究源客户端未初始化：引擎还没完成启动，稍后重试",
        })
    return client


def _public_sources_required(app) -> None:
    if not _public_sources_on(app):
        raise HTTPException(409, detail={
            "code": "PUBLIC_SOURCES_DISABLED",
            "message": ("公共研究源默认关闭：先到「设置 → 数据能力」打开开关，"
                        "并确认来源使用限制（仅本机自用，不得再分发）"),
        })


@router.get("/api/data/calendar")
async def data_calendar(request: Request, start: str | None = None,
                        end: str | None = None, refresh: int = 0) -> dict[str, Any]:
    """交易日历快照：默认只读本地；``refresh=1`` 才向网关拉一次并落库。

    缺快照不是故障：``days`` 为空、``snapshot.days=0``，界面据此提示去同步一次。
    """
    store = _data_store_or_503(request.app)
    sync: dict[str, Any] | None = None
    if refresh:
        sync = await sync_calendar(store, _kkdate_or_none(request.app),
                                   start=start, end=end)
    return {"ok": True, "sync": sync, **calendar_view(store, start=start, end=end)}


_MARKET_NOTE = ("市场宽度只用于展示：涨跌分布来自东财 push2ex（家数、无成分），"
                "成交额榜来自新浪 hs_a 节点（单位元、来源不给日期）。两家口径不可拼接，"
                "也不进策略数据线——策略读不到这两条")


@router.get("/api/data/market/breadth")
async def market_breadth(request: Request, refresh: bool = False) -> dict[str, Any]:
    """涨跌分布（23 档家数）。默认读本地快照，``refresh=1`` 才出网。"""
    _public_sources_required(request.app)
    store = _data_store_or_503(request.app)
    if not refresh:
        cached = store.research_payload(MARKET_BREADTH, MARKET_KEY)
        if cached:
            payload = dict(cached["payload"])
            items = list(payload.get("items") or [])
            return {
                "ok": True, "cached": True, "capability": MARKET_BREADTH,
                "asOf": payload.get("asOf") or cached["asOf"],
                "items": items,
                "summary": payload.get("summary") or summarize_breadth(items),
                "source": cached["source"], "fetchedAt": cached["fetchedAt"],
                "note": BREADTH_NOTE,
            }
    client = _research_client_or_503(request.app)
    fetch = await client.fetch_market_breadth()
    written = 0
    as_of = str(fetch.items[0].get("asOf") or "") if fetch.items else ""
    if fetch.status != "failed" and fetch.items:
        written = store.upsert_research_payload(
            MARKET_BREADTH, MARKET_KEY,
            {"items": fetch.items, "summary": summarize_breadth(fetch.items),
             "asOf": as_of or None},
            source=fetch.source, as_of=as_of or None)
    return {
        "ok": fetch.status != "failed", "cached": False, "written": written,
        **fetch.as_dict(),
        "asOf": as_of or None,
        "summary": summarize_breadth(fetch.items),
        "note": BREADTH_NOTE,
    }


@router.get("/api/data/market/turnover")
async def market_turnover(request: Request, refresh: bool = False,
                          limit: int = 20) -> dict[str, Any]:
    """成交额榜。默认读本地快照，``refresh=1`` 才出网；``limit`` 上限 100。"""
    _public_sources_required(request.app)
    store = _data_store_or_503(request.app)
    want = max(1, min(int(limit or 20), 100))
    if not refresh:
        cached = store.research_payload(MARKET_TURNOVER, MARKET_KEY)
        if cached:
            payload = dict(cached["payload"])
            items = list(payload.get("items") or [])[:want]
            return {
                "ok": True, "cached": True, "capability": MARKET_TURNOVER,
                "asOf": payload.get("asOf") or cached["asOf"],
                "items": items,
                "source": cached["source"], "fetchedAt": cached["fetchedAt"],
                "note": TURNOVER_NOTE,
            }
    client = _research_client_or_503(request.app)
    fetch = await client.fetch_turnover_rank(limit=want)
    written = 0
    as_of = str(fetch.items[0].get("asOf") or "") if fetch.items else ""
    if fetch.status != "failed" and fetch.items:
        written = store.upsert_research_payload(
            MARKET_TURNOVER, MARKET_KEY,
            {"items": fetch.items, "asOf": as_of or None},
            source=fetch.source, as_of=as_of or None)
    return {
        "ok": fetch.status != "failed", "cached": False, "written": written,
        **fetch.as_dict(),
        "asOf": as_of or None,
        "note": TURNOVER_NOTE,
    }


@router.get("/api/data/adjust/check")
async def data_adjust_check(request: Request, symbol: str, count: int = 250) -> dict[str, Any]:
    """前复权价与复权因子对账：只读本地两张表，不出网，不改数。"""
    store = _data_store_or_503(request.app)
    sym = canonical_symbol(symbol)
    if not sym:
        raise HTTPException(422, detail={
            "code": "SYMBOL_INVALID",
            "message": "代码格式应为 USHA600519 或 600519",
        })
    bars = max(5, min(int(count or 250), 2000))
    raw = store.bars(sym, count=bars, adjust="none")
    forward = store.bars(sym, count=bars, adjust="forward")
    factors = store.adj_factors(sym, limit=5000)
    return {
        "ok": True,
        "symbol": sym,
        "requested": bars,
        "rawBars": len(raw),
        "forwardBars": len(forward),
        "factorRows": len(factors),
        "check": check_forward_consistency(raw, forward, factors),
    }


@router.get("/api/data/research/summary")
async def research_summary(request: Request) -> dict[str, Any]:
    """已落库的研究数据概览：不触发任何出网请求。"""
    store = _data_store_or_503(request.app)
    return {
        "ok": True,
        "enabled": _public_sources_on(request.app),
        "capabilities": list(PUBLIC_CAPABILITIES),
        "summary": store.research_summary(),
    }

@router.get("/api/data/research/{capability}")
async def research_fetch(request: Request, capability: str, symbol: str,
                         refresh: bool = False, limit: int = 20) -> dict[str, Any]:
    """按需抓取一类研究数据（单标的）。

    默认先用本地落库结果；``refresh=1`` 才重新出网。抓取失败仍返回 200 +
    信封（``status=failed`` + ``errors``），让界面能把原因显示出来，而不是
    把 502 抛给用户。
    """
    _public_sources_required(request.app)
    cap = capability.strip()
    if cap not in PUBLIC_CAPABILITIES:
        raise HTTPException(422, detail={
            "code": "RESEARCH_CAPABILITY_UNSUPPORTED",
            "message": f"公共研究源不提供该能力：{cap}",
            "detail": {"supported": list(PUBLIC_CAPABILITIES)},
        })
    sym = canonical_symbol(symbol)
    if not sym:
        raise HTTPException(422, detail={
            "code": "SYMBOL_REQUIRED",
            "message": "请给一个标的，例如 600519 或 USHA600519",
        })
    store = _data_store_or_503(request.app)
    want = max(1, min(int(limit), 100))
    if not refresh:
        cached = store.research_rows(cap, symbol=sym, limit=want)
        if cached:
            items = [{**row["payload"], "asOf": row["asOf"]} for row in cached]
            return {
                "ok": True,
                "cached": True,
                "capability": cap,
                "symbol": sym,
                "status": "ok",
                "items": items,
                "missing": [],
                "errors": [],
                "source": cached[0]["source"],
                "fetchedAt": cached[0]["fetchedAt"],
                "summary": store.research_summary(cap),
            }
    client = _research_client_or_503(request.app)
    fetch = await client.fetch(cap, sym, limit=want)
    written = store.upsert_research(cap, sym, fetch.items,
                                    source=fetch.source) if fetch.items else 0
    payload = fetch.as_dict()
    return {
        "ok": payload["status"] != "failed",
        "cached": False,
        "written": written,
        **payload,
        "summary": store.research_summary(cap),
    }

# 板块成分：能取数、能落本机仓，**只在模拟/实盘**当标的池用（universe.kind=sector）。
# 回测不投递——公开源只有当日成分快照，拿它跑历史等于用今天的名单穿越。返回里带
# ``runtimeModes``，免得界面把「能取到」当成「哪个模式都能用」。
_SECTOR_MODES = ["sim", "live"]
_SECTOR_NOTE = ("可取数并落本机仓；模拟/实盘可当标的池（universe.kind=sector），"
                "回测不投递：公开源只有当日成分快照，会引入成分漂移与幸存者偏差")


@router.get("/api/data/sectors")
async def sector_directory(request: Request, refresh: bool = False) -> dict[str, Any]:
    """行业板块目录（40 个行业，日频快照）。默认读本地，``refresh=1`` 才出网。"""
    _public_sources_required(request.app)
    store = _data_store_or_503(request.app)
    if not refresh:
        cached = store.research_payload(SECTOR_CAPABILITY, SECTOR_DIRECTORY_KEY)
        if cached:
            return {
                "ok": True,
                "cached": True,
                "capability": SECTOR_CAPABILITY,
                "asOf": cached["asOf"],
                "items": list(cached["payload"].get("sectors") or []),
                "source": cached["source"],
                "fetchedAt": cached["fetchedAt"],
                "runtimeDelivered": True,
                "runtimeModes": list(_SECTOR_MODES),
                "note": _SECTOR_NOTE,
            }
    client = _research_client_or_503(request.app)
    fetch = await client.fetch_sector_directory()
    written = 0
    if fetch.status != "failed" and fetch.items:
        written = store.upsert_research_payload(
            SECTOR_CAPABILITY, SECTOR_DIRECTORY_KEY,
            {"sectors": fetch.items}, source=fetch.source,
            as_of=str(fetch.items[0].get("asOf") or "") or None)
    payload = fetch.as_dict()
    return {
        "ok": payload["status"] != "failed",
        "cached": False,
        "written": written,
        **payload,
        "runtimeDelivered": True,
        "runtimeModes": list(_SECTOR_MODES),
        "note": _SECTOR_NOTE,
    }


@router.get("/api/data/sectors/{board}/members")
async def sector_members(request: Request, board: str, refresh: bool = False,
                         limit: int = 400) -> dict[str, Any]:
    """某板块的成分股。板块代码收 ``BK0896`` 或 ``896``。"""
    _public_sources_required(request.app)
    store = _data_store_or_503(request.app)
    key = str(board or "").strip().upper()
    want = max(1, min(int(limit), 500))
    if not refresh:
        cached = store.research_payload(SECTOR_CAPABILITY, key)
        if cached:
            return {
                "ok": True,
                "cached": True,
                "capability": SECTOR_CAPABILITY,
                "board": key,
                "asOf": cached["asOf"],
                "items": list(cached["payload"].get("members") or [])[:want],
                "source": cached["source"],
                "fetchedAt": cached["fetchedAt"],
                "runtimeDelivered": True,
                "runtimeModes": list(_SECTOR_MODES),
                "note": _SECTOR_NOTE,
            }
    client = _research_client_or_503(request.app)
    fetch = await client.fetch_sector_members(key, limit=want)
    written = 0
    if fetch.status != "failed" and fetch.items:
        written = store.upsert_research_payload(
            SECTOR_CAPABILITY, fetch.symbol or key,
            {"members": fetch.items}, source=fetch.source,
            as_of=str(fetch.items[0].get("asOf") or "") or None)
    payload = fetch.as_dict()
    return {
        "ok": payload["status"] != "failed",
        "cached": False,
        "written": written,
        "board": fetch.symbol or key,
        **payload,
        "runtimeDelivered": True,
        "runtimeModes": list(_SECTOR_MODES),
        "note": _SECTOR_NOTE,
    }


@router.get("/api/data/store")
async def data_store_overview(request: Request, adjust: str = "all",
                              limit: int = 200) -> dict[str, Any]:
    """本地仓覆盖：哪些标的已缓存、覆盖到哪一天；默认不分复权口径。"""
    store = _data_store_or_503(request.app)
    scope = None if adjust in ("", "all") else adjust
    return {
        "ok": True,
        "summary": store.summary(adjust=scope),
        "coverage": store.coverage(adjust=scope)[:max(1, min(limit, 1000))],
        "derived": store.derived_summary(),
        # 复权因子是独立表：不算进 data_derived，否则「已派生」会漏报
        "adjFactors": store.adj_factor_summary(),
        # 公共研究源落库概况：四项能力共用 research_record
        "research": store.research_summary(),
    }

@router.post("/api/data/store/sync")
async def data_store_sync(request: Request, req: DataSyncReq) -> dict[str, Any]:
    """把指定标的日线灌进本地仓，供断网回测预暖。

    逐标的独立成败：一个代码不存在不能拖垮整批。并发 4，避免把本机
    kkdate 打满（它是单进程网关）。
    """
    resolver = getattr(request.app.state, "data_resolver", None)
    if resolver is None:
        raise HTTPException(503, detail={
            "code": "DATA_LAYER_NOT_READY",
            "message": "取数路由未初始化：引擎还没完成启动，稍后重试",
        })
    symbols = list(dict.fromkeys(
        s.strip().upper() for s in req.symbols if s and s.strip()))
    if not symbols:
        raise HTTPException(422, detail={
            "code": "SYMBOL_REQUIRED",
            "message": "至少给一个标的，例如 USHA600519",
        })
    if len(symbols) > 50:
        raise HTTPException(422, detail={
            "code": "TOO_MANY_SYMBOLS",
            "message": "单次最多同步 50 个标的",
        })
    sem = asyncio.Semaphore(4)

    async def one(symbol: str) -> dict[str, Any]:
        parts = _split_symbol(symbol)
        if not parts:
            return {"symbol": symbol, "ok": False,
                    "error": "代码格式应为 USHA600519"}
        market, code = parts
        async with sem:
            try:
                item = await resolver.sync_bars(
                    market, code, count=req.count, adjust=req.adjust)
                return {"ok": True, **item}
            except MarketUnavailable as exc:
                return {"symbol": symbol, "ok": False, "error": str(exc)}
            except Exception as exc:  # noqa: BLE001 - 单标的失败不拖整批
                logger.warning("同步日线失败 %s：%s", symbol, exc)
                return {"symbol": symbol, "ok": False, "error": str(exc)}

    results = await asyncio.gather(*(one(s) for s in symbols))
    ok_symbols = [str(r["symbol"]) for r in results if r["ok"]]
    # 顺手补一次日历快照：日线补齐了，但缺口判定需要「哪天该开市」的参照。
    # 拿不到就跳过——日历旧几天不影响已经灌进去的日线。顺带产出的休市日会被
    # 写进节假日文件（交易时段/报价时效判定都读它，见 data/calendar.py）。
    calendar_info: dict[str, Any] | None = None
    if ok_symbols:
        calendar_info = await sync_calendar(
            _data_store_or_503(request.app), _kkdate_or_none(request.app))
    derive_info: dict[str, Any] | None = None
    if req.auto_derive and ok_symbols:
        # 同步只负责补日线；派生失败不能反过来把一次成功同步标成失败。
        try:
            derived = await data_derive(request, DataDeriveReq(
                capability="limit.pool", symbols=ok_symbols,
                count=min(max(req.count, 2), 500), adjust="all",
                incremental=True))
            derive_info = {
                "ok": True,
                "written": derived.get("written", 0),
                "skipped": derived.get("skipped", 0),
                "asOf": derived.get("asOf", ""),
                "symbols": derived.get("symbols", 0),
            }
        except HTTPException as exc:
            detail = exc.detail if isinstance(exc.detail, dict) else {}
            derive_info = {
                "ok": False,
                "error": str(detail.get("code") or f"HTTP_{exc.status_code}"),
                "message": str(detail.get("message") or exc.detail),
            }
        except Exception as exc:  # noqa: BLE001 - 派生失败不影响同步结果
            logger.warning("同步后自动派生失败：%s", exc)
            derive_info = {"ok": False, "error": "DERIVE_FAILED",
                           "message": str(exc)}
    return {
        "ok": any(r["ok"] for r in results),
        "results": results,
        "calendar": calendar_info,
        "derive": derive_info,
        "summary": _data_store_or_503(request.app).summary(adjust=req.adjust),
    }

@router.get("/api/data/quality/events")
async def data_quality_events(request: Request, limit: int = 50) -> dict[str, Any]:
    store = _data_store_or_503(request.app)
    return {
        "ok": True,
        "events": store.quality_events(limit=limit),
        "gaps": store.gaps(limit=limit),
    }

# --- P3a 派生数据 -------------------------------------------------------
@router.post("/api/data/derive")
async def data_derive(request: Request, req: DataDeriveReq) -> dict[str, Any]:
    """从本地日线仓推导证券画像/涨跌停池，并按规则版本落库。

    只读本地仓，不出网。涨跌停池需要至少 2 根日线才能判断连板/首板；
    首根 K 线的首板返回 ``None``，不猜前一天。
    """
    store = _data_store_or_503(request.app)
    capability = req.capability.strip()
    if capability not in ("profile.security", "limit.pool", "adj.factor"):
        raise HTTPException(422, detail={
            "code": "DATA_DERIVE_UNSUPPORTED",
            "message": "当前支持派生 profile.security / limit.pool / adj.factor",
        })
    if capability == "adj.factor":
        # 复权因子不由引擎臆造：输入是用户导入的「除权除息」文件（每股现金分红 +
        # 送转比例 + 除权前收盘），这里只做累计因子换算与落库。
        datasets = [d for d in store.file_datasets(capability="adj.factor", limit=200)
                    if str(d.get("status") or "") == "ready"]
        if not datasets:
            raise HTTPException(422, detail={
                "code": "DATA_DERIVE_NO_INPUT",
                "message": "本地没有除权除息文件：先到「设置 → 本地数据仓 → 导入」"
                           "选「除权除息（复权因子来源）」",
            })
        wanted = {canonical_symbol(s) for s in req.symbols or [] if s.strip()}
        events_by_symbol: dict[str, list[dict[str, Any]]] = {}
        for dataset in datasets:
            for record in store.file_records(str(dataset["id"]), limit=20000):
                payload = record.get("payload") or {}
                if payload.get("pre_close") in (None, ""):
                    continue
                events_by_symbol.setdefault(str(record["symbol"]), []).append({
                    "date": record.get("asOf") or payload.get("as_of"),
                    "pre_close": payload.get("pre_close"),
                    "cash_div": payload.get("cash_div"),
                    "split_ratio": payload.get("split_ratio"),
                    "source": str(dataset.get("name") or "import"),
                })
        if wanted:
            events_by_symbol = {k: v for k, v in events_by_symbol.items()
                                if k in wanted}
        if not events_by_symbol:
            raise HTTPException(422, detail={
                "code": "DATA_DERIVE_NO_INPUT",
                "message": "除权除息文件里没有可用事件（需要代码、日期、除权前收盘）",
            })
        written = 0
        skipped: list[str] = []
        visible: list[dict[str, Any]] = []
        for symbol, events in events_by_symbol.items():
            # 同一事件可能出现在多份文件里：按日期去重，后导入的覆盖前一份
            deduped = {str(e.get("date") or "")[:10]: e for e in events}
            derived_rows = derive_adj_factors(deduped.values())
            valid = [r for r in derived_rows if r.get("valid")]
            if not valid:
                skipped.append(symbol)
                continue
            if req.persist:
                written += store.upsert_adj_factors(symbol, valid,
                                                    source="derive_adj_factors")
            visible.extend({"symbol": symbol, **r} for r in valid)
        summary = store.adj_factor_summary()
        return {
            "ok": True,
            "capability": capability,
            "ruleVersion": LIMIT_RULE_VERSION,
            "asOf": max((str(r.get("date") or "") for r in visible), default=""),
            "symbols": len(events_by_symbol) - len(skipped),
            "missing": skipped[:50],
            "written": written,
            "rows": visible[-500:],
            "counts": {"events": len(visible), "written": written,
                       "skipped": len(skipped)},
            "summary": summary,
        }
    scope = None if req.adjust == "all" else req.adjust
    if req.symbols:
        symbols = list(dict.fromkeys(
            s.strip() for s in req.symbols if s and s.strip()))
    else:
        symbols = [row["symbol"] for row in store.coverage(adjust=scope)]
    if not symbols:
        raise HTTPException(422, detail={
            "code": "DATA_DERIVE_NO_INPUT",
            "message": "本地仓没有可用日线：先到「设置 → 本地数据仓」同步或导入",
        })
    if len(symbols) > 500:
        raise HTTPException(422, detail={
            "code": "TOO_MANY_SYMBOLS",
            "message": "单次最多派生 500 个标的",
        })

    # adjust=all 时按标的选择覆盖最多的一种口径；显式口径则严格用该口径。
    best: dict[str, tuple[str, int]] = {}
    for row in store.coverage(adjust=scope):
        sym = str(row["symbol"])
        bars = int(row.get("bars") or 0)
        if sym not in best or bars > best[sym][1]:
            best[sym] = (str(row["adjust"]), bars)
    bars_by_symbol: dict[str, list[dict[str, Any]]] = {}
    profiles: dict[str, SecurityProfile] = {}
    missing: list[str] = []
    for symbol in symbols:
        adjust = best.get(symbol, ("none", 0))[0] if req.adjust == "all" \
            else req.adjust
        bars = store.bars(symbol, count=req.count, adjust=adjust)
        if len(bars) < 2:
            missing.append(symbol)
            continue
        bars_by_symbol[symbol] = bars
        profiles[symbol] = derive_profile(symbol)
    if not bars_by_symbol:
        raise HTTPException(422, detail={
            "code": "DATA_DERIVE_NO_INPUT",
            "message": "这些标的的日线都不足 2 根，无法判断连板/首板",
            "detail": {"missing": missing[:50]},
        })

    if capability == "profile.security":
        rows = []
        for symbol, bars in bars_by_symbol.items():
            profile = profiles[symbol]
            as_of = req.as_of or str(bars[-1]["date"])[:10]
            rows.append({"symbol": symbol, "date": as_of,
                         **profile.to_dict()})
    else:
        rows = derive_limit_pool(bars_by_symbol, profiles)
    if req.as_of and capability == "limit.pool":
        visible = [r for r in rows if r["date"] == req.as_of[:10]]
    elif capability == "limit.pool":
        latest = max((r["date"] for r in rows), default="")
        visible = [r for r in rows if r["date"] == latest]
    else:
        visible = rows

    to_write = rows
    if req.persist and rows:
        if req.incremental and capability == "limit.pool":
            latest = store.derived_latest(
                capability, rule_version=LIMIT_RULE_VERSION)
            to_write = [
                r for r in rows
                if str(r.get("date") or "")[:10]
                > latest.get(str(r.get("symbol") or ""), "")
            ]
        written = store.upsert_derived(
            capability, to_write, rule_version=LIMIT_RULE_VERSION,
            source="local_derive") if to_write else 0
    else:
        written = 0
    skipped = len(rows) - len(to_write)
    counts: dict[str, int] = {}
    for row in visible:
        key = str(row.get("limitType") or row.get("board") or "unknown")
        counts[key] = counts.get(key, 0) + 1
    return {
        "ok": True,
        "capability": capability,
        "ruleVersion": LIMIT_RULE_VERSION,
        "asOf": req.as_of or (visible[0]["date"] if visible else ""),
        "symbols": len(bars_by_symbol),
        "missing": missing[:50],
        "rows": visible[:500],
        "counts": counts,
        "written": written,
        "skipped": skipped,
        "incremental": req.incremental,
        "summary": store.derived_summary(capability),
    }


# --- P2b 文件导入 -------------------------------------------------------
def _data_importer(app) -> FileImporter:
    importer = getattr(app.state, "data_importer", None)
    if importer is None:
        raise HTTPException(503, detail={
            "code": "DATA_LAYER_NOT_READY",
            "message": "文件导入未初始化：引擎还没完成启动，稍后重试",
        })
    return importer

def _import_error(exc: FileImportError) -> HTTPException:
    return HTTPException(422, detail=exc.to_detail())

@router.get("/api/data/import/specs")
async def data_import_specs(request: Request) -> dict[str, Any]:
    """可导入能力 + 必填/可选字段，前端据此渲染列映射。"""
    store = _data_store_or_503(request.app)
    return {
        "ok": True,
        "capabilities": supported_import_capabilities(),
        "summary": store.file_summary(),
    }

@router.post("/api/data/import/preview")
async def data_import_preview(request: Request, req: DataImportReq) -> dict[str, Any]:
    """只读预览：解析表头、自动猜列、校验，不落库。"""
    importer = _data_importer(request.app)
    try:
        preview = await asyncio.to_thread(
            importer.preview, req.path, req.capability, req.mapping)
    except FileImportError as exc:
        raise _import_error(exc) from exc
    return {"ok": preview["ok"],
            "preview": {k: v for k, v in preview.items() if k != "records"}}

@router.post("/api/data/import")
async def data_import_commit(request: Request, req: DataImportReq) -> dict[str, Any]:
    """按预览同一口径落库；校验失败返回 422 + 预览详情。"""
    importer = _data_importer(request.app)
    lock: asyncio.Lock = request.app.state.data_import_lock
    try:
        async with lock:
            result = await asyncio.to_thread(
                importer.import_file, req.path, req.capability,
                name=req.name, mapping=req.mapping)
    except FileImportError as exc:
        raise _import_error(exc) from exc
    return result

@router.get("/api/data/import/datasets")
async def data_import_datasets(request: Request, capability: str = "",
                               limit: int = 50) -> dict[str, Any]:
    store = _data_store_or_503(request.app)
    return {
        "ok": True,
        "datasets": store.file_datasets(
            capability=capability or None, limit=limit),
        "summary": store.file_summary(),
    }

@router.get("/api/data/import/datasets/{dataset_id}/records")
async def data_import_records(request: Request, dataset_id: str,
                              limit: int = 50) -> dict[str, Any]:
    store = _data_store_or_503(request.app)
    dataset = store.file_dataset(dataset_id)
    if dataset is None:
        raise HTTPException(404, detail={
            "code": "DATASET_NOT_FOUND", "message": "数据集不存在或已删除",
        })
    return {
        "ok": True, "dataset": dataset,
        "records": store.file_records(dataset_id, limit=limit),
    }

@router.delete("/api/data/import/datasets/{dataset_id}")
async def data_import_delete(request: Request, dataset_id: str) -> dict[str, Any]:
    """删登记与解析行，同时清掉复制进 imports 的原文件。"""
    store = _data_store_or_503(request.app)
    lock: asyncio.Lock = request.app.state.data_import_lock
    async with lock:
        stored = store.delete_file_dataset(dataset_id)
    if stored is None:
        raise HTTPException(404, detail={
            "code": "DATASET_NOT_FOUND", "message": "数据集不存在或已删除",
        })
    try:
        Path(stored).unlink(missing_ok=True)
    except OSError as exc:  # 文件被占用不阻塞删登记
        logger.warning("删除导入原文件失败 %s：%s", stored, exc)
    return {"ok": True, "id": dataset_id}

