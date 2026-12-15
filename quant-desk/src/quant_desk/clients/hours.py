"""A 股交易时段判定（公开基础设施，也是「现在是什么时段」的唯一实现）。

巡检、本机风控、运行引擎都要问「现在是不是交易时段」，而这三者分属不同归属：
``monitor`` 私有、``clients`` 公开。把它放在公开侧，私有模块单向依赖公开模块，
公开模块（如本机风控执行壳）就不必为了一行时间判断反向依赖私有包。

时段分五段（``session_phase``）：盘前 / 盘中 / 午休 / 盘后 / 非交易日。报价时效判定
原先自己抄了一套时点常量和相位判断（``data/quote_freshness.py``），两边各改一次就会
漂移——现在那里改为直接调用本模块，时点只在这里定义。

**节假日**：只看「星期几」会把国庆、春节的长假当成交易日——运行实例照样 tick、
照样生成下单意图，风控也照样判定「盘中」。节假日集合来自 ``trading_holidays.json``
（由 ``trading_calendar`` / ``data.calendar.sync_calendar`` 写入），这里只做只读缓存：

- ``set_holiday_source(data_dir)`` 由应用启动时调用，指明去哪读；
- 文件被改过（mtime 变化）时下一次判定自动重读，跨进程写入也能生效；
- 没设来源／文件不存在时退回纯周一~周五，即改造前的行为，不会因为读不到而更激进；
- 调用方也可以显式传 ``holidays``（测试、以及「按另一份日历算」的场景），传了就
  以传入的为准，不去碰缓存。
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

__all__ = [
    "AFTERNOON_OPEN",
    "CLOSE",
    "HOLIDAYS_FILE",
    "MORNING_CLOSE",
    "OPEN",
    "PHASE_LUNCH",
    "PHASE_NON_TRADING",
    "PHASE_POST_CLOSE",
    "PHASE_PRE_OPEN",
    "PHASE_TRADING",
    "current_holidays",
    "is_trading_day",
    "is_trading_hours",
    "is_weekday",
    "previous_trading_day",
    "reload_holidays",
    "reset_holiday_source",
    "session_phase",
    "set_holiday_source",
]

logger = logging.getLogger(__name__)

# A 股交易时段（24h 制）
OPEN = time(9, 30)
MORNING_CLOSE = time(11, 30)
AFTERNOON_OPEN = time(13, 0)
CLOSE = time(15, 0)

PHASE_PRE_OPEN = "pre_open"
PHASE_TRADING = "trading"
PHASE_LUNCH = "lunch_break"
PHASE_POST_CLOSE = "post_close"
PHASE_NON_TRADING = "non_trading_day"

#: 往前找上一个交易日最多看多少天（春节 + 连休也够）。
_LOOKBACK_DAYS = 30

HOLIDAYS_FILE = "trading_holidays.json"

_source: Path | None = None
_holidays: frozenset[str] = frozenset()
_loaded_mtime: float | None = None


def _normalize(value: object) -> str:
    digits = re.sub(r"\D", "", str(value or ""))[:8]
    if len(digits) < 8:
        return ""
    iso = f"{digits[:4]}-{digits[4:6]}-{digits[6:8]}"
    try:
        date.fromisoformat(iso)
    except ValueError:
        return ""
    return iso


def set_holiday_source(data_dir: str | Path | None) -> None:
    """指明节假日文件所在目录（``data_dir/trading_holidays.json``）。``None`` 表示不用。"""
    global _source, _holidays, _loaded_mtime
    if data_dir is None:
        reset_holiday_source()
        return
    _source = Path(data_dir) / HOLIDAYS_FILE
    _holidays = frozenset()
    _loaded_mtime = None
    reload_holidays()


def reset_holiday_source() -> None:
    global _source, _holidays, _loaded_mtime
    _source = None
    _holidays = frozenset()
    _loaded_mtime = None


def reload_holidays(force: bool = False) -> frozenset[str]:
    """从文件重读节假日；``force=False`` 时只在 mtime 变了才真读。"""
    global _holidays, _loaded_mtime
    if _source is None:
        _holidays, _loaded_mtime = frozenset(), None
        return _holidays
    try:
        mtime = _source.stat().st_mtime
    except OSError:
        # 文件还没生成：当作没有节假日，别把判定卡在异常上
        _holidays, _loaded_mtime = frozenset(), None
        return _holidays
    if not force and _loaded_mtime == mtime:
        return _holidays
    try:
        raw = json.loads(_source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        logger.info("节假日文件读取失败，沿用上一份缓存：%s", exc)
        return _holidays
    values = raw.get("holidays") if isinstance(raw, dict) else raw
    _holidays = frozenset(iso for iso in (_normalize(v) for v in values or ()) if iso)
    _loaded_mtime = mtime
    return _holidays


def current_holidays() -> frozenset[str]:
    """当前生效的节假日（ISO 日期）。每次调用只做一次 mtime 比较。"""
    return reload_holidays()


def is_weekday(dt: datetime | None = None) -> bool:
    dt = dt or datetime.now()
    return dt.weekday() < 5


def is_trading_day(day: date | datetime | None = None,
                   holidays: frozenset[str] | set[str] | None = None) -> bool:
    """是不是交易日：周一~周五、且不在节假日集合里。"""
    if day is None:
        day = datetime.now()
    if isinstance(day, datetime):
        day = day.date()
    if day.weekday() >= 5:
        return False
    pool = current_holidays() if holidays is None else holidays
    return day.isoformat() not in pool


def is_trading_hours(dt: datetime | None = None,
                     holidays: frozenset[str] | set[str] | None = None) -> bool:
    """当前是否在 A 股交易时段内（节假日不是交易日）。"""
    return session_phase(dt, holidays) == PHASE_TRADING


def session_phase(dt: datetime | None = None,
                  holidays: frozenset[str] | set[str] | None = None) -> str:
    """此刻处在哪一段：``pre_open`` / ``trading`` / ``lunch_break`` /
    ``post_close`` / ``non_trading_day``。

    非交易日一律 ``non_trading_day``——盘前和「今天不开市」是两件事，报价时效判定
    要靠这个区分「昨天的收盘价」和「一只停牌股」。
    """
    dt = dt or datetime.now()
    if not is_trading_day(dt, holidays):
        return PHASE_NON_TRADING
    clock = dt.time()
    if clock < OPEN:
        return PHASE_PRE_OPEN
    if clock < MORNING_CLOSE:
        return PHASE_TRADING
    if clock < AFTERNOON_OPEN:
        return PHASE_LUNCH
    if clock < CLOSE:
        return PHASE_TRADING
    return PHASE_POST_CLOSE


def previous_trading_day(day: date | datetime,
                         holidays: frozenset[str] | set[str] | None = None,
                         lookback: int = _LOOKBACK_DAYS) -> date:
    """往前找最近一个交易日（不含 ``day`` 本身）。

    找不到就抛 ``ValueError``——宁可报错，也不返回一个猜出来的日期。
    """
    if isinstance(day, datetime):
        day = day.date()
    cursor = day - timedelta(days=1)
    for _ in range(lookback):
        if is_trading_day(cursor, holidays):
            return cursor
        cursor -= timedelta(days=1)
    raise ValueError(f"往前 {lookback} 天找不到交易日：{day.isoformat()}")
