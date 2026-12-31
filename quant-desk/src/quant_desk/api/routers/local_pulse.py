"""本机模拟盘 + 本机脉搏路由（P2 拆分：从 ``api/app.py`` 抽出）。

边界：只读本机账本（paper_book / run_store / market）、不下单。唯一的出网点是
``paper_settle`` 里的交易日历同步（网关日历 → 上证指数日线反推）——日历不对，
模拟天数会把节假日算成交易日，``can_go_live`` 的门槛就被虚高了。
抽离原则：只搬路由，不改行为——返回结构、指标算法、降级路径与原实现逐一对应。
"""
from __future__ import annotations

import asyncio
import logging
import math
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ...data.calendar import sync_calendar
from ...paper_trading import PaperAccountBook, PaperTradingAccount
from ...trading_calendar import covers_window, sync_holidays

router = APIRouter()
logger = logging.getLogger(__name__)


def _state(request: Request, key: str) -> Any:
    """延迟导入避免 ``api.app`` ↔ ``api.routers`` 循环。"""
    from ..app import _state as impl

    return impl(request.app, key)


def _owner(request: Request):
    from ..app import get_owner_context

    return get_owner_context(request)


def _paper_account_for(request: Request) -> PaperTradingAccount:
    """按归属取模拟盘账本：在线账号只看到自己那本，单机/游客沿用旧账本。"""
    book: PaperAccountBook = _state(request, "paper_book")
    owner = _owner(request)
    return book.get(owner.owner_scope, owner.owner_id)


# ---------------- 模拟盘 Paper Trading（方案 4.5.6）----------------


@router.get("/api/paper-trading/summary")
async def paper_summary(request: Request) -> dict[str, Any]:
    account = _paper_account_for(request)
    data = account.summary()
    data["ownerScope"] = _owner(request).owner_scope
    return data


@router.post("/api/paper-trading/buy")
async def paper_buy(body: dict[str, Any], request: Request) -> dict[str, Any]:
    account: PaperTradingAccount = _paper_account_for(request)
    return account.buy(body.get("symbol", ""), int(body.get("qty", 0)),
                       float(body.get("price", 0)))


@router.post("/api/paper-trading/sell")
async def paper_sell(body: dict[str, Any], request: Request) -> dict[str, Any]:
    account: PaperTradingAccount = _paper_account_for(request)
    return account.sell(body.get("symbol", ""), int(body.get("qty", 0)),
                        float(body.get("price", 0)))


@router.post("/api/paper-trading/settle")
async def paper_settle(request: Request) -> dict[str, Any]:
    """即时刷新交易日与 T+1 可用量（不推进天数、不解锁当日买入）。

    模拟交易日现在由日历推算（见 ``_trading_days_since``），按钮只做一次刷新，
    不再能靠点击堆出「模拟满 20 个交易日」。
    日历来源按「本机快照 → 网关日历 → 上证指数日线反推」取：快照没覆盖整段区间
    时先同步一次，拿到什么就用什么；一份都拿不到才沿用本地周一~周五口径
    （``sync_holidays`` 内部 fail-open，不会把天数抹掉）。
    """
    account: PaperTradingAccount = _paper_account_for(request)
    begun = str(getattr(account, "started_at", "") or "")[:10]
    days = await _ledger_calendar_days(request, begun)
    client = (getattr(request.app.state, "kkdate", None)
              or getattr(request.app.state, "fqgate", None))
    calendar = await sync_holidays(client, account, days=days)
    return {"settled": True, "trading_days": account.sync_day(),
            "calendar": calendar}


