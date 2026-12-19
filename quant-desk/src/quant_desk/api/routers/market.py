"""行情直连路由（P2 拆分：从 ``api/app.py`` 抽出）。

只做行情取数与 FQGate 会话，不含 AI 推理（``/api/ai/*``）与运行时端点
（``/api/runtime/endpoints``）——后者与 app.state.execution_status / kkdate
base_url 强耦合，仍留在 app.py。抽离原则：只搬路由，不改行为。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from ...clients import FQGateUnavailable, KKDateClient, MarketService, MarketUnavailable

router = APIRouter()


# --- 行情请求模型（P2 从 app.py 搬来；仅供本模块路由使用）-----------------------

class QuoteRequest(BaseModel):
    securities: list[str] = Field(..., min_length=1, max_length=100)
    market_group: str = "cn"


class SnapshotRequest(BaseModel):
    symbols: list[str] = Field(..., min_length=1, max_length=100)


class KlinesRequest(BaseModel):
    market: str = "USHA"
    code: str
    count: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    interval: str = "day"
    adjust: str = ""


class TradingStatusRequest(BaseModel):
    market: str = "USHA"
    code: str


class DepthRequest(BaseModel):
    securities: list[Any] = Field(..., min_length=1)


class SecurityRequest(BaseModel):
    market: str = "USHA"
    code: str


class TradingDaysRequest(BaseModel):
    start_date: str
    end_date: str


class SearchSymbolsRequest(BaseModel):
    pattern: str
    need_market: str | None = None


class CompleteCodeRequest(BaseModel):
    code: str | None = None
    codes: list[str] | None = None


class CatalogPageRequest(BaseModel):
    limit: int = Field(50, gt=0)
    offset: int = Field(0, ge=0)


class LoginRequest(BaseModel):
    username: str
    password: str


class CachedLoginRequest(BaseModel):
    client_path: str


class IdentityRequest(BaseModel):
    """当前登录身份；空 account 表示退出登录，之后取数不再带账号。"""

    account: str = ""
    token: str = ""


class QrPollRequest(BaseModel):
    flow_id: int


def _state(request: Request, key: str) -> Any:
    """延迟导入避免 ``api.app`` ↔ ``api.routers`` 循环。"""
    from ..app import _state as impl

    return impl(request.app, key)


@router.get("/api/market/health")
async def market_health(request: Request) -> dict[str, Any]:
    """行情健康是状态查询，不是失败：FQGate 不可达时返回 online=false 而不是 500。

    红线条：界面必须能说「行情不可用」。抛 500 只会让前端拿到一句
    Internal Server Error，既分不清是引擎挂了还是行情源没启动，
    也容易让调用方回退到演示数据。
    """
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        data = await fqgate.health()
    except FQGateUnavailable as exc:
        return {"online": False, "error": str(exc), "base_url": fqgate.base_url}
    if not isinstance(data, dict):
        data = {"raw": data}
    data.setdefault("online", True)
    data.setdefault("base_url", fqgate.base_url)
    return data


@router.post("/api/market/quote")
async def market_quote(req: QuoteRequest, request: Request) -> dict[str, Any]:
    market: MarketService = _state(request, "market")
    try:
        source, data = await market.quote(req.securities, req.market_group)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if isinstance(data, dict):
        data["_source"] = source
    return data


@router.post("/api/market/snapshot")
async def market_snapshot(req: SnapshotRequest, request: Request) -> dict[str, Any]:
    """本机行情快照：字段对齐在线 ``MarketSnapshotVO``，缺失保持 None，不补 0。

    涨跌额 / 涨跌幅在引擎侧按最新价与昨收计算；kkdate 快照暂无换手率字段时
    保持 None（前端显示 -），不用成交量或臆测股本折算。
    """
    market: MarketService = _state(request, "market")
    symbols = [str(s).strip() for s in req.symbols if str(s).strip()]
    if not symbols:
        raise HTTPException(400, "symbols 不能为空")
    try:
        snaps = await market.quote_snapshots(symbols, strict=True)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    prefix_map = {"USHA": "SH", "USZA": "SZ", "USHB": "BJ"}
    items = []
    for snap in snaps:
        market_code = str(snap.get("market") or "")
        symbol = f"{prefix_map.get(market_code, market_code)}{snap.get('code') or ''}"
        items.append({
            "symbol": symbol,
            "name": snap.get("name") or "",
            "latestPrice": snap.get("price"),
            "prevClose": snap.get("prev_close"),
            "change": snap.get("change"),
            "pctChg": snap.get("pctChg"),
            "volume": snap.get("volume"),
            "amount": snap.get("amount"),
            "turnoverRate": snap.get("turnoverRate"),
            "ts": snap.get("ts"),
            "source": "kkdate",
        })
    return {"items": items, "count": len(items), "source": "kkdate"}


@router.post("/api/market/klines")
async def market_klines(req: KlinesRequest, request: Request) -> dict[str, Any]:
    market: MarketService = _state(request, "market")
    try:
        source, rows = await market.klines(
            req.market, req.code, count=req.count,
            start_date=req.start_date, end_date=req.end_date,
            interval=req.interval, adjust=req.adjust)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"market": req.market, "code": req.code, "count": len(rows),
            "klines": rows, "source": source}


@router.post("/api/market/trading-status")
async def market_trading_status(req: TradingStatusRequest, request: Request) -> dict[str, Any]:
    market: MarketService = _state(request, "market")
    try:
        source, data = await market.trading_status(req.market, req.code)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"source": source, "data": data}


@router.post("/api/market/depth")
async def market_depth(req: DepthRequest, request: Request) -> dict[str, Any]:
    market: MarketService = _state(request, "market")
    try:
        source, data = await market.depth(req.securities)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"source": source, "data": data}


@router.post("/api/market/tick")
async def market_tick(req: SecurityRequest, request: Request) -> dict[str, Any]:
    market: MarketService = _state(request, "market")
    try:
        source, data = await market.tick(req.market, req.code)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"source": source, "data": data}


@router.post("/api/market/corporate-action")
async def market_corporate_action(req: SecurityRequest, request: Request) -> dict[str, Any]:
    market: MarketService = _state(request, "market")
    try:
        source, data = await market.corporate_action(req.market, req.code)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"source": source, "data": data}


@router.post("/api/market/intraday")
async def market_intraday(req: SecurityRequest, request: Request) -> dict[str, Any]:
    market: MarketService = _state(request, "market")
    try:
        source, data = await market.intraday(req.market, req.code)
    except MarketUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return {"source": source, "data": data}


@router.post("/api/market/trading-days")
async def market_trading_days(req: TradingDaysRequest, request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.trading_days(req.start_date, req.end_date)
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api/market/search-symbols")
async def market_search_symbols(req: SearchSymbolsRequest, request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.search_symbols(req.pattern, req.need_market)
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api/market/complete-code")
async def market_complete_code(req: CompleteCodeRequest, request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        if req.codes is not None:
            return await fqgate.complete_codes(req.codes)
        if req.code is None:
            raise HTTPException(400, "code 或 codes 必须提供其一")
        return await fqgate.complete_code(req.code)
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api/market/stock-cn")
async def market_stock_cn(req: CatalogPageRequest, request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.stock_cn(req.limit, req.offset)
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.post("/api/market/identity")
async def market_identity(req: IdentityRequest, request: Request) -> dict[str, Any]:
    """登记当前登录用户，让 kkdate 的用量页能按账号统计。

    为什么单独一个端点、而不复用 ``/api/market/login``：后者是行情服务登录
    （同花顺遗留，还被 MCP 工具占着语义），跟"这台机器上是谁在用"不是一件事。
    桌面端的登录在云端完成，能把用户名告诉本机引擎的地方只有登录回调这一处，
    所以这里只做登记，不做认证——写进来的账号在 kkdate 侧标记为「自报」。
    """
    kkdate: KKDateClient = _state(request, "fqgate")
    account = req.account.strip()
    # 只报账号时不动已换来的令牌；退出登录（account 为空）才连令牌一起清。
    kkdate.set_session(account=account, token=req.token or (None if account else ""))
    return {"ok": True, "account": account, "token": bool(req.token.strip())}


@router.post("/api/market/login")
async def market_login(req: LoginRequest, request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.login(req.username, req.password)
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/api/market/cached-login")
async def market_cached_login(req: CachedLoginRequest, request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.cached_login(req.client_path)
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/api/market/qr/begin")
async def market_qr_begin(request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.qr_begin()
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/api/market/qr/poll")
async def market_qr_poll(req: QrPollRequest, request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.qr_poll(req.flow_id)
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.delete("/api/market/session")
async def market_logout(request: Request) -> dict[str, Any]:
    fqgate: KKDateClient = _state(request, "fqgate")
    try:
        return await fqgate.logout()
    except FQGateUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
