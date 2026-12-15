"""本地数据仓：日线缓存、缺口与质量事件。

P2 的定位是「断网也能复现」：回测优先读本地仓，在线回测成功后写穿本地仓；
实盘仍走实时网关，不吃缓存（避免拿旧价出信号）。

只存事实与带规则版本的派生结果：复权因子、涨停池等在 ``data/derive.py``
计算，结果落 ``data_derived``，规则版本进主键。复权口径进日线主键
（``symbol, date, adjust``），不同口径不允许混存——混存后回测数字对不上，
比缺数据更危险。
"""
from __future__ import annotations

import copy
import json
import re
import sqlite3
import time
import uuid
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from ..trading_calendar import normalize_calendar_day
from .schema import ensure_data_tables

__all__ = ["DataStore", "canonical_symbol", "normalize_bar_rows"]


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


_SYMBOL_RE = re.compile(
    r"^(?:(USHA|USZA|USHB|USZB|XSHG|XSHE|XBEI|SH|SZ|BJ|SS))?"
    r"([0-9]{6})"
    r"(?:(SH|SZ|BJ|SS|XSHG|XSHE|XBEI))?$"
)
_PREFIX_MARKET = {
    "USHA": "USHA", "XSHG": "USHA", "SH": "USHA",
    "USZA": "USZA", "XSHE": "USZA", "SZ": "USZA",
    "USHB": "USHB", "XBEI": "USHB", "BJ": "USHB", "USZB": "USZB",
}
_SUFFIX_MARKET = {
    "SH": "USHA", "SS": "USHA", "XSHG": "USHA",
    "SZ": "USZA", "XSHE": "USZA",
    "BJ": "USHB", "XBEI": "USHB",
}


def _market_of(code: str) -> str:
    if code.startswith("920") or code[0] in ("4", "8"):
        return "USHB"
    if code[0] in ("5", "6", "9"):
        return "USHA"
    return "USZA"


def canonical_symbol(symbol: str) -> str:
    """标的统一成 ``USHA600000``：去点、去空格、大写、补市场前缀。

    库里只认一种写法，否则 ``USHA.600000`` 与 ``600000`` 会各存一份，
    覆盖率永远对不上。ETF 常写成 ``510300.SH`` / ``159915.SZ``，也要落到
    ``USHA510300`` / ``USZA159915``，不能把后缀留进代码。
    """
    text = str(symbol or "").strip().upper().replace(".", "").replace("_", "")
    if not text:
        return ""
    match = _SYMBOL_RE.fullmatch(text)
    if not match:
        return text
    prefix, code, suffix = match.groups()
    if prefix:
        market = _PREFIX_MARKET[prefix]
        if suffix and _SUFFIX_MARKET[suffix] != market:
            return text
        return market + code
    if suffix:
        market = _SUFFIX_MARKET[suffix]
        if _market_of(code) != market:
            return text
        return market + code
    return _market_of(code) + code


def _date_of(row: dict[str, Any]) -> str:
    raw = row.get("date") or row.get("day") or row.get("time") \
        or row.get("datetime") or row.get("Date") or ""
    text = str(raw).strip().replace("/", "-")
    return text[:10]