async def _ledger_calendar_days(request: Request, begun: str) -> list[str]:
    """账本区间内可用的交易日序列；本机快照没覆盖就先同步一次。

    同步会出网（网关日历，拿不到就按指数日线反推）。这是本路由唯一的出网点：
    日历不对，模拟天数就会把春节/国庆算成交易日，``can_go_live`` 的 20 天门槛
    能被节假日凑出来。
    """
    store = getattr(request.app.state, "data_store", None)
    if store is None or not begun:
        return []
    today = datetime.now().date()
    days = store.trading_calendar_days(start=begun, end=today.isoformat())
    if covers_window(days, date.fromisoformat(begun), today):
        return days
    client = (getattr(request.app.state, "kkdate", None)
              or getattr(request.app.state, "fqgate", None))
    if client is None:
        return days
    try:
        await sync_calendar(store, client, start=begun, end=today.isoformat())
    except Exception as exc:  # noqa: BLE001 - 日历是增强项，同步失败照旧用现有快照
        logger.info("模拟盘交易日历同步失败，沿用现有快照：%s", exc)
        return days
    return store.trading_calendar_days(start=begun, end=today.isoformat())


@router.post("/api/paper-trading/deposit")
async def paper_deposit(body: dict[str, Any],
                        request: Request) -> dict[str, Any]:
    """模拟盘入金（不改实盘、不改券商账户，只动本地纸面账本）。"""
    account: PaperTradingAccount = _paper_account_for(request)
    result = account.deposit(body.get("amount", 0),
                             str(body.get("note") or ""))
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("reason"))
    return result


@router.post("/api/paper-trading/withdraw")
async def paper_withdraw(body: dict[str, Any],
                         request: Request) -> dict[str, Any]:
    account: PaperTradingAccount = _paper_account_for(request)
    result = account.withdraw(body.get("amount", 0),
                              str(body.get("note") or ""))
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("reason"))
    return result


@router.post("/api/paper-trading/reset")
async def paper_reset(body: dict[str, Any],
                      request: Request) -> dict[str, Any]:
    """重置模拟盘：清空持仓与成交，按新本金重来。

    破坏性操作，必须显式 ``confirm=true``，避免误触把历史模拟记录清掉。
    """
    if body.get("confirm") is not True:
        raise HTTPException(status_code=400, detail="重置需要 confirm=true")
    account: PaperTradingAccount = _paper_account_for(request)
    result = account.reset(body.get("initial_cash", 1_000_000),
                           str(body.get("note") or ""))
    if not result.get("ok"):
        raise HTTPException(status_code=400, detail=result.get("reason"))
    return result


@router.get("/api/paper-trading/can-go-live")
async def paper_can_go_live(request: Request, min_days: int = 20,
                            backtest_win_rate: float = 0.0) -> dict[str, Any]:
    account: PaperTradingAccount = _paper_account_for(request)
    # 天数按日历推算：先刷新一次，避免门槛用到上次打开页面时的旧值
    account.refresh_availability()
    return account.can_go_live(min_days=min_days,
                               backtest_win_rate=backtest_win_rate)


# ---------------- 本机脉搏：本机账本 / 本机实盘结算，不经过云端 ------------------------
#
# 单机模式只看本机，在线模式看「本机 + 云端」。云端面板（/quant/monitor/*）
# 只认云端成交流水，本机模拟盘运行不在云端台账里，所以这里
# 用本机数据按同一口径重放一份，供前端拆成两个区域展示。


def _local_curve_metrics(points: list[dict[str, Any]]) -> dict[str, Any]:
    """净值点 → 与云端同构的指标；算不出来的一律 null，不拿 0 顶替。"""
    navs = [float(p["nav"]) for p in points if p.get("nav") is not None]
    metrics: dict[str, Any] = {
        "cumReturn": None, "maxDrawdown": None,
        "pointCount": len(points), "volatility": None, "sharpe": None}
    if not navs:
        return metrics
    metrics["cumReturn"] = round((navs[-1] - 1.0) * 100, 4)
    peak = navs[0]
    drawdown = 0.0
    for nav in navs:
        peak = max(peak, nav)
        if peak > 0:
            drawdown = max(drawdown, (peak - nav) / peak)
    metrics["maxDrawdown"] = round(drawdown * 100, 4)
    if len(navs) >= 2:
        returns = [navs[i] / navs[i - 1] - 1.0
                   for i in range(1, len(navs)) if navs[i - 1]]
        if returns:
            mean = sum(returns) / len(returns)
            var = sum((r - mean) ** 2 for r in returns) / len(returns)
            std = math.sqrt(var)
            metrics["volatility"] = round(std * math.sqrt(252) * 100, 4)
            if std > 1e-12:
                metrics["sharpe"] = round(mean / std * math.sqrt(252), 4)
    return metrics


