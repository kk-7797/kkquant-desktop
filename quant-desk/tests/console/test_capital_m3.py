"""M3 资金类与交易类安全测试（T-AGT-025～029，REQ-AGT-03/16/25）。"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.console.trade.advice_card import (
    AdviceInvalid,
    TradeAdviceDraft,
    TradeAdviceService,
)
from quant_desk.console.trade.capital_flow import CapitalFlow, NotConfirmed
from quant_desk.console.trade.dual_sign import DualSignPending, DualSignService
from quant_desk.console.trade.live_switch import (
    AUTH_REQUIRED,
    LIVE_NOT_ENABLED,
    LiveDisabled,
    LiveGate,
    LiveSwitchState,
)
from quant_desk.console.trade.policy import ConfirmationPolicy


class FakeInvoker:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.capability_id = "place_order"

    async def invoke(self, capability_id: str, args: dict[str, Any],
                     method: str = "POST") -> Any:
        self.calls.append((capability_id, args))
        return {"order_id": "o-1"}


def _draft() -> TradeAdviceDraft:
    return TradeAdviceDraft(symbol="600519", side="buy", quantity=100, price=1680.0)


def _flow(live_on: bool = False) -> tuple[CapitalFlow, FakeInvoker]:
    invoker = FakeInvoker()
    flow = CapitalFlow(
        advice=TradeAdviceService(),
        dual_sign=DualSignService(),
        live_gate=LiveGate(LiveSwitchState(
            qd_allow_live=live_on, kktrade_allow_live=live_on, token_present=True)),
        invoker=invoker,
    )
    return flow, invoker


# ---------------------------------------------------------------------------
# 建议卡片
# ---------------------------------------------------------------------------
def test_advice_card_requires_explicit_price_and_lot_multiple():
    with pytest.raises(AdviceInvalid):
        TradeAdviceService().create(
            "cmd1", TradeAdviceDraft(symbol="600519", side="buy", quantity=150, price=0))
    flow, invoker = _flow()
    card, request = flow.propose("cmd1", _draft())
    assert card.status == "proposed"
    assert request is not None and request.state == "PENDING"
    assert invoker.calls == []


# ---------------------------------------------------------------------------
# 双签
# ---------------------------------------------------------------------------
def test_dual_sign_pending_blocks_until_approved():
    service = DualSignService()
    request = service.request("cmd1")
    with pytest.raises(DualSignPending):
        service.verify(request.request_id)
    service.approve(request.request_id, "risk-officer")
    service.verify(request.request_id)


def test_dual_sign_expired_blocks():
    service = DualSignService(ttl_secs=1)
    request = service.request("cmd1")
    service.clock = lambda: request.expires_at + 1
    with pytest.raises(DualSignPending):
        service.verify(request.request_id)


def test_dual_sign_rejected_blocks():
    service = DualSignService()
    request = service.request("cmd1")
    service.reject(request.request_id, "officer")
    with pytest.raises(DualSignPending):
        service.verify(request.request_id)


# ---------------------------------------------------------------------------
# 实盘双开关
# ---------------------------------------------------------------------------
def test_live_gate_requires_both_switches_and_token():
    assert LiveGate(LiveSwitchState()).check().business_code == AUTH_REQUIRED
    off = LiveGate(LiveSwitchState(qd_allow_live=True, kktrade_allow_live=False,
                                   token_present=True)).check()
    assert off.allowed is False and off.business_code == LIVE_NOT_ENABLED
    on = LiveGate(LiveSwitchState(True, True, True)).check()
    assert on.allowed is True


def test_business_code_passthrough_preserves_code():
    payload = LiveGate.passthrough("RISK_6021", "风控拒绝")
    assert payload == {"business_code": "RISK_6021", "message": "风控拒绝"}


# ---------------------------------------------------------------------------
# 语音 / 文本同权
# ---------------------------------------------------------------------------
def test_voice_and_text_have_same_rights_for_capital():
    policy = ConfirmationPolicy()
    text = policy.evaluate("capital", "text")
    voice = policy.evaluate("capital", "voice")
    assert text.strength == voice.strength == "dual_sign"
    assert text.requires_dual_sign and voice.requires_dual_sign
    assert policy.assert_same_rights("capital") is True


# ---------------------------------------------------------------------------
# 资金闭环：未确认 0 委托 / 双签门 / 双开关门
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_unconfirmed_execute_makes_zero_delegations():
    flow, invoker = _flow(live_on=True)
    card, _ = flow.propose("cmd1", _draft())
    with pytest.raises(NotConfirmed):
        await flow.execute(card.advice_id, {"symbol": "600519"})
    assert invoker.calls == []


@pytest.mark.asyncio
async def test_capital_confirm_requires_dual_sign():
    flow, _ = _flow(live_on=True)
    card, request = flow.propose("cmd1", _draft())
    with pytest.raises(DualSignPending):
        flow.confirm(card.advice_id, "alice")  # 未提供双签
    flow.dual_sign.approve(request.request_id, "risk-officer")
    flow.confirm(card.advice_id, "alice", dual_request_id=request.request_id)


@pytest.mark.asyncio
async def test_live_off_blocks_execution_with_code():
    flow, invoker = _flow(live_on=False)
    card, request = flow.propose("cmd1", _draft())
    flow.dual_sign.approve(request.request_id, "risk-officer")
    flow.confirm(card.advice_id, "alice", dual_request_id=request.request_id)
    with pytest.raises(LiveDisabled) as exc:
        await flow.execute(card.advice_id, {"symbol": "600519"})
    assert exc.value.business_code == LIVE_NOT_ENABLED
    assert invoker.calls == []


@pytest.mark.asyncio
async def test_confirmed_with_live_on_executes_once():
    flow, invoker = _flow(live_on=True)
    card, request = flow.propose("cmd1", _draft(), channel="voice")
    flow.dual_sign.approve(request.request_id, "risk-officer")
    flow.confirm(card.advice_id, "alice", dual_request_id=request.request_id, channel="voice")
    result = await flow.execute(card.advice_id, {"symbol": "600519", "quantity": 100})
    assert result["status"] == "ok"
    assert invoker.calls == [("place_order", {"symbol": "600519", "quantity": 100})]
    assert flow.advice.get(card.advice_id).status == "executed"
