"""信任阶梯测试：等级评估 + 升级条件 + 护栏指标 + 降级。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.advice import AdviceService, AdviceStore
from quant_desk.config import RiskConfig
from quant_desk.memory import MemoryCreate, MemoryService, MemoryStore
from quant_desk.trust import TrustService


@pytest.fixture
async def services(tmp_path: Path):
    advice = AdviceService(AdviceStore(tmp_path / "t.db"))
    memory = MemoryService(MemoryStore(tmp_path / "t.db"))
    return advice, memory


def _trust(services, **kw) -> TrustService:
    advice, memory = services
    cfg = RiskConfig(**kw)
    return TrustService(cfg, advice, memory)


@pytest.mark.asyncio
async def test_dry_run_is_level_2(services):
    trust = _trust(services, dry_run=True)
    status = await trust.status()
    assert status.current_level == "L2"
    assert status.target_level == "L3"


@pytest.mark.asyncio
async def test_no_dry_run_is_level_3(services):
    trust = _trust(services, dry_run=False)
    status = await trust.status()
    assert status.current_level == "L3"
    assert status.target_level == "L4"


@pytest.mark.asyncio
async def test_cannot_upgrade_with_no_history(services):
    trust = _trust(services, dry_run=True)
    status = await trust.status()
    assert not status.can_upgrade
    assert any("运行时长" in b for b in status.blockers)
    assert any("样本" in b for b in status.blockers)


@pytest.mark.asyncio
async def test_incidents_block_upgrade(services):
    advice, memory = services
    await memory.create(MemoryCreate(
        category="incident", key="dup_order", value="重复下单事故",
        source="incident-001", source_type="incident"))
    trust = _trust(services, dry_run=True)
    status = await trust.status()
    assert not status.can_upgrade
    assert any("事故" in b for b in status.blockers)


@pytest.mark.asyncio
async def test_guardrails_count_incidents(services):
    advice, memory = services
    await memory.create(MemoryCreate(
        category="incident", key="dup_order", value="重复下单",
        source="i1", source_type="incident"))
    await memory.create(MemoryCreate(
        category="incident", key="risk_bypass", value="绕过风控",
        source="i2", source_type="incident"))
    trust = _trust(services, dry_run=True)
    status = await trust.status()
    assert status.guardrails["dup_order_incidents"] == 1
    assert status.guardrails["risk_bypass_count"] == 1


@pytest.mark.asyncio
async def test_downgrade_returns_reason_on_incident(services):
    advice, memory = services
    await memory.create(MemoryCreate(
        category="incident", key="dup_order", value="重复下单事故",
        source="i1", source_type="incident"))
    trust = _trust(services, dry_run=False)
    reason = await trust.check_and_downgrade()
    assert reason is not None
    assert "事故" in reason


@pytest.mark.asyncio
async def test_no_downgrade_without_incidents(services):
    trust = _trust(services, dry_run=True)
    reason = await trust.check_and_downgrade()
    assert reason is None
