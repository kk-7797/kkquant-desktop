"""策略信号模型（方案 4.5.7 信号冲突处理）。

S3 / B3：模型已迁到 public ``quant_desk.contracts.advice``，本模块保留原导出路径。
"""
from __future__ import annotations

from ..contracts.advice import SignalStatus, StrategySignal, StrategySignalCreate

__all__ = ["StrategySignal", "StrategySignalCreate", "SignalStatus"]
