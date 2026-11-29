#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""初始化一套「演示用」本机数据：建议记录 + T+5 结算 + 复盘样本。

用途
----
演示单机版工作台 / 复盘台账 / 信任门槛时，本机常常只有一两条历史建议，
「胜率」「样本」「本周说过 vs 做过」全是空态。这个脚本按天补一批**标记清晰**
的演示建议与结算结果，让页面有内容可讲，同时不碰真实数据。

约束
----
* 只写 advice / advice_outcome 两张表，owner_scope 固定 GUEST（单机）；
* 所有 id 以 ``demo-`` 开头，可用 ``--clean`` 原样删除；
* 默认先备份 sqlite 文件，再写入；``--dry-run`` 只打印将要写什么；
* 不修改持仓、策略、告警，也不伪造委托号。

用法
----
    python scripts/seed_demo_data.py --dry-run
    python scripts/seed_demo_data.py
    python scripts/seed_demo_data.py --clean
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import date, datetime, timedelta

DB_PATH = os.path.expanduser("~/.quant-desk/quant_desk.sqlite3")

# 演示标的：都是本机示例策略里出现过的代码，避免和用户自选股混淆
SYMBOLS = [
    ("600000", 8.5),
    ("600036", 32.0),
    ("600519", 1700.0),
    ("000001", 11.2),
    ("000858", 128.0),
]
SIDES = ["buy", "buy", "sell"]
# 每天 4 条：2 条真执行（可结算）、1 条拒绝、1 条待处理，方便演示「说过 vs 做过」
SLOT_STATUS = ["executed", "executed", "rejected", "proposed"]
THESES = [
    "站上 20 日线且放量，趋势延续",
    "回踩 60 日线不破，缩量止跌",
    "冲高回落跌破 5 日线，先减半仓",
    "行业景气度上修，估值仍在历史中枢下沿",
    "MACD 底背离，等待放量确认",
]
REJECT_REASONS = ["too_expensive", "disagree_logic", "already_bought", "qty_adjusted"]


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _trading_days(days: int) -> list[date]:
    """从今天往前取交易日（跳过周末，不考虑节假日）。"""
    out: list[date] = []
    d = date.today()
    while len(out) < days:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return list(reversed(out))


def build_rows(days: int, seed_today: bool = True) -> tuple[list[dict], list[dict]]:
    advices: list[dict] = []
    outcomes: list[dict] = []
    days_list = _trading_days(days)
    # 演示常常落在周末：节假日也补今天的 3 条，否则「今日复盘」是空卡
    if seed_today and date.today() not in days_list:
        days_list.append(date.today())
    for idx, day in enumerate(days_list):
        # 每天 4 条建议，留给「说过 vs 做过」足够落差
        for slot in range(4):
            serial = idx * 4 + slot
            symbol, base_price = SYMBOLS[serial % len(SYMBOLS)]
            side = SIDES[serial % len(SIDES)]
            status = SLOT_STATUS[slot]
            # 待处理只留最近 3 天：否则演示首页会被几十条「待确认」淹没
            if status == "proposed" and idx < len(days_list) - 3:
                status = "rejected"
            qty = 100 * (1 + serial % 3)
            created = datetime.combine(day, datetime.min.time()).replace(hour=9, minute=35 + slot * 5)
            advice_id = f"demo-adv-{day.strftime('%Y%m%d')}-{slot + 1}"
            advices.append({
                "id": advice_id,
                "created_at": created.isoformat(timespec="seconds"),
                "trade_date": day.isoformat(),
                "symbol": symbol,
                "market": "USHA",
                "side": side,
                "qty": qty,
                "price_ref": round(base_price * (1 + 0.002 * (serial % 5)), 2),
                "stop_loss": round(base_price * 0.97, 2),
                "position_pct": 10.0 if status == "executed" else None,
                "thesis": THESES[serial % len(THESES)],
                "confidence": ["low", "medium", "high"][serial % 3],
                "evidence_json": '{"source": "demo-seed", "note": "演示数据，不是真实建议"}',
                "status": status,
                "decided_at": created.isoformat(timespec="seconds") if status != "proposed" else None,
                "reject_reason": REJECT_REASONS[serial % len(REJECT_REASONS)] if status == "rejected" else None,
                "order_client_id": None,
                "source": "demo-seed",
                "owner_scope": "GUEST",
                "owner_id": "",
            })
            # 只给「已执行」的建议结算，且结算日已过的才写：T+5
            if status == "executed":
                settle = day + timedelta(days=7)
                if settle <= date.today():
                    win = serial % 3 != 0  # 约 2/3 胜率，比 55% 门槛略高，演示"达标"
                    pnl = round(2.4 + (serial % 4) * 0.9, 2) if win else round(-(1.2 + (serial % 3) * 0.8), 2)
                    outcomes.append({
                        "advice_id": advice_id,
                        "settle_date": settle.isoformat(),
                        "horizon_days": 5,
                        "price_at_settle": round(base_price * (1 + pnl / 100), 2),
                        "pnl_pct": pnl,
                        "hit_stop": 0 if win else 1,
                        "outcome": "win" if win else "loss",
                    })
    return advices, outcomes