def _num(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_bar_rows(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """把 FQGate/兜底端的 K 线统一成入库形状；缺日期或收盘价的行直接丢弃。"""
    out: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        date = _date_of(row)
        close = _num(row.get("close"))
        if not date or close is None:
            continue
        out.append({
            "date": date,
            "open": _num(row.get("open")),
            "high": _num(row.get("high")),
            "low": _num(row.get("low")),
            "close": close,
            "volume": _num(row.get("volume")),
            "amount": _num(row.get("amount")),
        })
    out.sort(key=lambda r: r["date"])
    return out


class DataStore:
    """与 ``StrategyStore`` 同一套约定：复用主库、单连接、同步 API。"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        ensure_data_tables(self._conn)
        # 派生行短期缓存：实盘每个 tick 都会读同一批线，不能反复扫表。
        # 写入派生结果时整体失效，避免读到旧规则/旧 K 线。
        self._derived_cache: dict[tuple, tuple[float, list[dict[str, Any]]]] = {}

    def close(self) -> None:
        self._derived_cache.clear()
        self._conn.close()

    # --- 日线 ---------------------------------------------------------------

    def upsert_bars(self, symbol: str, rows: Iterable[dict[str, Any]], *,
                    adjust: str = "none", source: str = "") -> int:
        """按 (symbol,date,adjust) 幂等写入；返回实际写入行数。"""
        sym = canonical_symbol(symbol)
        if not sym:
            return 0
        bars = normalize_bar_rows(rows)
        if not bars:
            return 0
        ingest = _now()
        self._conn.executemany(
            """
            INSERT INTO bar_daily
                (symbol, date, adjust, open, high, low, close, volume, amount,
                 source, ingested_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(symbol, date, adjust) DO UPDATE SET
                open=excluded.open, high=excluded.high, low=excluded.low,
                close=excluded.close, volume=excluded.volume,
                amount=excluded.amount, source=excluded.source,
                ingested_at=excluded.ingested_at
            """,
            [(sym, b["date"], adjust, b["open"], b["high"], b["low"],
              b["close"], b["volume"], b["amount"], source or "unknown", ingest)
             for b in bars])
        self._conn.commit()
        return len(bars)

    def bars(self, symbol: str, *, count: int = 250,
             adjust: str = "none") -> list[dict[str, Any]]:
        """取最近 count 根，按日期升序返回（与 FQGate klines 同形状）。"""
        sym = canonical_symbol(symbol)
        if not sym:
            return []
        limit = max(1, min(int(count or 250), 10000))
        rows = self._conn.execute(
            "SELECT date, open, high, low, close, volume, amount "
            "FROM bar_daily WHERE symbol=? AND adjust=? "
            "ORDER BY date DESC LIMIT ?",
            (sym, adjust, limit)).fetchall()
        return [dict(r) for r in reversed(rows)]

    def coverage(self, *, adjust: str | None = "none") -> list[dict[str, Any]]:
        """每个已缓存标的的覆盖区间与条数；``adjust=None`` 表示不区分复权口径。"""
        if adjust is None:
            rows = self._conn.execute(
                "SELECT symbol, adjust, COUNT(*) AS bars, MIN(date) AS start_date, "
                "MAX(date) AS end_date, MAX(ingested_at) AS last_ingested "
                "FROM bar_daily GROUP BY symbol, adjust ORDER BY end_date DESC").fetchall()
        else:
            rows = self._conn.execute(
                "SELECT symbol, adjust, COUNT(*) AS bars, MIN(date) AS start_date, "
                "MAX(date) AS end_date, MAX(ingested_at) AS last_ingested "
                "FROM bar_daily WHERE adjust=? "
                "GROUP BY symbol, adjust ORDER BY end_date DESC",
                (adjust,)).fetchall()
        return [{
            "symbol": r["symbol"], "adjust": r["adjust"], "bars": int(r["bars"]),
            "startDate": r["start_date"], "endDate": r["end_date"],
            "lastIngested": r["last_ingested"],
        } for r in rows]

    def summary(self, *, adjust: str | None = "none") -> dict[str, Any]:
        if adjust is None:
            row = self._conn.execute(
                "SELECT COUNT(DISTINCT symbol) AS symbols, COUNT(*) AS bars, "
                "MIN(date) AS start_date, MAX(date) AS end_date, "
                "MAX(ingested_at) AS last_ingested FROM bar_daily").fetchone()
        else:
            row = self._conn.execute(
                "SELECT COUNT(DISTINCT symbol) AS symbols, COUNT(*) AS bars, "
                "MIN(date) AS start_date, MAX(date) AS end_date, "
                "MAX(ingested_at) AS last_ingested "
                "FROM bar_daily WHERE adjust=?", (adjust,)).fetchone()
        return {
            "symbols": int(row["symbols"] or 0),
            "bars": int(row["bars"] or 0),
            "startDate": row["start_date"],
            "endDate": row["end_date"],
            "lastIngested": row["last_ingested"],
            "adjust": adjust or "all",
        }

    def has_enough(self, symbol: str, count: int, *, adjust: str = "none") -> bool:
        sym = canonical_symbol(symbol)
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM bar_daily WHERE symbol=? AND adjust=?",
            (sym, adjust)).fetchone()
        return int(row["n"] or 0) >= int(count or 1)

    # --- 交易日历 -----------------------------------------------------------

    def upsert_trading_calendar(self, days: Any, *, source: str,
                                market: str = "CN") -> int:
        """写入交易日历快照（幂等）。返回实际写进去的天数。

        只收能解析成 ISO 日期的值：网关可能给 ``20260101``、也可能给带时间的字符串，
        认不出的直接丢，不猜——一条错日期会让缺口判定把整段历史判成缺失。
        """
        normalized = sorted({iso for iso in (normalize_calendar_day(day) for day in days or ())
                             if iso})
        if not normalized:
            return 0
        stamp = _now()
        self._conn.executemany(
            """INSERT INTO trading_calendar (day, market, source, updated_at)
               VALUES (?, ?, ?, ?)
               ON CONFLICT(day, market) DO UPDATE SET
                 source=excluded.source, updated_at=excluded.updated_at""",
            [(day, str(market or "CN"), str(source or ""), stamp) for day in normalized])
        self._conn.commit()
        return len(normalized)

    def trading_calendar_days(self, *, start: str | None = None,
                              end: str | None = None,
                              market: str = "CN") -> list[str]:
        """本机日历快照里的交易日（升序）。空表示还没同步过，不代表没有交易日。"""
        clauses = ["market=?"]
        args: list[Any] = [str(market or "CN")]
        if start:
            clauses.append("day>=?")
            args.append(str(start)[:10])
        if end:
            clauses.append("day<=?")
            args.append(str(end)[:10])
        rows = self._conn.execute(
            "SELECT day FROM trading_calendar WHERE " + " AND ".join(clauses)
            + " ORDER BY day", args).fetchall()
        return [str(r["day"]) for r in rows]

    def trading_calendar_status(self, *, market: str = "CN") -> dict[str, Any]:
        """快照概况：有多少天、从哪天到哪天、最后写入时间与来源。没有快照时全空。

        来源按行统计：两次同步的区间不同时，快照里可能同时存在网关日历与指数反推的
        日期，这时 ``sources`` 会给出两条，``source`` 只取天数多的那条——别把它当成
        「整份快照都是这个来源」。
        """
        row = self._conn.execute(
            """SELECT COUNT(*) AS n, MIN(day) AS first_day, MAX(day) AS last_day,
                      MAX(updated_at) AS updated_at
                 FROM trading_calendar WHERE market=?""",
            (str(market or "CN"),)).fetchone()
        count = int(row["n"] or 0) if row else 0
        if not count:
            return {"days": 0, "firstDay": None, "lastDay": None,
                    "updatedAt": None, "source": None, "sources": []}
        rows = self._conn.execute(
            """SELECT source, COUNT(*) AS n FROM trading_calendar WHERE market=?
                GROUP BY source ORDER BY n DESC, source""",
            (str(market or "CN"),)).fetchall()
        sources = [{"source": str(r["source"] or ""), "days": int(r["n"] or 0)}
                   for r in rows]
        return {
            "days": count,
            "firstDay": row["first_day"],
            "lastDay": row["last_day"],
            "updatedAt": row["updated_at"],
            "source": sources[0]["source"] if sources else None,
            "sources": sources,
        }

    def calendar_dates(self, *, start: str | None = None, end: str | None = None,
                       adjust: str = "none", limit: int = 20000) -> list[str]:
        """「哪天应该有行情」的参照：优先本机日历快照，没有快照时退回日线并集。

        快照来自网关交易日历，休市日是明确的；退回并集时，单只股票停牌造成的空档
        会表现为该股自己的缺口，不会被误判为「历史不足」——但整段休市期只靠并集
        看不出来，所以能同步就该同步。
        """
        snapshot = self.trading_calendar_days(start=start, end=end)
        if snapshot:
            return snapshot[:max(1, min(int(limit), 20000))]
        clauses = ["adjust=?"]
        args: list[Any] = [adjust]
        if start:
            clauses.append("date>=?")
            args.append(str(start)[:10])
        if end:
            clauses.append("date<=?")
            args.append(str(end)[:10])
        args.append(max(1, min(int(limit), 20000)))
        rows = self._conn.execute(
            "SELECT DISTINCT date FROM bar_daily WHERE " + " AND ".join(clauses)
            + " ORDER BY date LIMIT ?", args).fetchall()
        return [str(r["date"]) for r in rows]

    def missing_dates(self, symbol: str, *, start: str, end: str,
                      adjust: str = "none", limit: int = 200) -> list[str]:
        """标的在 [start, end] 内"日历上有、自己没有"的日期（升序，最多 limit 个）。

        参照 ``calendar_dates``：有快照就用快照（休市日不算缺口），没快照退回日线并集。
        停牌日同样会在这里出现——这份清单回答的是"数据有没有断"，不是"股票停没停"。
        """
        sym = canonical_symbol(symbol)
        if not sym or not start or not end:
            return []
        expected = self.calendar_dates(start=start, end=end, adjust=adjust)
        if not expected:
            return []
        rows = self._conn.execute(
            "SELECT DISTINCT date FROM bar_daily WHERE symbol=? AND adjust=?"
            " AND date BETWEEN ? AND ?",
            (sym, adjust, str(start)[:10], str(end)[:10])).fetchall()
        have = {str(r["date"]) for r in rows}
        cap = max(1, min(int(limit), 2000))
        return [day for day in expected if day not in have][:cap]

    # --- 复权因子 -----------------------------------------------------------

    def upsert_adj_factors(self, symbol: str, rows: Iterable[dict[str, Any]], *,
                           source: str = "derived") -> int:
        """按 (symbol,date) 幂等写复权因子；非正因子与缺日期的行丢弃。

        因子单独成表而不是塞进 ``bar_daily``：日线可以有多种复权口径并存，
        因子是其中唯一的事实，口径换算（前/后复权）都由它推出来。
        """
        sym = canonical_symbol(symbol)
        if not sym:
            return 0
        items: list[tuple[str, str, float, str]] = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            date_text = str(row.get("date") or row.get("asOf") or "")[:10]
            value = _num(row.get("cumulative") if row.get("cumulative") is not None
                         else row.get("factor"))
            if not date_text or value is None or value <= 0:
                continue
            items.append((sym, date_text, float(value),
                          str(row.get("source") or source)))
        if not items:
            return 0
        self._conn.executemany(
            """
            INSERT INTO adj_factor (symbol, date, factor, source)
            VALUES (?,?,?,?)
            ON CONFLICT(symbol, date) DO UPDATE SET
                factor=excluded.factor, source=excluded.source
            """, items)
        self._conn.commit()
        return len(items)

    def adj_factors(self, symbol: str, *, start: str | None = None,
                    end: str | None = None, limit: int = 5000) -> list[dict[str, Any]]:
        sym = canonical_symbol(symbol)
        if not sym:
            return []
        clauses = ["symbol=?"]
        args: list[Any] = [sym]
        if start:
            clauses.append("date>=?")
            args.append(str(start)[:10])
        if end:
            clauses.append("date<=?")
            args.append(str(end)[:10])
        args.append(max(1, min(int(limit), 20000)))
        rows = self._conn.execute(
            "SELECT date, factor, source FROM adj_factor WHERE "
            + " AND ".join(clauses) + " ORDER BY date LIMIT ?", args).fetchall()
        return [{"date": r["date"], "factor": float(r["factor"]),
                 "source": r["source"]} for r in rows]

    def latest_adj_factor(self, symbol: str) -> float | None:
        sym = canonical_symbol(symbol)
        row = self._conn.execute(
            "SELECT factor FROM adj_factor WHERE symbol=? ORDER BY date DESC LIMIT 1",
            (sym,)).fetchone()
        return float(row["factor"]) if row else None

    def adj_factor_summary(self) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT COUNT(DISTINCT symbol) AS symbols, COUNT(*) AS rows, "
            "MIN(date) AS start_date, MAX(date) AS end_date FROM adj_factor"
        ).fetchone()
        return {
            "symbols": int(row["symbols"] or 0),
            "rows": int(row["rows"] or 0),
            "startDate": row["start_date"],
            "endDate": row["end_date"],
            "capability": "adj.factor",
        }

    # --- 缺口 ---------------------------------------------------------------

    def record_gap(self, symbol: str, capability: str, start_date: str,
                   end_date: str, reason: str) -> dict[str, Any]:
        item = {
            "symbol": canonical_symbol(symbol),
            "capability": capability,
            "startDate": start_date,
            "endDate": end_date,
            "reason": reason,
            "createdAt": _now(),
        }
        self._conn.execute(
            "INSERT INTO data_gap (symbol, capability, start_date, end_date, reason, created_at) "
            "VALUES (?,?,?,?,?,?)",
            (item["symbol"], capability, start_date, end_date, reason,
             item["createdAt"]))
        self._conn.commit()
        return item

    def gaps(self, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM data_gap ORDER BY created_at DESC LIMIT ?",
            (max(1, min(int(limit), 500)),)).fetchall()
        return [{
            "symbol": r["symbol"], "capability": r["capability"],
            "startDate": r["start_date"], "endDate": r["end_date"],
            "reason": r["reason"], "createdAt": r["created_at"],
        } for r in rows]

    # --- 质量事件 -----------------------------------------------------------

    def add_quality_event(self, capability: str, source: str, kind: str, *,
                          symbol: str = "", as_of: str = "",
                          detail: dict[str, Any] | None = None) -> dict[str, Any]:
        item = {
            "id": f"dq-{uuid.uuid4().hex[:10]}",
            "capability": capability,
            "source": source,
            "symbol": canonical_symbol(symbol),
            "asOf": as_of,
            "kind": kind,
            "detail": detail or {},
            "createdAt": _now(),
        }
        self._conn.execute(
            "INSERT INTO data_quality_event "
            "(id, capability_id, source, symbol, as_of, kind, detail_json, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (item["id"], capability, source, item["symbol"], as_of, kind,
             json.dumps(detail or {}, ensure_ascii=False, default=str),
             item["createdAt"]))
        self._conn.commit()
        return item

    def quality_events(self, *, limit: int = 50, kind: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT * FROM data_quality_event"
        args: list[Any] = []
        if kind:
            sql += " WHERE kind=?"
            args.append(kind)
        sql += " ORDER BY created_at DESC LIMIT ?"
        args.append(max(1, min(int(limit), 500)))
        rows = self._conn.execute(sql, args).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                detail = json.loads(r["detail_json"] or "{}")
            except ValueError:
                detail = {}
            out.append({
                "id": r["id"], "capability": r["capability_id"],
                "source": r["source"], "symbol": r["symbol"],
                "asOf": r["as_of"], "kind": r["kind"], "detail": detail,
                "createdAt": r["created_at"],
            })
        return out

    # --- 文件导入（P2b）------------------------------------------------------

    def add_file_dataset(self, *, capability: str, name: str, source_path: str,
                         stored_path: str, format: str, columns: list[str],
                         mapping: dict[str, str], row_count: int,
                         symbol_count: int, start_date: str | None,
                         end_date: str | None, status: str = "ready",
                         error: str = "") -> dict[str, Any]:
        dataset_id = f"ds-{uuid.uuid4().hex[:12]}"
        now = _now()
        self._conn.execute(
            """
            INSERT INTO data_file_dataset
                (id, capability_id, name, source_path, stored_path, format,
                 columns_json, mapping_json, row_count, symbol_count,
                 start_date, end_date, status, error, created_at, updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (dataset_id, capability, name, source_path, stored_path, format,
             json.dumps(columns, ensure_ascii=False),
             json.dumps(mapping, ensure_ascii=False), row_count, symbol_count,
             start_date, end_date, status, error or None, now, now))
        self._conn.commit()
        item = self.file_dataset(dataset_id)
        assert item is not None
        return item

    def add_file_records(self, dataset_id: str, capability: str,
                         records: Iterable[dict[str, Any]]) -> int:
        rows = [(
            capability, dataset_id, canonical_symbol(r.get("symbol", "")),
            str(r.get("asOf") or ""),
            json.dumps(r.get("payload") or {}, ensure_ascii=False, default=str),
        ) for r in records]
        if not rows:
            return 0
        self._conn.executemany(
            "INSERT INTO data_record "
            "(capability_id, dataset_id, symbol, as_of, payload_json) "
            "VALUES (?,?,?,?,?)", rows)
        self._conn.commit()
        return len(rows)

    def file_datasets(self, *, capability: str | None = None,
                      limit: int = 50) -> list[dict[str, Any]]:
        if capability:
            rows = self._conn.execute(
                "SELECT * FROM data_file_dataset WHERE capability_id=? "
                "ORDER BY created_at DESC LIMIT ?",
                (capability, max(1, min(int(limit), 200)))).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM data_file_dataset ORDER BY created_at DESC LIMIT ?",
                (max(1, min(int(limit), 200)),)).fetchall()
        return [self._dataset_dict(r) for r in rows]

    def file_dataset(self, dataset_id: str) -> dict[str, Any] | None:
        row = self._conn.execute(
            "SELECT * FROM data_file_dataset WHERE id=?", (dataset_id,)).fetchone()
        return self._dataset_dict(row) if row else None

    def file_records(self, dataset_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT symbol, as_of, payload_json FROM data_record "
            "WHERE dataset_id=? ORDER BY id LIMIT ?",
            (dataset_id, max(1, min(int(limit), 20000)))).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                payload = json.loads(r["payload_json"] or "{}")
            except ValueError:
                payload = {}
            out.append({"symbol": r["symbol"], "asOf": r["as_of"],
                        "payload": payload})
        return out

    def delete_file_dataset(self, dataset_id: str) -> str | None:
        """删数据集与解析行，返回原文件路径供调用方清理磁盘。"""
        row = self._conn.execute(
            "SELECT stored_path FROM data_file_dataset WHERE id=?",
            (dataset_id,)).fetchone()
        if not row:
            return None
        stored = row["stored_path"]
        self._conn.execute("DELETE FROM data_record WHERE dataset_id=?", (dataset_id,))
        self._conn.execute("DELETE FROM data_file_dataset WHERE id=?", (dataset_id,))
        self._conn.commit()
        return stored

    def file_summary(self) -> dict[str, Any]:
        row = self._conn.execute(
            "SELECT COUNT(*) AS datasets, COALESCE(SUM(row_count),0) AS rows, "
            "COUNT(DISTINCT capability_id) AS capabilities, "
            "MAX(created_at) AS last_imported FROM data_file_dataset").fetchone()
        return {
            "datasets": int(row["datasets"] or 0),
            "rows": int(row["rows"] or 0),
            "capabilities": int(row["capabilities"] or 0),
            "lastImported": row["last_imported"],
        }

    # --- 派生结果（P3）------------------------------------------------------

    def upsert_derived(self, capability: str, rows: Iterable[dict[str, Any]], *,
                       rule_version: str, source: str = "derived") -> int:
        """按 (能力, 标的, 日期, 规则版本) 幂等写入派生结果。

        规则版本进主键：同一日换规则重算不会覆盖旧结果，回测能指定版本复现。
        """
        items = []
        now = _now()
        for row in rows:
            if not isinstance(row, dict):
                continue
            symbol = canonical_symbol(row.get("symbol", ""))
            as_of = str(row.get("date") or row.get("asOf") or "")[:10]
            if not symbol or not as_of:
                continue
            payload = {k: v for k, v in row.items()
                       if k not in ("symbol", "date", "asOf")}
            items.append((capability, symbol, as_of, rule_version, source,
                          json.dumps(payload, ensure_ascii=False, default=str),
                          now))
        if not items:
            return 0
        self._conn.executemany(
            """
            INSERT INTO data_derived
                (capability_id, symbol, as_of, rule_version, source,
                 payload_json, created_at)
            VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(capability_id, symbol, as_of, rule_version) DO UPDATE SET
                source=excluded.source,
                payload_json=excluded.payload_json,
                created_at=excluded.created_at
            """, items)
        self._conn.commit()
        self._derived_cache.clear()
        return len(items)

    def derived_latest(self, capability: str, *,
                       rule_version: str | None = None) -> dict[str, str]:
        """每个标的已派生到的最新日期；增量派生据此只补新日期。"""
        sql = ("SELECT symbol, MAX(as_of) AS latest FROM data_derived "
               "WHERE capability_id=?")
        args: list[Any] = [capability]
        if rule_version:
            sql += " AND rule_version=?"
            args.append(rule_version)
        rows = self._conn.execute(sql + " GROUP BY symbol", args).fetchall()
        return {str(r["symbol"]): str(r["latest"] or "")[:10] for r in rows}

    def derived_rows(self, capability: str, *, as_of: str | None = None,
                     since: str | None = None,
                     symbol: str | None = None, rule_version: str | None = None,
                     limit: int = 200) -> list[dict[str, Any]]:
        sym = canonical_symbol(symbol) if symbol else None
        cap_limit = max(1, min(int(limit), 5000))
        cache_key = (capability, as_of[:10] if as_of else None,
                     since[:10] if since else None,
                     sym, rule_version, cap_limit)
        hit = self._derived_cache.get(cache_key)
        if hit and time.monotonic() - hit[0] < 5.0:
            return copy.deepcopy(hit[1])
        clauses = ["capability_id=?"]
        args: list[Any] = [capability]
        if as_of:
            clauses.append("as_of=?")
            args.append(as_of[:10])
        if since:
            clauses.append("as_of>=?")
            args.append(since[:10])
        if sym:
            clauses.append("symbol=?")
            args.append(sym)
        if rule_version:
            clauses.append("rule_version=?")
            args.append(rule_version)
        args.append(cap_limit)
        rows = self._conn.execute(
            "SELECT * FROM data_derived WHERE " + " AND ".join(clauses)
            + " ORDER BY as_of DESC, symbol LIMIT ?", args).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                payload = json.loads(r["payload_json"] or "{}")
            except ValueError:
                payload = {}
            out.append({
                "capability": r["capability_id"], "symbol": r["symbol"],
                "asOf": r["as_of"], "ruleVersion": r["rule_version"],
                "source": r["source"], "createdAt": r["created_at"],
                "payload": payload,
            })
        if len(self._derived_cache) >= 256:
            self._derived_cache.clear()
        self._derived_cache[cache_key] = (time.monotonic(), out)
        return copy.deepcopy(out)

    def derived_summary(self, capability: str | None = None) -> dict[str, Any]:
        if capability:
            row = self._conn.execute(
                "SELECT COUNT(*) AS rows, COUNT(DISTINCT symbol) AS symbols, "
                "MIN(as_of) AS start_date, MAX(as_of) AS end_date, "
                "MAX(created_at) AS created_at, "
                "(SELECT rule_version FROM data_derived WHERE capability_id=? "
                " ORDER BY created_at DESC, as_of DESC LIMIT 1) AS rule_version "
                "FROM data_derived WHERE capability_id=?",
                (capability, capability)).fetchone()
            caps = 1 if int(row["rows"] or 0) else 0
        else:
            row = self._conn.execute(
                "SELECT COUNT(*) AS rows, COUNT(DISTINCT symbol) AS symbols, "
                "MIN(as_of) AS start_date, MAX(as_of) AS end_date, "
                "MAX(created_at) AS created_at, "
                "(SELECT rule_version FROM data_derived "
                " ORDER BY created_at DESC, as_of DESC LIMIT 1) AS rule_version, "
                "COUNT(DISTINCT capability_id) AS caps FROM data_derived").fetchone()
            caps = int(row["caps"] or 0)
        return {
            "capabilities": caps,
            "rows": int(row["rows"] or 0),
            "symbols": int(row["symbols"] or 0),
            "startDate": row["start_date"],
            "endDate": row["end_date"],
            "ruleVersion": row["rule_version"],
            "createdAt": row["created_at"],
            "capability": capability,
        }

    @staticmethod
    def _dataset_dict(row: sqlite3.Row) -> dict[str, Any]:
        try:
            columns = json.loads(row["columns_json"] or "[]")
        except ValueError:
            columns = []
        try:
            mapping = json.loads(row["mapping_json"] or "{}")
        except ValueError:
            mapping = {}
        return {
            "id": row["id"], "capability": row["capability_id"],
            "name": row["name"], "sourcePath": row["source_path"],
            "format": row["format"], "columns": columns, "mapping": mapping,
            "rowCount": int(row["row_count"] or 0),
            "symbolCount": int(row["symbol_count"] or 0),
            "startDate": row["start_date"], "endDate": row["end_date"],
            "status": row["status"], "error": row["error"] or "",
            "createdAt": row["created_at"], "updatedAt": row["updated_at"],
        }

    # --- 公共研究源 ---------------------------------------------------------
    # 四类能力（财务/预期/公告/估值）共用 research_record：形状差异都在 payload，
    # 拆表只会让「最近一次成功是什么时候」这类查询写四遍。

    def upsert_research(self, capability: str, symbol: str,
                        rows: Iterable[dict[str, Any]], *, source: str) -> int:
        """按 (能力,标的,时点) 幂等写入；缺 ``asOf`` 的行直接跳过（不猜时点）。"""
        sym = canonical_symbol(symbol)
        if not capability or not sym:
            return 0
        now = _now()
        items: list[tuple[Any, ...]] = []
        for row in rows:
            payload = dict(row)
            as_of = str(payload.pop("asOf", "") or "")[:10]
            if not as_of:
                continue
            items.append((capability, sym, as_of,
                          json.dumps(payload, ensure_ascii=False, default=str),
                          source or "unknown", now))
        if not items:
            return 0
        self._conn.executemany(
            """
            INSERT INTO research_record
                (capability_id, symbol, as_of, payload_json, source, fetched_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(capability_id, symbol, as_of) DO UPDATE SET
                payload_json=excluded.payload_json,
                source=excluded.source,
                fetched_at=excluded.fetched_at
            """, items)
        self._conn.commit()
        return len(items)

    def research_rows(self, capability: str, *, symbol: str | None = None,
                      limit: int = 200) -> list[dict[str, Any]]:
        clauses = ["capability_id=?"]
        args: list[Any] = [capability]
        if symbol:
            clauses.append("symbol=?")
            args.append(canonical_symbol(symbol))
        args.append(max(1, min(int(limit), 2000)))
        rows = self._conn.execute(
            "SELECT * FROM research_record WHERE " + " AND ".join(clauses)
            + " ORDER BY as_of DESC LIMIT ?", args).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                payload = json.loads(r["payload_json"] or "{}")
            except ValueError:
                payload = {}
            out.append({
                "capability": r["capability_id"], "symbol": r["symbol"],
                "asOf": r["as_of"], "source": r["source"],
                "fetchedAt": r["fetched_at"], "payload": payload,
            })
        return out

    def upsert_research_payload(self, capability: str, key: str,
                                payload: dict[str, Any], *, source: str,
                                as_of: str | None = None) -> int:
        """整块快照存一行（板块成分这类「一键一行」的数据）。

        与 ``upsert_research`` 的区别：``key`` 原样进 ``symbol``，**不做**
        ``canonical_symbol`` 归一——板块代码 ``BK0896`` 不是证券代码，归一化会把
        它变成空串然后静默丢数据。``as_of`` 缺省取今天：板块成分是当日快照，
        来源本身不返回历史日期。
        """
        cap = str(capability or "").strip()
        raw_key = str(key or "").strip().upper()
        if not cap or not raw_key or not isinstance(payload, dict):
            return 0
        stamp = str(as_of or datetime.now().strftime("%Y-%m-%d"))[:10]
        self._conn.execute(
            """
            INSERT INTO research_record
                (capability_id, symbol, as_of, payload_json, source, fetched_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(capability_id, symbol, as_of) DO UPDATE SET
                payload_json=excluded.payload_json,
                source=excluded.source,
                fetched_at=excluded.fetched_at
            """,
            (cap, raw_key, stamp,
             json.dumps(payload, ensure_ascii=False, default=str),
             source or "unknown", _now()))
        self._conn.commit()
        return 1

    def research_payload(self, capability: str, key: str) -> dict[str, Any] | None:
        """取最近一份整块快照；键同样不做归一。没有就返回 ``None``。"""
        row = self._conn.execute(
            "SELECT * FROM research_record WHERE capability_id=? AND symbol=? "
            "ORDER BY as_of DESC LIMIT 1",
            (str(capability or "").strip(), str(key or "").strip().upper()),
        ).fetchone()
        if row is None:
            return None
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except ValueError:
            payload = {}
        return {
            "capability": row["capability_id"], "key": row["symbol"],
            "asOf": row["as_of"], "source": row["source"],
            "fetchedAt": row["fetched_at"], "payload": payload,
        }

    def sector_symbols(self, board: str, *, limit: int = 500) -> list[str]:
        """已落库的板块成分代码；没抓过返回 ``[]``。

        只读本地：启动一个板块标的池时不该顺手打外部接口（那会把"启动"变成
        随机失败点）。没数据就让上层明确提示「先去数据能力里抓一次」。
        """
        cached = self.research_payload("sector.member", board)
        if cached is None:
            return []
        members = (cached.get("payload") or {}).get("members") or []
        codes = [str(m.get("symbol") or "").strip()
                 for m in members if isinstance(m, dict)]
        return list(dict.fromkeys(c for c in codes if c))[:max(1, int(limit))]

    def research_summary(self, capability: str | None = None) -> dict[str, Any]:
        sql = ("SELECT capability_id, COUNT(*) AS rows, "
               "COUNT(DISTINCT symbol) AS symbols, MIN(as_of) AS start_date, "
               "MAX(as_of) AS end_date, MAX(fetched_at) AS fetched_at "
               "FROM research_record")
        args: list[Any] = []
        if capability:
            sql += " WHERE capability_id=?"
            args.append(capability)
        rows = self._conn.execute(sql + " GROUP BY capability_id", args).fetchall()
        by_cap: dict[str, Any] = {}
        total = 0
        for r in rows:
            count = int(r["rows"] or 0)
            total += count
            by_cap[str(r["capability_id"])] = {
                "rows": count,
                "symbols": int(r["symbols"] or 0),
                "startDate": r["start_date"],
                "endDate": r["end_date"],
                "fetchedAt": r["fetched_at"],
            }
        return {"rows": total, "capabilities": by_cap}