def _replay_equity(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按日重放「现金 + 持仓成本」得到净值曲线（成本法，不含浮动盈亏）。

    事件 kind：deposit / withdraw / buy / sell。现金与本金基数同步变动，
    入金/出金当天 nav 不会凭空跳一下；买入只扣费用、卖出只加成交净额。
    首个事件日补一个 nav=1.0 的起点，只有一天成交时也能画出线。
    """
    dated = [e for e in events if (e.get("ts") or "")[:10]]
    if not dated:
        return []
    dated.sort(key=lambda e: str(e.get("ts")))
    by_day: dict[str, list[dict[str, Any]]] = {}
    for e in dated:
        by_day.setdefault(str(e["ts"])[:10], []).append(e)

    cash = 0.0
    base = 0.0
    positions: dict[str, list[float]] = {}
    points: list[dict[str, Any]] = [
        {"date": str(dated[0]["ts"])[:10], "nav": 1.0}]
    for day in sorted(by_day):
        for e in by_day[day]:
            kind = e.get("kind")
            amount = float(e.get("amount") or 0.0)
            if kind == "deposit":
                cash += amount
                base += amount
            elif kind == "withdraw":
                cash -= amount
                base = max(0.0, base - amount)
            elif kind in ("buy", "sell"):
                qty = float(e.get("qty") or 0)
                value = float(e.get("value") or 0.0)
                fee = float(e.get("fee") or 0.0)
                symbol = str(e.get("symbol") or "")
                if kind == "buy":
                    cash -= value + fee
                    held, avg = positions.get(symbol, [0.0, 0.0])
                    total = held + qty
                    positions[symbol] = [
                        total, (avg * held + value) / total if total else 0.0]
                else:
                    cash += value - fee
                    held, avg = positions.get(symbol, [0.0, 0.0])
                    left = max(0.0, held - qty)
                    if left <= 1e-9:
                        positions.pop(symbol, None)
                    else:
                        positions[symbol] = [left, avg]
        equity = cash + sum(q * a for q, a in positions.values())
        nav = equity / base if base > 1e-9 else 1.0
        points.append({"date": day, "nav": round(nav, 6)})
    return points


def _empty_curve(mode: str, base_capital: float,
                 note: str) -> dict[str, Any]:
    return {
        "hasData": False,
        "source": mode.lower(),
        "baseCapital": round(float(base_capital or 0.0), 2),
        "tradeCount": 0,
        "startDate": "",
        "endDate": "",
        "points": [],
        "metrics": _local_curve_metrics([]),
        "note": note,
    }


def _curve_payload(points: list[dict[str, Any]], base_capital: float,
                   trade_count: int, source: str,
                   note: str) -> dict[str, Any]:
    if not points:
        return _empty_curve(source, base_capital, note)
    return {
        "hasData": True,
        "source": source,
        "baseCapital": round(float(base_capital or 0.0), 2),
        "tradeCount": trade_count,
        "startDate": points[0]["date"],
        "endDate": points[-1]["date"],
        "points": points,
        "metrics": _local_curve_metrics(points),
        "note": note,
    }


async def _quote_map(request: Request, symbols: list[str]) -> dict[str, float]:
    """持仓最新价；行情不可用就返回空，让曲线退回成本法而不是整条失败。"""
    pending = [s for s in symbols if s]
    if not pending:
        return {}
    market = getattr(request.app.state, "market", None)
    if market is None:
        return {}
    try:
        snaps = await asyncio.wait_for(
            market.quote_snapshots(pending), timeout=5.0)
    except Exception as exc:  # noqa: BLE001 - 取价失败只能降级，不能打断账本
        logger.warning("本机净值最新价获取失败，按成本价展示：%s", exc)
        return {}
    quotes: dict[str, float] = {}
    for snap in snaps or []:
        symbol = str(snap.get("symbol") or "")
        try:
            price = float(snap.get("price") or 0.0)
        except (TypeError, ValueError):
            continue
        if symbol and price > 0:
            quotes[symbol] = price
    return quotes


def _mark_latest(points: list[dict[str, Any]], cash: float,
                 positions: dict[str, float], quotes: dict[str, float],
                 base_capital: float) -> bool:
    """把最后一点换成「现金 + 持仓 × 最新价」；缺价时不改，保持成本法。"""
    held = {s: float(q) for s, q in positions.items() if float(q) > 1e-9}
    if not points or not held or not quotes:
        return False
    if any(s not in quotes for s in held):
        return False
    market_value = sum(qty * quotes[sym] for sym, qty in held.items())
    base = float(base_capital or 0.0)
    if market_value <= 0 or base <= 1e-9:
        return False
    nav = (float(cash) + market_value) / base
    today = datetime.now().strftime("%Y-%m-%d")
    point = {"date": today, "nav": round(nav, 6)}
    if points[-1].get("date") == today:
        points[-1] = point
    else:
        points.append(point)
    return True


async def _sim_curve(request: Request, account: PaperTradingAccount) -> dict[str, Any]:
    trades = list(account.trades)
    flows = list(account.cash_flows)
    note = "本机模拟账本按成交日重放，持仓按成本价计（不含浮动盈亏）"
    if not trades:
        return _empty_curve("SIM", account.initial_cash, note)
    events: list[dict[str, Any]] = []
    reset_idx = next((i for i, f in enumerate(flows) if f.kind == "reset"),
                     None)
    if reset_idx is None:
        # 当前本金 = 期初本金 + 入金 - 出金，反推期初本金，避免入金被算两遍
        deposits = sum(float(f.amount) for f in flows if f.kind == "deposit")
        withdraws = sum(float(f.amount) for f in flows if f.kind == "withdraw")
        principal = account.initial_cash - deposits + withdraws
        events.append({"ts": account.started_at, "kind": "deposit",
                       "amount": max(0.0, principal)})
    else:
        reset = flows[reset_idx]
        events.append({"ts": reset.timestamp, "kind": "deposit",
                       "amount": float(reset.amount)})
        flows = flows[reset_idx + 1:]
    for f in flows:
        if f.kind in ("deposit", "withdraw"):
            events.append({"ts": f.timestamp, "kind": f.kind,
                           "amount": float(f.amount)})
    for t in trades:
        events.append({"ts": t.timestamp, "kind": t.side,
                       "symbol": t.symbol, "qty": t.qty,
                       "value": t.value, "fee": t.cost})
    points = _replay_equity(events)
    positions = {str(s): float(p.qty) for s, p in account.positions.items()}
    quotes = await _quote_map(request, list(positions))
    if _mark_latest(points, account.cash, positions, quotes,
                    account.initial_cash):
        note = "本机模拟账本：历史按成交日成本法，最新点按持仓现价估值（60 秒刷新）"
    return _curve_payload(points, account.initial_cash,
                          len(trades), "sim", note)


def _live_runs(request: Request) -> list:
    from ...core import RunStore

    store: RunStore = _state(request, "run_store")
    owner = _owner(request)
    return [r for r in store.list(owner_scope=owner.owner_scope,
                                  owner_id=owner.owner_id)
            if r.mode == "live"]


def _live_filled_orders(request: Request, runs: list) -> list[dict]:
    if not runs:
        return []
    from ...core import RunStore

    store: RunStore = _state(request, "run_store")
    return [o for o in store.list_orders([r.id for r in runs])
            if int(o.get("filled_qty") or 0) > 0]


async def _live_curve(request: Request) -> dict[str, Any]:
    runs = _live_runs(request)
    base_capital = sum(float(r.capital or 0.0) for r in runs)
    note = "本机实盘运行按成交日重放，持仓按成本价计（不含手续费与浮动盈亏）"
    filled = _live_filled_orders(request, runs)
    if not filled:
        return _empty_curve("LIVE", base_capital, note)
    # 每个实盘实例的初始资金按创建日入账：实例上线当天 nav 不会被本金抬高
    events: list[dict[str, Any]] = [
        {"ts": r.created_at, "kind": "deposit",
         "amount": float(r.capital or 0.0)} for r in runs]
    positions: dict[str, float] = {}
    cash = float(base_capital)
    for o in sorted(filled, key=lambda x: str(x.get("created_at") or "")):
        qty = float(o.get("filled_qty") or 0)
        value = qty * float(o.get("price") or 0.0)
        symbol = str(o.get("symbol") or "")
        events.append({
            "ts": o.get("created_at") or "",
            "kind": "buy" if o.get("side") == "buy" else "sell",
            "symbol": symbol,
            "qty": qty,
            "value": value,
            "fee": 0.0,
        })
        if o.get("side") == "buy":
            cash -= value
            positions[symbol] = positions.get(symbol, 0.0) + qty
        else:
            cash += value
            positions[symbol] = max(0.0, positions.get(symbol, 0.0) - qty)
    points = _replay_equity(events)
    quotes = await _quote_map(request, [s for s, q in positions.items() if q > 0])
    if _mark_latest(points, cash, positions, quotes, base_capital):
        note = "本机实盘运行：历史按成交日成本法，最新点按持仓现价估值（60 秒刷新）"
    return _curve_payload(points, base_capital,
                          len(filled), "live", note)


def _pulse_order_dist(entries: list[dict[str, Any]],
                      days: int) -> dict[str, Any]:
    """按标的聚合买/卖笔数与成交额；窗口按自然日（含今天）。"""
    days = max(1, int(days or 1))
    today = datetime.now().strftime("%Y-%m-%d")
    start = (datetime.now() - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    buckets: dict[str, dict[str, Any]] = {}
    buy_count = sell_count = 0
    buy_amount = sell_amount = 0.0
    for e in entries:
        ts = str(e.get("ts") or "")
        if ts[:10] < start:
            continue
        qty = float(e.get("qty") or 0)
        if qty <= 0:
            continue
        amount = qty * float(e.get("price") or 0.0)
        symbol = str(e.get("symbol") or "—")
        bucket = buckets.setdefault(symbol, {
            "symbol": symbol, "count": 0, "buyCount": 0, "sellCount": 0,
            "amount": 0.0, "buyAmount": 0.0, "sellAmount": 0.0})
        bucket["count"] += 1
        bucket["amount"] += amount
        if str(e.get("side")) == "buy":
            buy_count += 1
            buy_amount += amount
            bucket["buyCount"] += 1
            bucket["buyAmount"] += amount
        else:
            sell_count += 1
            sell_amount += amount
            bucket["sellCount"] += 1
            bucket["sellAmount"] += amount
    rows = sorted(buckets.values(), key=lambda r: r["amount"], reverse=True)
    for row in rows:
        for key in ("amount", "buyAmount", "sellAmount"):
            row[key] = round(row[key], 2)
    return {
        "days": days,
        "fromDate": start,
        "toDate": today,
        "total": buy_count + sell_count,
        "buyCount": buy_count,
        "sellCount": sell_count,
        "buyAmount": round(buy_amount, 2),
        "sellAmount": round(sell_amount, 2),
        "bySymbol": rows,
        "updatedAt": datetime.now().isoformat(timespec="seconds"),
    }


@router.get("/api/local-pulse/equity-curve")
async def local_pulse_equity_curve(request: Request,
                                   mode: str = "SIM") -> dict[str, Any]:
    if mode.upper() == "LIVE":
        return await _live_curve(request)
    return await _sim_curve(request, _paper_account_for(request))


@router.get("/api/local-pulse/order-dist")
async def local_pulse_order_dist(request: Request, mode: str = "SIM",
                                 days: int = 1) -> dict[str, Any]:
    if mode.upper() == "LIVE":
        orders = _live_filled_orders(request, _live_runs(request))
        entries = [{"ts": o.get("created_at"), "symbol": o.get("symbol"),
                    "side": o.get("side"), "qty": o.get("filled_qty"),
                    "price": o.get("price")} for o in orders]
        return _pulse_order_dist(entries, days)
    account = _paper_account_for(request)
    entries = [{"ts": t.timestamp, "symbol": t.symbol, "side": t.side,
                "qty": t.qty, "price": t.price} for t in account.trades]
    return _pulse_order_dist(entries, days)
