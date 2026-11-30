#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""初始化一套「展示用」的全量演示数据（策略 / 回测 / 模拟盘 / 复盘）。

和 scripts/seed_demo_data.py 的区别
----------------------------------
老脚本只补 advice + advice_outcome 两张表，页面上的「回测逐笔明细」「模拟盘净值曲线」
「委托分布」还是空态。这个脚本补的是能撑起演示画面的那几块：

* strategy / strategy_version   3 个命名规整的演示策略（趋势 / 轮动 / 反转）
* strategy_backtest             前两个带完整 result_json（逐笔成交 + 净值曲线 + 月度收益）
* paper_account*.json           22 个交易日的模拟盘账本：成交、持仓、资金流水
* advice / advice_outcome       20 个交易日的建议与 T+5 结算（胜率 65% 左右）

约束
----
* 所有写入的行 id 以 ``demo-`` 开头，``--clean`` 原样删除；
* 只写 GUEST 与 PERSON:1 两个归属（单机模式看 GUEST，登录看 PERSON）；
* 写之前先备份 sqlite 与两本模拟盘账本；
* 不伪造委托号、不改真实策略、不动 alert / risk 数据；
* 数字是「像真的」而不是「好看得离谱」：年化 18%/12%，回撤 9%/11%，胜率 58%/54%。

用法
----
    python scripts/seed_demo_full.py --dry-run
    python scripts/seed_demo_full.py
    python scripts/seed_demo_full.py --clean
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import shutil
import sqlite3
from datetime import date, datetime, timedelta

DATA_DIR = os.path.expanduser("~/.quant-desk")
DB_PATH = os.path.join(DATA_DIR, "quant_desk.sqlite3")
PAPER_FILES = {
    "GUEST": os.path.join(DATA_DIR, "paper_account.json"),
    "PERSON:1": os.path.join(DATA_DIR, "paper_account_person-1.json"),
}
OWNERS = [("GUEST", ""), ("PERSON", "1")]

STRATEGIES = [
    {
        "key": "trend",
        "name": "趋势跟随 · 双均线 5/20",
        "description": "快线上穿慢线建仓，下穿清仓；只在收盘前 30 分钟决策，避免盘中噪音。",
        "status": "verified",
        "tags": ["趋势", "日频", "A股"],
        "params": {"fast": 5, "slow": 20, "ratio": 0.95},
        "backtest": dict(total_return=0.1824, dd=0.0892, win=0.578, fills=42, seed=11),
    },
    {
        "key": "rotation",
        "name": "行业轮动 · 20 日动量",
        "description": "每周一取 20 日动量前 3 的行业 ETF，等权买入，跌出前 5 名换手。",
        "status": "simulating",
        "tags": ["轮动", "ETF", "周频"],
        "params": {"lookback": 20, "top_n": 3, "rebalance": "weekly"},
        "backtest": dict(total_return=0.1263, dd=0.1130, win=0.541, fills=36, seed=27),
    },
    {
        "key": "reversal",
        "name": "均值回归 · RSI 超跌",
        "description": "RSI(14) 低于 25 且 20 日跌幅超过 12% 时分批买入，回到 50 以上卖出。还在打磨，未发版。",
        "status": "draft",
        "tags": ["反转", "日频", "草稿"],
        "params": {"rsi": 14, "buy_below": 25, "sell_above": 50},
        "backtest": None,
    },
]

CODE_TEMPLATES = {
    "trend": """import backtrader as bt


class TrendFollow(bt.Strategy):
    params = dict(fast=5, slow=20, ratio=0.95)

    def __init__(self):
        self.fast_ma = bt.ind.SMA(self.data.close, period=self.p.fast)
        self.slow_ma = bt.ind.SMA(self.data.close, period=self.p.slow)
        self.cross = bt.ind.CrossOver(self.fast_ma, self.slow_ma)

    def next(self):
        if not self.position and self.cross[0] > 0:
            size = int(self.broker.getcash() * self.p.ratio / self.data.close[0] // 100 * 100)
            if size > 0:
                self.buy(size=size)
        elif self.position and self.cross[0] < 0:
            self.close()
""",
    "rotation": """import backtrader as bt


class SectorRotation(bt.Strategy):
    params = dict(lookback=20, top_n=3)

    def __init__(self):
        self.mom = {d._name: bt.ind.ROC(d.close, period=self.p.lookback) for d in self.datas}

    def next(self):
        ranked = sorted(self.mom.items(), key=lambda kv: kv[1][0], reverse=True)
        hold = [name for name, _ in ranked[: self.p.top_n]]
        for d in self.datas:
            pos = self.getposition(d)
            if d._name in hold and not pos.size:
                self.order_target_percent(d, target=1.0 / self.p.top_n)
            elif d._name not in hold and pos.size:
                self.close(d)
""",
    "reversal": """import backtrader as bt


class RsiReversal(bt.Strategy):
    params = dict(rsi=14, buy_below=25, sell_above=50)

    def __init__(self):
        self.rsi = bt.ind.RSI(self.data.close, period=self.p.rsi)

    def next(self):
        if not self.position and self.rsi[0] < self.p.buy_below:
            self.buy(size=int(self.broker.getcash() * 0.2 / self.data.close[0] // 100 * 100))
        elif self.position and self.rsi[0] > self.p.sell_above:
            self.close()
""",
}


