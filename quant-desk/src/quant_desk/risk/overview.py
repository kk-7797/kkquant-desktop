"""风险三指标：集中度 / 今日盈亏 / 日内额度（W1-4）。

**为什么要服务端算**：三项都依赖同一份持仓快照与同一批现价。让前端分别打
`/api/trader/position`、`/api/paper-trading/summary`、`/api/health` 再自己拼，
迟早会出现「集中度按甲快照、额度按乙快照」的对不上——验收 DoD 明确要求
「指标计算出自同一份持仓快照，与 `/api/trader/position` 对得上」。

三条口径（与设计文档红线一致）：

1. **行情不可用就不给数字**。缺现价时集中度退回成本价并在 ``basis_note``
   里写明「按成本价计算，非实时市值」；今日盈亏直接 `None` + 原因，
   绝不用 0 或负数伪装成「今天没亏」。
2. **算不出就说算不出**。没有昨收就报「缺少昨日收盘价」，不拿成本价冒充昨收。
3. **日内额度只认风控闸门的当日累计**，不另建计数器。
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..contracts.risk import PositionRow

__all__ = [
    "PositionRow",
    "normalize_positions",
    "apply_quotes",
    "build_risk_overview",
]

# 持仓字段别名：guling-trader contract v2 与常见券商返回不一致，取首个命中。
_SYMBOL_KEYS = ("symbol", "stock_no", "stock_code", "code", "证券代码", "代码")
_QTY_KEYS = ("qty", "quantity", "current_amount", "amount", "持仓数量", "数量")
_AVG_COST_KEYS = ("avg_cost", "cost_price", "avg_price", "open_price", "成本价")
_PRICE_KEYS = ("price", "current_price", "last", "last_price", "现价")
_PREV_KEYS = ("prev_close", "pre_close", "yesterday_close", "昨收")
_MV_KEYS = ("market_value", "value", "市值")


def _num(value: Any) -> float | None:
    """把数字/数字字符串转成 float；空值、占位字符一律 None（不写 0 冒充）。"""
    if value is None or isinstance(value, bool):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if out != out:   # NaN
        return None
    return out


def _str(value: Any) -> str:
    return str(value or "").strip()


def _pick(row: dict[str, Any], keys: Iterable[str]) -> Any:
    for key in keys:
        if key in row and row[key] not in (None, ""):
            return row[key]
    return None


def symbol_code(symbol: str) -> str:
    """取标的的可比代码：把 ``USHA600519`` 归一成 ``600519``。

    行情侧与持仓侧的``symbol``写法不同（FQGate 带市场前缀，券商常见纯代码），
    比对前必须归一，否则一条都贴不上现价。
    """
    raw = _str(symbol).upper()
    for prefix in ("USHA", "USZA", "USHB", "USZB"):
        if raw.startswith(prefix) and len(raw) > len(prefix):
            return raw[len(prefix):]
    return raw


def normalize_positions(payload: Any) -> list[PositionRow]:
    """把任意形状的持仓返回归一化成行列表。

    支持：``{"data": {"positions": [...]}}``（API 信封）、``{"positions": {...}}``
    （字典形式）、``[...]``（裸列表）。认不出的行直接丢弃——宁少一条，
    不凭空造一条 qty=0 的假持仓。
    """
    rows: Any = payload
    # 逐层剥信封：{"ok":..., "data": {"positions": [...]}} / {"result": {...}}
    for _ in range(4):
        if not isinstance(rows, dict):
            break
        hit = None
        for key in ("data", "result", "positions", "items", "rows", "list"):
            if key in rows and rows[key] not in (None, ""):
                hit = rows[key]
                break
        if hit is None:
            break
        rows = hit

    if isinstance(rows, dict):
        out: list[PositionRow] = []
        for symbol, item in rows.items():
            if isinstance(item, dict):
                merged = {"symbol": symbol, **item}
            else:
                merged = {"symbol": symbol, "qty": item}
            row = _row_from_dict(merged)
            if row is not None:
                out.append(row)
        return out

    if isinstance(rows, list):
        out = []
        for item in rows:
            if not isinstance(item, dict):
                continue
            row = _row_from_dict(item)
            if row is not None:
                out.append(row)
        return out

    return []


def _row_from_dict(item: dict[str, Any]) -> PositionRow | None:
    symbol = _str(_pick(item, _SYMBOL_KEYS))
    qty = _num(_pick(item, _QTY_KEYS))
    if not symbol or qty is None:
        return None
    return PositionRow(
        symbol=symbol,
        qty=qty,
        avg_cost=_num(_pick(item, _AVG_COST_KEYS)),
        price=_num(_pick(item, _PRICE_KEYS)),
        prev_close=_num(_pick(item, _PREV_KEYS)),
        market_value=_num(_pick(item, _MV_KEYS)),
    )


def apply_quotes(rows: list[PositionRow],
                 quote_rows: Iterable[dict[str, Any]]) -> int:
    """把行情快照贴到持仓行上，返回贴上的行数（供 coverage 用）。

    快照里带 ``quote_status``（由 ``data.quote_freshness`` 判定）时一并贴上；
    没带就保持空串——存量调用方不做判定时的行为完全不变。
    """
    index: dict[str, dict[str, Any]] = {}
    for q in quote_rows:
        if not isinstance(q, dict):
            continue
        code = _str(_pick(q, _SYMBOL_KEYS))
        if code:
            index.setdefault(symbol_code(code), q)

    applied = 0
    for row in rows:
        q = index.get(symbol_code(row.symbol))
        if not q:
            continue
        price = _num(_pick(q, _PRICE_KEYS))
        prev = _num(_pick(q, _PREV_KEYS))
        if price is not None:
            row.price = price
            applied += 1
        if prev is not None:
            row.prev_close = prev
        status = _str(_pick(q, ("quote_status", "quoteStatus")))
        if status:
            row.quote_status = status
        quote_day = _str(_pick(q, ("quote_date", "quoteDate")))
        if quote_day:
            row.quote_date = quote_day
    return applied


def _round(value: float | None, digits: int = 2) -> float | None:
    return None if value is None else round(value, digits)


@dataclass
class _Weight:
    symbol: str
    weight_pct: float
    value: float


def build_risk_overview(
    rows: list[PositionRow],
    *,
    source: str,
    quotes_online: bool,
    quotes_error: str | None,
    risk_summary: dict[str, Any] | None,
    now: datetime | None = None,
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """由一份持仓快照 + 一次行情快照算出三项指标。

    :param source: ``live``（券商受控端）/ ``paper``（模拟盘）/ ``none``
    :param quotes_online: 行情链路是否可用（决定今日盈亏能不能算）
    """
    ts = (now or datetime.now()).isoformat(timespec="seconds")
    covered = [r for r in rows if r.price is not None]
    basis = "market_value" if rows and len(covered) == len(rows) else "cost"

    values: list[_Weight] = []
    for row in rows:
        value = row.market_calc_value if row.price is not None else row.cost_value
        if value is None or value <= 0:
            continue
        values.append(_Weight(row.symbol, 0.0, value))
    total = sum(v.value for v in values)

    top: list[dict[str, Any]] = []
    max_symbol: str | None = None
    max_weight: float | None = None
    if total > 0:
        for item in values:
            item.weight_pct = item.value / total * 100
        values.sort(key=lambda v: v.weight_pct, reverse=True)
        max_symbol = values[0].symbol
        max_weight = _round(values[0].weight_pct)
        top = [{"symbol": v.symbol, "weight_pct": _round(v.weight_pct)}
               for v in values[:3]]

    if basis == "market_value":
        basis_note = "按实时市值占比计算"
    elif rows:
        basis_note = "缺少部分现价，按成本价占比计算（非实时市值）"
    else:
        basis_note = "当前没有持仓"

    # --- 今日盈亏 -----------------------------------------------------------
    # 判断顺序很重要：券商快照自带 price / prev_close 时，即使 FQGate 没连上
    # 也能算——不能因为行情链路断开就把已经拿到的真数字丢掉。
    # 时效判定为 stale 的行不参与：停牌 / 废码的「现价 == 昨收」会让当日盈亏
    # 假装成 0，界面上和「今天真的没动」完全分不开。
    pnl_candidates = [r for r in rows
                      if r.price is not None and r.prev_close is not None]
    stale_rows = [r for r in pnl_candidates if r.quote_status == "stale"]
    pnl_rows = [r for r in pnl_candidates if r.quote_status != "stale"]
    if not rows:
        pnl: dict[str, Any] = {"value": None, "pct": None, "covered": 0, "total": 0,
                               "excluded_stale": 0,
                               "reason": "当前没有持仓，无需计算"}
    elif not pnl_candidates and not quotes_online:
        pnl = {
            "value": None, "pct": None, "covered": 0, "total": len(rows),
            "excluded_stale": 0,
            "reason": f"行情不可用，无法计算今日盈亏（{quotes_error or '行情链路未连接'}）",
        }
    elif not pnl_candidates:
        pnl = {"value": None, "pct": None, "covered": 0, "total": len(rows),
               "excluded_stale": 0,
               "reason": "行情已连接，但持仓缺少现价或昨日收盘价，无法计算今日盈亏"}
    elif not pnl_rows:
        pnl = {"value": None, "pct": None, "covered": 0, "total": len(rows),
               "excluded_stale": len(stale_rows),
               "reason": (f"{len(stale_rows)} 只持仓报价停牌/陈旧，今日盈亏不可用"
                          "（停牌股当日变动按 0 处理，不计入合计）")}
    else:
        pnl_value = sum((r.price - r.prev_close) * r.qty for r in pnl_rows)  # type: ignore[operator]
        base = sum(r.prev_close * r.qty for r in pnl_rows)  # type: ignore[operator]
        reason = None
        if len(pnl_rows) != len(rows):
            reason = f"按 {len(pnl_rows)}/{len(rows)} 只有现价与昨收的持仓计算"
            if stale_rows:
                reason += f"；{len(stale_rows)} 只停牌/报价陈旧已排除"
        pnl = {
            "value": _round(pnl_value),
            "pct": _round(pnl_value / base * 100) if base else None,
            "covered": len(pnl_rows),
            "total": len(rows),
            "excluded_stale": len(stale_rows),
            "reason": reason,
        }

    # --- 日内额度 -----------------------------------------------------------
    risk = risk_summary or {}
    cap = _num(risk.get("daily_cap"))
    used = _num(risk.get("used_value")) or 0.0
    remaining = _round(max(cap - used, 0.0)) if cap is not None else None
    used_pct = _round(used / cap * 100) if cap else None
    quota_note = (
        "未配置日内上限（QD_RISK_DAILY_CAP 为空）" if cap is None
        else f"已用 {used:.0f} / 上限 {cap:.0f}"
    )
    if risk.get("dry_run"):
        quota_note += "；当前 dry_run，下单只会被审计，不会真正提交"

    # 模拟盘账户摘要：工作台首屏要同时看到「现金 / 持仓市值 / 总资产 / 今日浮动」。
    # 现金来自本机纸面账本，市值只能按本次行情快照算；缺任一持仓现价时 market_value
    # 返回 None，让界面显示「不可用」，绝不拿成本价冒充市值。
    paper_raw = (extras or {}).get("paper_account")
    paper_account: dict[str, Any] | None = None
    if isinstance(paper_raw, dict):
        cash = _num(paper_raw.get("cash"))
        initial_cash = _num(paper_raw.get("initial_cash"))
        cost_values = [r.cost_value for r in rows if r.cost_value is not None]
        market_values = [r.market_calc_value for r in rows if r.market_calc_value is not None]
        position_cost = (_round(sum(cost_values))
                         if len(cost_values) == len(rows) else None)
        market_value = (_round(sum(market_values))
                        if len(market_values) == len(rows) else None)
        total_asset = (_round(cash + market_value)
                       if cash is not None and market_value is not None else None)
        total_pnl = (_round(total_asset - initial_cash)
                     if total_asset is not None and initial_cash is not None else None)
        paper_account = {
            "cash": _round(cash),
            "initial_cash": _round(initial_cash),
            "position_cost": position_cost,
            "market_value": market_value,
            "total_asset": total_asset,
            "total_pnl": total_pnl,
            "today_pnl": pnl["value"],
            "today_pnl_pct": pnl["pct"],
            "quote_complete": len(market_values) == len(rows),
            "position_count": len(rows),
        }

    return {
        "as_of": ts,
        "source": source if (rows or paper_account is not None) else "none",
        "position_count": len(rows),
        "concentration": {
            "max_symbol": max_symbol,
            "max_weight_pct": max_weight,
            "basis": basis,
            "basis_note": basis_note,
            "top": top,
        },
        "today_pnl": pnl,
        "daily_quota": {
            "dry_run": bool(risk.get("dry_run")),
            "cap": _round(cap),
            "used": _round(used),
            "remaining": remaining,
            "used_pct": used_pct,
            "orders": int(risk.get("orders") or 0),
            "note": quota_note,
        },
        "quotes": {"online": bool(quotes_online), "error": quotes_error},
        **(extras or {}),
        **({"paper_account": paper_account} if paper_account is not None else {}),
    }
