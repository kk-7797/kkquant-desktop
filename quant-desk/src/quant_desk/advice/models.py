"""建议台账数据模型。

对应产品设计方案 4.2.1 的三张表与状态机。Advice 是建议主记录，
AdviceOutcome 是 T+N 结算结果，Alert 是告警记录（告警引擎在 P1.2 实现，
此处只定义数据模型供 store 建表）。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

__all__ = [
    "Advice", "AdviceCreate", "AdviceDecide", "AdviceRevise", "AdviceOutcome",
    "AdviceStats", "Alert", "AlertCreate",
    "AdviceStatus", "Confidence", "Outcome", "RejectReason",
]

AdviceStatus = Literal["proposed", "accepted", "rejected", "executed", "expired"]
Confidence = Literal["high", "medium", "low"]
Outcome = Literal["win", "loss", "flat"]
# 拒绝原因码：三个用户可选原因 + 一个系统原因（改量后原建议作废）
RejectReason = Literal["too_expensive", "disagree_logic", "already_bought", "qty_adjusted"]


class AdviceCreate(BaseModel):
    """创建建议的入参（MCP / Agent / Web 调用）。"""
    symbol: str = Field(..., min_length=1, description="证券代码，如 600000")
    market: str = Field("USHA", description="市场码 USHA/USZA")
    side: Literal["buy", "sell"] = Field(..., description="方向")
    qty: int = Field(..., gt=0, description="数量，A 股 100 整数倍")
    price_ref: float | None = Field(None, description="建议时的参考价")
    stop_loss: float | None = Field(None, description="止损位（买入必填）")
    position_pct: float | None = Field(None, description="占可用资金比例")
    thesis: str = Field("", description="建议理由")
    confidence: Confidence = Field("medium")
    evidence: dict[str, Any] = Field(default_factory=dict, description="证据链")
    source: Literal["octop", "web", "cli"] = Field("octop")


class Advice(BaseModel):
    """建议完整记录。"""
    id: str
    created_at: str
    trade_date: str
    symbol: str
    market: str
    side: str
    qty: int
    price_ref: float | None = None
    stop_loss: float | None = None
    position_pct: float | None = None
    thesis: str = ""
    confidence: str = "medium"
    evidence: dict[str, Any] = Field(default_factory=dict)
    status: AdviceStatus = "proposed"
    decided_at: str | None = None
    reject_reason: RejectReason | None = None
    order_client_id: str | None = None
    source: str = "octop"


class AdviceDecide(BaseModel):
    """用户决策。

    reject 必须给原因码（产品设计方案 §3.5：拒绝原因要可选，这是训练 Agent 的数据）；
    accept 不应带原因码——带了说明调用方理解错了动作语义。
    """

    decision: Literal["accept", "reject"]
    reject_reason: RejectReason | None = Field(
        None, description="拒绝原因码：too_expensive / disagree_logic / already_bought")
    order_client_id: str | None = Field(None, description="accept 时关联的委托 id")
    nonce: str | None = Field(None, description="accept 必带：服务端签发的一次性凭据")
    pin: str | None = Field(None, description="accept 必带：确认 PIN")

    @model_validator(mode="after")
    def _check_reason(self) -> "AdviceDecide":
        if self.decision == "reject" and self.reject_reason is None:
            raise ValueError("reject 必须给 reject_reason（too_expensive / disagree_logic / already_bought）")
        if self.decision == "accept" and self.reject_reason is not None:
            raise ValueError("accept 不应带 reject_reason")
        if self.decision == "reject" and self.order_client_id is not None:
            raise ValueError("reject 不应带 order_client_id")
        return self


class AdviceRevise(BaseModel):
    """改量：用户在确认卡上改数量后重新提交。"""

    qty: int = Field(..., gt=0, description="新数量，A 股 100 整数倍")
    stop_loss: float | None = Field(None, description="顺带调整止损位")
    nonce: str | None = Field(None, description="服务端签发的一次性凭据")
    pin: str | None = Field(None, description="确认 PIN")


class AdviceOutcome(BaseModel):
    """建议兑现结算（T+N）。"""
    advice_id: str
    settle_date: str
    horizon_days: int
    price_at_settle: float
    pnl_pct: float
    hit_stop: bool = False
    outcome: Outcome = "flat"


class AdviceStats(BaseModel):
    """周/月统计。"""
    period: str
    total: int = 0
    accepted: int = 0
    rejected: int = 0
    executed: int = 0
    expired: int = 0
    settled: int = 0
    win_rate: float = 0.0
    avg_pnl_pct: float = 0.0
    accept_rate: float = 0.0


class AlertCreate(BaseModel):
    """创建告警记录的入参。"""
    rule_id: str
    symbol: str | None = None
    level: Literal["P0", "P1", "P2"] = "P1"
    trigger_value: str = ""
    message: str
    delivered_channels: str = ""


class Alert(BaseModel):
    """告警完整记录。"""
    id: str
    rule_id: str
    symbol: str | None = None
    level: str = "P1"
    triggered_at: str
    trigger_value: str = ""
    message: str
    delivered_channels: str = ""
    ack_at: str | None = None
