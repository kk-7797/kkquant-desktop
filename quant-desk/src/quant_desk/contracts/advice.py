"""建议台账契约（S3 / B3）。

原先定义在 ``quant_desk.advice.models`` / ``signal_models`` / ``service``；迁移到
public 后，客户端可以在不含私有模块的情况下继续做请求校验与响应序列化，
私有模块反向引用本模块，行为与字段保持不变。
"""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

__all__ = [
    "Advice", "AdviceCreate", "AdviceDecide", "AdviceRevise", "AdviceOutcome",
    "AdviceStats", "Alert", "AlertCreate", "AdviceStateError",
    "StrategySignal", "StrategySignalCreate",
    "AdviceStatus", "Confidence", "Outcome", "RejectReason", "SignalStatus",
]

AdviceStatus = Literal["proposed", "accepted", "rejected", "executed", "expired"]
Confidence = Literal["high", "medium", "low"]
Outcome = Literal["win", "loss", "flat"]
# 拒绝原因码：三个用户可选原因 + 一个系统原因（改量后原建议作废）
RejectReason = Literal["too_expensive", "disagree_logic", "already_bought", "qty_adjusted"]
SignalStatus = Literal["pending", "converted", "conflict", "merged", "rejected",
                       "executed"]


class AdviceStateError(ValueError):
    """状态机非法转移。"""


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
    def _check_reason(self) -> AdviceDecide:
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
    # 执行账户与费用快照：不同账户费率不同，必须随信号落库，不能事后拿
    # 当前账户配置反推历史（用户可能已经改过费率或删过账户）。
    account_slot: int = Field(0, description="执行账户 slot；0=未指定")
    account_name: str = Field("", description="执行账户名称快照")
    fill_price: float | None = Field(None, description="成交价；未成交为空")
    amount: float | None = Field(None, description="成交金额 = 成交价 × 数量")
    commission: float | None = Field(None, description="佣金")
    stamp_duty: float | None = Field(None, description="印花税")
    transfer_fee: float | None = Field(None, description="过户费")
    total_fee: float | None = Field(None, description="费用合计")
    fee_source: str = Field("", description="paper=模拟盘实扣；estimated=按账户费率估算")
    fee_profile: dict[str, float] | None = Field(None, description="费率快照")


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
    account_slot: int = 0
    account_name: str = ""
    fill_price: float | None = None
    amount: float | None = None
    commission: float | None = None
    stamp_duty: float | None = None
    transfer_fee: float | None = None
    total_fee: float | None = None
    fee_source: str = ""
    fee_profile: dict[str, float] | None = None
    created_at: str