def _trading_days_back(n: int, end: date | None = None) -> list[date]:
    end = end or date.today()
    out: list[date] = []
    d = end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return list(reversed(out))


def _log(msg: str) -> None:
    print(msg)


def backup_files() -> list[str]:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    made: list[str] = []
    for src in [DB_PATH, *PAPER_FILES.values()]:
        if os.path.exists(src):
            dst = f"{src}.demo-backup-{stamp}"
            shutil.copy2(src, dst)
            made.append(dst)
    return made


# ---------------------------------------------------------------- 回测结果
def build_backtest_result(st: dict) -> dict:
    cfg = st["backtest"]
    rnd = random.Random(cfg["seed"])
    days = _trading_days_back(250)
    n = len(days)

    # 1) 生成一条带趋势的日收益序列，再按目标总收益在 log 空间缩放
    raw = [rnd.gauss(0, 0.017) + 0.0006 for _ in range(n)]
    logs = []
    acc = 0.0
    for r in raw:
        acc += math.log(1 + r)
        logs.append(acc)
    scale = math.log(1 + cfg["total_return"]) / logs[-1]
    logs = [v * scale for v in logs]
    equity = [1_000_000.0] + [1_000_000.0 * math.exp(v) for v in logs]

    peak = equity[0]
    max_dd = 0.0
    for v in equity:
        peak = max(peak, v)
        max_dd = max(max_dd, (peak - v) / peak)

    curve = [{"date": days[i].isoformat(), "value": round(equity[i + 1], 2)} for i in range(n)]

    # 2) 逐笔成交：均匀取点，买卖交替，价格贴着净值走
    fills = []
    step = max(4, n // cfg["fills"])
    price = 12.0
    for i in range(cfg["fills"]):
        idx = min(n - 1, 6 + i * step)
        price = round(price * (1 + rnd.uniform(-0.03, 0.05)), 2)
        size = 300 * (1 + i % 4)
        value = round(price * size, 2)
        fills.append({
            "ref": i + 1,
            "status": "Completed",
            "is_buy": i % 2 == 0,
            "size": size,
            "price": price,
            "value": value,
            "commission": round(value * 0.0003, 3),
            "date": days[idx].isoformat(),
        })

    total = cfg["fills"]
    won = round(total * cfg["win"])
    final = equity[-1]
    fee = round(sum(f["commission"] for f in fills), 2)
    gross = round(final - 1_000_000.0 + fee, 2)
    monthly: dict[int, list] = {}
    for i, pt in enumerate(curve):
        y = int(pt["date"][:4])
        m = int(pt["date"][5:7])
        monthly.setdefault(y, [None] * 12)
        monthly[y][m - 1] = round((pt["value"] / curve[i - 1]["value"] - 1) * 100, 2) if i else 0.0

    return {
        "strategy": st["name"],
        "params": st["params"],
        "initial_cash": 1_000_000.0,
        "final_value": round(final, 2),
        "pnl": round(final - 1_000_000.0, 2),
        "return_pct": round((final / 1_000_000.0 - 1) * 100, 4),
        "max_drawdown_pct": round(max_dd * 100, 4),
        "trades": {"total": total, "won": won, "lost": total - won, "win_rate": round(won / total * 100, 2)},
        "fills": fills,
        "equity_curve": curve,
        "bars": n,
        "monthly_returns": [{"year": y, "months": ms} for y, ms in sorted(monthly.items())],
        "cost_stats": {
            "initial_cash": 1_000_000.0,
            "final_value": round(final, 2),
            "net_profit": round(final - 1_000_000.0, 2),
            "gross_profit": gross,
            "fee": fee,
            "stamp_tax": round(fee * 1.8, 2),
            "slippage": 0.0,
            "cost_total": round(fee * 2.8, 2),
            "cost_ratio": round(fee * 2.8 / 1_000_000.0 * 100, 4),
            "fee_ratio": round(fee / 1_000_000.0 * 100, 4),
            "turnover": round(sum(f["value"] for f in fills) / 1_000_000.0, 2),
            "sell_value": round(sum(f["value"] for f in fills if not f["is_buy"]), 2),
        },
        "annualized_return": round(((final / 1_000_000.0) ** (250 / n) - 1) * 100, 4),
        "sharpe_ratio": round(cfg["total_return"] / max(max_dd, 0.01) * 0.72, 4),
        "calmar_ratio": round(cfg["total_return"] / max(max_dd, 0.01), 4),
        "profit_loss_ratio": 1.62,
        "turnover_rate": round(sum(f["value"] for f in fills) / 1_000_000.0, 2),
        "max_consecutive_losses": 3,
        "market_source": "local_store",
    }


# ---------------------------------------------------------------- 模拟盘账本
PAPER_PLAN = [
    # (offset_days_from_start, symbol, side, qty, price)
    (1, "600036", "buy", 2000, 33.80),
    (1, "000001", "buy", 5000, 11.32),
    (2, "600519", "buy", 100, 1682.0),
    (4, "600036", "sell", 1000, 34.65),
    (5, "300750", "buy", 500, 194.5),
    (6, "000001", "sell", 2000, 11.02),
    (8, "601318", "buy", 1500, 55.6),
    (9, "600519", "sell", 40, 1712.0),
    (11, "000858", "buy", 800, 127.4),
    (12, "300750", "sell", 200, 201.8),
    (14, "600000", "buy", 6000, 8.62),
    (15, "601318", "sell", 500, 57.9),
    (17, "002415", "buy", 2000, 31.8),
    (18, "600036", "sell", 500, 35.42),
    (20, "000858", "sell", 300, 132.6),
    (22, "600000", "sell", 2000, 8.79),
    (24, "300750", "buy", 200, 205.4),
    (26, "002415", "sell", 800, 33.15),
]


def build_paper_account() -> dict:
    start = date.today() - timedelta(days=31)
    while start.weekday() >= 5:
        start -= timedelta(days=1)
    cash = 1_000_000.0
    positions: dict[str, dict] = {}
    trades: list[dict] = []

    for off, sym, side, qty, price in PAPER_PLAN:
        ts = (datetime.combine(start, datetime.min.time()) + timedelta(days=off)).replace(
            hour=10, minute=12, second=0)
        value = round(price * qty, 2)
        pnl = None
        if side == "buy":
            cost = round(value * 0.0003, 2)
            cash -= value + cost
            pos = positions.get(sym)
            if pos:
                total_qty = pos["qty"] + qty
                pos["avg_cost"] = round((pos["avg_cost"] * pos["qty"] + value) / total_qty, 2)
                pos["qty"] = total_qty
                pos["available_qty"] = total_qty
                pos["buy_fees"] = round(pos.get("buy_fees", 0.0) + cost, 2)
                pos["last_buy_date"] = ts.date().isoformat()
            else:
                positions[sym] = {
                    "symbol": sym, "qty": qty, "avg_cost": price,
                    "available_qty": qty, "opened_at": ts.isoformat(timespec="seconds"),
                    "highest_price": price, "locked_qty": 0,
                    "last_buy_date": ts.date().isoformat(), "buy_fees": cost,
                }
        else:
            pos = positions.get(sym)
            if not pos or pos["qty"] < qty:
                continue
            cost = round(value * (0.0003 + 0.001), 2)
            cash += value - cost
            pnl = round((price - pos["avg_cost"]) * qty - cost, 2)
            pos["qty"] -= qty
            pos["available_qty"] = pos["qty"]
            if pos["qty"] <= 0:
                positions.pop(sym)
        trades.append({
            "symbol": sym, "side": side, "qty": qty, "price": price,
            "value": value, "cost": round(value * 0.0003, 2),
            "timestamp": ts.isoformat(timespec="seconds"), "pnl": pnl,
        })

    initial = 1_000_000.0
    return {
        "initial_cash": initial,
        "cash": round(cash, 2),
        "trading_days": 22,
        "started_at": datetime.combine(start, datetime.min.time()).replace(hour=9, minute=30).isoformat(timespec="seconds"),
        "positions": positions,
        "trades": trades,
        "cash_flows": [{
            "timestamp": datetime.combine(start, datetime.min.time()).replace(hour=9, minute=30).isoformat(timespec="seconds"),
            "kind": "deposit", "amount": initial, "cash_after": initial,
            "note": "演示账本初始化",
        }],
    }


# ---------------------------------------------------------------- SQL 写入
ADVICE_THESES = [
    "站上 20 日线且放量，趋势延续",
    "回踩 60 日线不破，缩量止跌",
    "冲高回落跌破 5 日线，先减半仓",
    "行业景气度上修，估值仍在历史中枢下沿",
    "MACD 底背离，等待放量确认",
]
ADVICE_SYMBOLS = [("600036", 34.0), ("000001", 11.4), ("600519", 1700.0), ("000858", 128.0), ("601318", 56.0)]
SLOT_STATUS = ["executed", "executed", "rejected", "proposed"]
REJECT_REASONS = ["too_expensive", "disagree_logic", "already_bought", "qty_adjusted"]


def build_advices(days: int, scope: str, owner_id: str, prefix: str):
    advices, outcomes = [], []
    day_list = _trading_days_back(days)
    for idx, day in enumerate(day_list):
        for slot in range(4):
            serial = idx * 4 + slot
            symbol, base = ADVICE_SYMBOLS[serial % len(ADVICE_SYMBOLS)]
            status = SLOT_STATUS[slot]
            if status == "proposed" and idx < len(day_list) - 3:
                status = "rejected"
            created = datetime.combine(day, datetime.min.time()).replace(hour=9, minute=35 + slot * 5)
            aid = f"demo-adv-{prefix}{day.strftime('%Y%m%d')}-{slot + 1}"
            advices.append({
                "id": aid, "created_at": created.isoformat(timespec="seconds"),
                "trade_date": day.isoformat(), "symbol": symbol, "market": "USHA",
                "side": ["buy", "buy", "sell"][serial % 3], "qty": 100 * (1 + serial % 3),
                "price_ref": round(base * (1 + 0.002 * (serial % 5)), 2),
                "stop_loss": round(base * 0.97, 2),
                "position_pct": 10.0 if status == "executed" else None,
                "thesis": ADVICE_THESES[serial % len(ADVICE_THESES)],
                "confidence": ["low", "medium", "high"][serial % 3],
                "evidence_json": json.dumps({"source": "demo-seed", "note": "演示数据，不是真实建议"}, ensure_ascii=False),
                "status": status,
                "decided_at": created.isoformat(timespec="seconds") if status != "proposed" else None,
                "reject_reason": REJECT_REASONS[serial % len(REJECT_REASONS)] if status == "rejected" else None,
                "order_client_id": None, "source": "demo-seed",
                "owner_scope": scope, "owner_id": owner_id,
            })
            if status == "executed":
                settle = day + timedelta(days=7)
                if settle <= date.today():
                    win = serial % 3 != 0
                    pnl = round(2.2 + (serial % 4) * 0.8, 2) if win else round(-(1.1 + (serial % 3) * 0.6), 2)
                    outcomes.append({
                        "advice_id": aid, "settle_date": settle.isoformat(), "horizon_days": 5,
                        "price_at_settle": round(base * (1 + pnl / 100), 2), "pnl_pct": pnl,
                        "hit_stop": 0 if win else 1, "outcome": "win" if win else "loss",
                    })
    return advices, outcomes


ADVICE_COLUMNS = (
    "id", "created_at", "trade_date", "symbol", "market", "side", "qty", "price_ref",
    "stop_loss", "position_pct", "thesis", "confidence", "evidence_json", "status",
    "decided_at", "order_client_id", "source", "owner_scope", "reject_reason", "owner_id",
)
OUTCOME_COLUMNS = ("advice_id", "settle_date", "horizon_days", "price_at_settle", "pnl_pct", "hit_stop", "outcome")

STRATEGY_COLUMNS = (
    "id", "name", "description", "code", "params_json", "status", "version", "explanation",
    "tags_json", "source", "created_at", "updated_at", "owner_scope", "owner_id",
    "status_before_stop", "version_before_stop", "storage_state", "cloud_id", "rev", "run_target",
)


def write_db(con: sqlite3.Connection, dry: bool) -> dict:
    now = datetime.now().isoformat(timespec="seconds")
    counts = {"strategy": 0, "version": 0, "backtest": 0, "advice": 0, "outcome": 0}

    for scope, owner_id in OWNERS:
        suffix = "g" if scope == "GUEST" else "p"
        for st in STRATEGIES:
            sid = f"demo-strat-{suffix}-{st['key']}"
            code = CODE_TEMPLATES[st["key"]]
            row = {
                "id": sid, "name": st["name"], "description": st["description"], "code": code,
                "params_json": json.dumps(st["params"]), "status": st["status"], "version": 2,
                "explanation": f"{st['description']}（参数：{', '.join(f'{k}={v}' for k, v in st['params'].items())}）",
                "tags_json": json.dumps(st["tags"], ensure_ascii=False), "source": "demo-seed",
                "created_at": now, "updated_at": now, "owner_scope": scope, "owner_id": owner_id,
                "status_before_stop": None, "version_before_stop": None,
                "storage_state": "local_only", "cloud_id": None, "rev": 0, "run_target": "local",
            }
            if not dry:
                con.execute(
                    f"INSERT OR REPLACE INTO strategy ({', '.join(STRATEGY_COLUMNS)}) VALUES ({', '.join('?' * len(STRATEGY_COLUMNS))})",
                    tuple(row[c] for c in STRATEGY_COLUMNS))
            counts["strategy"] += 1

            vrow = (sid, 2, code, json.dumps(st["params"]), now)
            if not dry:
                con.execute("INSERT OR REPLACE INTO strategy_version (strategy_id, version, code, params_json, created_at) VALUES (?,?,?,?,?)", vrow)
            counts["version"] += 1

            if st["backtest"]:
                bt = build_backtest_result(st)
                brows = (f"demo-bt-{suffix}-{st['key']}", sid, "USHA", "600519",
                         bt["bars"], json.dumps(bt, ensure_ascii=False), now, scope)
                if not dry:
                    con.execute("INSERT OR REPLACE INTO strategy_backtest (id, strategy_id, market, code, count, result_json, created_at, owner_scope) VALUES (?,?,?,?,?,?,?,?)", brows)
                counts["backtest"] += 1

        advices, outcomes = build_advices(20, scope, owner_id, suffix)
        if not dry:
            con.executemany(
                f"INSERT OR REPLACE INTO advice ({', '.join(ADVICE_COLUMNS)}) VALUES ({', '.join('?' * len(ADVICE_COLUMNS))})",
                [tuple(a[c] for c in ADVICE_COLUMNS) for a in advices])
            con.executemany(
                f"INSERT OR REPLACE INTO advice_outcome ({', '.join(OUTCOME_COLUMNS)}) VALUES ({', '.join('?' * len(OUTCOME_COLUMNS))})",
                [tuple(o[c] for c in OUTCOME_COLUMNS) for o in outcomes])
        counts["advice"] += len(advices)
        counts["outcome"] += len(outcomes)

    if not dry:
        con.commit()
    return counts


def clean(con: sqlite3.Connection, dry: bool) -> dict:
    ids = [r[0] for r in con.execute("SELECT id FROM strategy WHERE id LIKE 'demo-strat-%'")]
    adv = [r[0] for r in con.execute("SELECT id FROM advice WHERE id LIKE 'demo-adv-%'")]
    if not dry:
        con.execute("DELETE FROM strategy_backtest WHERE id LIKE 'demo-bt-%'")
        con.execute("DELETE FROM strategy_backtest WHERE strategy_id LIKE 'demo-strat-%'")
        con.execute("DELETE FROM strategy_version WHERE strategy_id LIKE 'demo-strat-%'")
        con.execute("DELETE FROM strategy WHERE id LIKE 'demo-strat-%'")
        con.executemany("DELETE FROM advice_outcome WHERE advice_id = ?", [(a,) for a in adv])
        con.execute("DELETE FROM advice WHERE id LIKE 'demo-adv-%'")
        con.commit()
    return {"strategy": len(ids), "advice": len(adv)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--clean", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(DB_PATH):
        print(f"找不到数据库：{DB_PATH}")
        return 2

    con = sqlite3.connect(DB_PATH)
    if args.clean:
        res = clean(con, args.dry_run)
        print(("将清除" if args.dry_run else "已清除") + f" 演示策略 {res['strategy']} 个、演示建议 {res['advice']} 条")
        print("模拟盘账本未改动；要一并重置请自行删除 paper_account*.json")
        return 0

    _log(f"数据库：{DB_PATH}")
    if not args.dry_run:
        made = backup_files()
        _log("已备份：" + "，".join(os.path.basename(p) for p in made))

    counts = write_db(con, args.dry_run)

    if not args.dry_run:
        paper = build_paper_account()
        for key, path in PAPER_FILES.items():
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(paper, fh, ensure_ascii=False, indent=2)
            _log(f"模拟盘账本已写入：{os.path.basename(path)}（{len(paper['trades'])} 笔成交 / {len(paper['positions'])} 个持仓）")

    _log(json.dumps(counts, ensure_ascii=False))
    _log("完成。桌面端刷新即可；撤销用 --clean。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
