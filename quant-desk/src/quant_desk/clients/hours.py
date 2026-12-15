"""A 股交易时段判定（公开基础设施）。

巡检、本机风控、运行引擎都要问「现在是不是交易时段」，而这三者分属不同归属：
``monitor`` 私有、``clients`` 公开。把它放在公开侧，私有模块单向依赖公开模块，
公开模块（如本机风控执行壳）就不必为了一行时间判断反向依赖私有包。

**节假日**：只看「星期几」会把国庆、春节的长假当成交易日——运行实例照样 tick、
照样生成下单意图，风控也照样判定「盘中」。节假日集合来自 ``trading_holidays.json``
（由 ``trading_calendar.sync_holidays`` 写入），这里只做只读缓存：

- ``set_holiday_source(data_dir)`` 由应用启动时调用，指明去哪读；
- 文件被改过（mtime 变化）时下一次判定自动重读，跨进程写入也能生效；
- 没设来源／文件不存在时退回纯周一~周五，即改造前的行为，不会因为读不到而更激进。
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime
from pathlib import Path

__all__ = [
    "HOLIDAYS_FILE",
    "current_holidays",
    "is_trading_day",
    "is_trading_hours",
    "is_weekday",
    "reload_holidays",
    "reset_holiday_source",
    "set_holiday_source",
]

logger = logging.getLogger(__name__)

# A 股交易时段（24h 制）
_MORNING_START = (9, 30)
_MORNING_END = (11, 30)
_AFTERNOON_START = (13, 0)
_AFTERNOON_END = (15, 0)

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
    dt = dt or datetime.now()
    if not is_trading_day(dt, holidays):
        return False
    t = (dt.hour, dt.minute)
    return (_MORNING_START <= t < _MORNING_END
            or _AFTERNOON_START <= t < _AFTERNOON_END)