def backup() -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dst = f"{DB_PATH}.demo-backup-{stamp}"
    shutil.copy2(DB_PATH, dst)
    return dst


ADVICE_COLUMNS = (
    "id", "created_at", "trade_date", "symbol", "market", "side", "qty",
    "price_ref", "stop_loss", "position_pct", "thesis", "confidence",
    "evidence_json", "status", "decided_at", "reject_reason",
    "order_client_id", "source", "owner_scope", "owner_id",
)
OUTCOME_COLUMNS = (
    "advice_id", "settle_date", "horizon_days", "price_at_settle",
    "pnl_pct", "hit_stop", "outcome",
)


def insert_rows(conn: sqlite3.Connection, advices: list[dict], outcomes: list[dict]) -> None:
    sql = f"INSERT OR REPLACE INTO advice ({', '.join(ADVICE_COLUMNS)}) VALUES ({', '.join('?' * len(ADVICE_COLUMNS))})"
    conn.executemany(sql, [tuple(row[c] for c in ADVICE_COLUMNS) for row in advices])
    sql = f"INSERT OR REPLACE INTO advice_outcome ({', '.join(OUTCOME_COLUMNS)}) VALUES ({', '.join('?' * len(OUTCOME_COLUMNS))})"
    conn.executemany(sql, [tuple(row[c] for c in OUTCOME_COLUMNS) for row in outcomes])
    conn.commit()


def clean(conn: sqlite3.Connection) -> int:
    ids = [r[0] for r in conn.execute("SELECT id FROM advice WHERE id LIKE 'demo-%'")]
    if ids:
        conn.executemany("DELETE FROM advice_outcome WHERE advice_id = ?", [(i,) for i in ids])
        conn.executemany("DELETE FROM advice WHERE id = ?", [(i,) for i in ids])
        conn.commit()
    return len(ids)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=20, help="往前铺多少个交易日（默认 20）")
    ap.add_argument("--dry-run", action="store_true", help="只打印计划，不写库")
    ap.add_argument("--clean", action="store_true", help="删除所有 demo- 建议与结算")
    args = ap.parse_args()

    if not os.path.exists(DB_PATH):
        print(f"找不到本机数据库：{DB_PATH}", file=sys.stderr)
        return 2

    conn = _connect()
    if args.clean:
        if args.dry_run:
            n = conn.execute("SELECT COUNT(*) FROM advice WHERE id LIKE 'demo-%'").fetchone()[0]
            print(f"[dry-run] 将清除 {n} 条演示建议（含其结算行）")
            return 0
        n = clean(conn)
        print(f"已清除 {n} 条演示建议（含其结算行）")
        return 0

    advices, outcomes = build_rows(args.days)
    print(f"将写入建议 {len(advices)} 条、结算 {len(outcomes)} 条（db={DB_PATH}）")
    if args.dry_run:
        for row in advices[:4]:
            print("  ", row["id"], row["trade_date"], row["symbol"], row["status"])
        return 0

    dst = backup()
    print("已备份：", dst)
    insert_rows(conn, advices, outcomes)
    total = conn.execute("SELECT COUNT(*) FROM advice WHERE id LIKE 'demo-%'").fetchone()[0]
    settled = conn.execute("SELECT COUNT(*) FROM advice_outcome WHERE advice_id LIKE 'demo-%'").fetchone()[0]
    print(f"写入完成：演示建议 {total} 条，其中已结算 {settled} 条")
    print("提示：桌面端刷新工作台/复盘页即可看到；删除用 --clean。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
