"""紧急处置测试。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.emergency import EmergencyCooldownError, EmergencyService
from quant_desk.strategy import StrategyCreate, StrategyService, StrategyStore


@pytest.fixture
async def strategy_svc(tmp_path: Path) -> StrategyService:
    return StrategyService(StrategyStore(tmp_path / "em.db"))


@pytest.mark.asyncio
async def test_all_stop_stops_live_strategies(strategy_svc: StrategyService):
    s1 = await strategy_svc.create(StrategyCreate(name="A", code="x=1", explanation="test"))
    await strategy_svc.transition_status(s1.id, "verified")
    await strategy_svc.transition_status(s1.id, "simulating")
    await strategy_svc.transition_status(s1.id, "live")
    await strategy_svc.create(StrategyCreate(name="B", code="x=2", explanation="test"))

    emergency = EmergencyService()
    result = await emergency.all_stop(strategy_svc)
    assert result["stopped"] == 1
    assert result["total"] == 2


@pytest.mark.asyncio
async def test_cooldown_prevents_rapid_actions(strategy_svc: StrategyService):
    emergency = EmergencyService()
    await emergency.all_stop(strategy_svc)
    with pytest.raises(EmergencyCooldownError, match="冷却") as exc_info:
        await emergency.all_stop(strategy_svc)
    assert exc_info.value.remaining > 0


@pytest.mark.asyncio
async def test_audit_log_records_actions(strategy_svc: StrategyService):
    emergency = EmergencyService()
    await emergency.all_stop(strategy_svc)
    log = emergency.audit_log()
    assert len(log) == 1
    assert log[0]["action"] == "all_stop"


@pytest.mark.asyncio
async def test_tighten_risk_zeroes_limits(strategy_svc: StrategyService):
    from quant_desk.clients.risk_gate import RiskGate
    from quant_desk.config import RiskConfig
    risk = RiskGate(RiskConfig(dry_run=False, daily_cap=100000, max_order_value=50000))
    emergency = EmergencyService()
    result = await emergency.tighten_risk(risk)
    assert result["max_order_value"] == 0
    assert result["daily_cap"] == 0
    assert risk.cfg.max_order_value == 0
