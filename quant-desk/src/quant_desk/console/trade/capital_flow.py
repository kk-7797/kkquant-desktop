"""资金类闭环：建议卡片 → 确认 + 双签 → 实盘双开关 → 执行（REQ-AGT-16、25、03）。

安全不变量：
- 未确认 → 委托调用 0 次；
- capital 未双签通过 → 禁止确认/执行；
- 实盘双开关未同时开启 → 拒绝并原样透出业务码，委托调用 0 次；
- 语音与文本同权，不做任何降级。
"""
from __future__ import annotations

from typing import Any

from .advice_card import AdviceCard, TradeAdviceDraft, TradeAdviceService
from .dual_sign import DualSignPending, DualSignRequest, DualSignService
from .live_switch import LiveGate
from .policy import ConfirmationPolicy

__all__ = ["NotConfirmed", "CapitalFlow"]


class NotConfirmed(PermissionError):
    """建议卡片尚未确认，禁止执行。"""


class CapitalFlow:
    def __init__(self, advice: TradeAdviceService, dual_sign: DualSignService,
                 live_gate: LiveGate, invoker: Any,
                 policy: ConfirmationPolicy | None = None) -> None:
        self.advice = advice
        self.dual_sign = dual_sign
        self.live_gate = live_gate
        self.invoker = invoker
        self.policy = policy or ConfirmationPolicy()

    def propose(self, command_id: str, draft: TradeAdviceDraft,
                channel: str = "text") -> tuple[AdviceCard, DualSignRequest | None]:
        card = self.advice.create(command_id, draft, channel=channel)
        decision = self.policy.evaluate(card.risk_level, channel)
        request = self.dual_sign.request(command_id) if decision.requires_dual_sign else None
        return card, request

    def confirm(self, advice_id: str, confirmer: str,
                dual_request_id: str | None = None, channel: str = "text") -> AdviceCard:
        card = self.advice.get(advice_id)
        decision = self.policy.evaluate(card.risk_level, channel)
        if decision.requires_dual_sign:
            if not dual_request_id:
                raise DualSignPending("资金类操作需双签，缺少双签工单")
            self.dual_sign.verify(dual_request_id)
        return self.advice.mark_confirmed(advice_id, confirmer)

    async def execute(self, advice_id: str, args: dict[str, Any]) -> dict[str, Any]:
        card = self.advice.get(advice_id)
        if card.status != "confirmed":
            raise NotConfirmed(f"建议卡片状态为 {card.status}，禁止执行")
        self.live_gate.ensure()
        result = await self.invoker.invoke("place_order", args)
        self.advice.mark_executed(advice_id)
        return {"status": "ok", "advice_id": advice_id, "result": result}

    @staticmethod
    def passthrough_error(business_code: str, message: str) -> dict[str, Any]:
        return LiveGate.passthrough(business_code, message)
