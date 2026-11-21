"""策略信号模型（方案 4.5.7 信号冲突处理）。

策略产生信号 → 信号进 strategy_signal 表 → 冲突检测 → 无冲突则转成建议进台账。
状态：pending（待处理）/ converted（已转建议）/ conflict（冲突待用户裁决）/
      merged（同向合并）/ rejected（被冲突处理拒绝）。
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

__all__ = ["StrategySignal", "StrategySignalCreate", "SignalStatus"]

SignalStatus = Literal["pending", "converted", "conflict", "merged", "rejected",
                       "executed"]


class StrategySignalCreate(BaseModel):
    """策略产生的信号。"""
    strategy_id: str = Field(..., description="产生信号的策略 id")
    symbol: str = Field(..., min_length=1)
    market: str = "USHA"
    side: Literal["buy", "sell"] = Field(...)
    qty: int = Field(..., gt=0)
    price_ref: float | None = None
    stop_loss: float | None = None
    reason: str = ""
    is_paper: bool = Field(False, description="是否模拟盘信号")
    auto_executed: bool = Field(
        False,
        description="运行实例已自动成交：只记信号，不再转成可确认建议")


class StrategySignal(BaseModel):
    """信号完整记录。"""
    id: str
    strategy_id: str
    advice_id: str | None = Field(None, description="转换后的建议 id")
    symbol: str
    market: str
    side: str
    qty: int
    price_ref: float | None = None
    stop_loss: float | None = None
    reason: str = ""
    conflict_status: SignalStatus = "pending"
    conflict_with: str | None = Field(None, description="冲突的对方信号 id")
    is_paper: bool = False
    created_at: str
