"""建议台账与问责闭环（产品设计方案 4.2）。

建议台账是信任阶梯的数据引擎——没有它，信任解锁条件是空话，复盘也永远靠感觉。
三张表（advice / advice_outcome / alert）用标准库 sqlite3，零新依赖。
"""
from .models import (
    Advice,
    AdviceCreate,
    AdviceDecide,
    AdviceOutcome,
    AdviceRevise,
    AdviceStats,
    Alert,
    AlertCreate,
)
from .service import AdviceService, AdviceStateError
from .settle import SettleTask
from .signal_models import StrategySignal, StrategySignalCreate
from .store import AdviceStore

__all__ = [
    "Advice", "AdviceCreate", "AdviceDecide", "AdviceRevise", "AdviceOutcome", "AdviceStats",
    "Alert", "AlertCreate",
    "StrategySignal", "StrategySignalCreate",
    "AdviceStore", "AdviceService", "AdviceStateError", "SettleTask",
]
