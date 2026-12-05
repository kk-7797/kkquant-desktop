"""A 股交易时段判定（公开基础设施）。

巡检、本机风控、运行引擎都要问「现在是不是交易时段」，而这三者分属不同归属：
``monitor`` 私有、``clients`` 公开。把它放在公开侧，私有模块单向依赖公开模块，
公开模块（如本机风控执行壳）就不必为了一行时间判断反向依赖私有包。
"""
from __future__ import annotations

from datetime import datetime

__all__ = ["is_trading_hours", "is_weekday"]

# A 股交易时段（24h 制）
_MORNING_START = (9, 30)
_MORNING_END = (11, 30)
_AFTERNOON_START = (13, 0)
_AFTERNOON_END = (15, 0)


def is_weekday(dt: datetime | None = None) -> bool:
    dt = dt or datetime.now()
    return dt.weekday() < 5


def is_trading_hours(dt: datetime | None = None) -> bool:
    """当前是否在 A 股交易时段内。"""
    dt = dt or datetime.now()
    if not is_weekday(dt):
        return False
    t = (dt.hour, dt.minute)
    return (_MORNING_START <= t < _MORNING_END
            or _AFTERNOON_START <= t < _AFTERNOON_END)
