"""交易建议卡片状态机（REQ-AGT-16）。

Agent 不自行决定价格/数量/账户：卡片必须由用户明确给出的标的/方向/数量/价构建；
确认缺失时委托调用 0 次。状态：proposed → confirmed → executed / rejected。
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

__all__ = ["ADVICE_STATUS", "AdviceInvalid", "TradeAdviceDraft",
           "AdviceCard", "TradeAdviceService"]

ADVICE_STATUS = ("proposed", "confirmed", "executed", "rejected", "expired")


class AdviceInvalid(ValueError):
    """建议卡片缺少必要字段或取值非法。"""


@dataclass
class TradeAdviceDraft:
    symbol: str
    side: str
    quantity: int
    price: float
    stop_loss: float | None = None
    position_pct: float | None = None
    account: str | None = None
    risk_checks: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> list[str]:
        errors: list[str] = []
        if not self.symbol.strip():
            errors.append("缺少标的")
        if self.side not in ("buy", "sell"):
            errors.append("方向必须为 buy/sell")
        if self.quantity <= 0:
            errors.append("数量必须为正")
        if self.quantity % 100 != 0:
            errors.append("A 股数量必须为 100 的整数倍")
        if self.price <= 0:
            errors.append("价格必须为正")
        return errors


@dataclass
class AdviceCard:
    advice_id: str
    command_id: str
    draft: TradeAdviceDraft
    status: str = "proposed"
    risk_level: str = "capital"
    confirmer: str = ""
    channel: str = "text"

    def to_dict(self) -> dict[str, Any]:
        return {
            "advice_id": self.advice_id,
            "command_id": self.command_id,
            "symbol": self.draft.symbol,
            "side": self.draft.side,
            "quantity": self.draft.quantity,
            "price": self.draft.price,
            "stop_loss": self.draft.stop_loss,
            "position_pct": self.draft.position_pct,
            "account": self.draft.account,
            "risk_checks": self.draft.risk_checks,
            "status": self.status,
            "risk_level": self.risk_level,
            "confirmer": self.confirmer,
            "channel": self.channel,
        }


class TradeAdviceService:
    def __init__(self) -> None:
        self._cards: dict[str, AdviceCard] = {}

    def create(self, command_id: str, draft: TradeAdviceDraft,
               channel: str = "text") -> AdviceCard:
        errors = draft.validate()
        if errors:
            raise AdviceInvalid("；".join(errors))
        card = AdviceCard(
            advice_id=f"adv-{uuid.uuid4().hex[:12]}",
            command_id=command_id,
            draft=draft,
            channel=channel,
        )
        self._cards[card.advice_id] = card
        return card

    def get(self, advice_id: str) -> AdviceCard:
        card = self._cards.get(advice_id)
        if card is None:
            raise KeyError(f"建议卡片不存在：{advice_id}")
        return card

    def mark_confirmed(self, advice_id: str, confirmer: str) -> AdviceCard:
        card = self.get(advice_id)
        card.status = "confirmed"
        card.confirmer = confirmer
        return card

    def mark_executed(self, advice_id: str) -> AdviceCard:
        card = self.get(advice_id)
        card.status = "executed"
        return card

    def reject(self, advice_id: str, confirmer: str = "") -> AdviceCard:
        card = self.get(advice_id)
        card.status = "rejected"
        card.confirmer = confirmer
        return card
