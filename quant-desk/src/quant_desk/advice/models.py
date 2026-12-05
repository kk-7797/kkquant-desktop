"""建议台账数据模型。

对应产品设计方案 4.2.1 的三张表与状态机。Advice 是建议主记录，
AdviceOutcome 是 T+N 结算结果，Alert 是告警记录。

S3 / B3：模型已迁到 public ``quant_desk.contracts.advice``，本模块保留原导出路径。
"""
from __future__ import annotations

from ..contracts.advice import (
    Advice,
    AdviceCreate,
    AdviceDecide,
    AdviceOutcome,
    AdviceRevise,
    AdviceStateError,
    AdviceStats,
    AdviceStatus,
    Alert,
    AlertCreate,
    Confidence,
    Outcome,
    RejectReason,
)

__all__ = [
    "Advice", "AdviceCreate", "AdviceDecide", "AdviceRevise", "AdviceOutcome",
    "AdviceStats", "Alert", "AlertCreate", "AdviceStateError",
    "AdviceStatus", "Confidence", "Outcome", "RejectReason",
]
