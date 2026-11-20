"""记忆可视化测试：存储 + 三类记忆 + incident 不可删除 + 来源约束。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.memory import MemoryCreate, MemoryService, MemoryStore, MemoryUpdate


@pytest.fixture
async def svc(tmp_path: Path) -> MemoryService:
    return MemoryService(MemoryStore(tmp_path / "mem.db"))


def _req(**kw) -> MemoryCreate:
    defaults = dict(category="preference", key="risk_preference",
                    value="保守", source="manual-init", source_type="manual")
    defaults.update(kw)
    return MemoryCreate(**defaults)


@pytest.mark.asyncio
async def test_create_and_get(svc: MemoryService):
    mem = await svc.create(_req())
    assert mem.id.startswith("mem-")
    assert mem.category == "preference"
    loaded = await svc.get(mem.id)
    assert loaded is not None and loaded.value == "保守"


@pytest.mark.asyncio
async def test_list_by_category(svc: MemoryService):
    await svc.create(_req(category="preference", key="k1"))
    await svc.create(_req(category="lesson", key="k2"))
    await svc.create(_req(category="incident", key="k3"))
    prefs = await svc.list(category="preference")
    lessons = await svc.list(category="lesson")
    incidents = await svc.list(category="incident")
    assert len(prefs) == 1 and len(lessons) == 1 and len(incidents) == 1


@pytest.mark.asyncio
async def test_update_value(svc: MemoryService):
    mem = await svc.create(_req())
    updated = await svc.update(mem.id, MemoryUpdate(value="激进"))
    assert updated is not None and updated.value == "激进"


@pytest.mark.asyncio
async def test_expire_hides_from_default_list(svc: MemoryService):
    mem = await svc.create(_req())
    await svc.update(mem.id, MemoryUpdate(expired=True))
    default = await svc.list(category="preference")
    assert len(default) == 0
    with_expired = await svc.list(category="preference", include_expired=True)
    assert len(with_expired) == 1


@pytest.mark.asyncio
async def test_delete_preference_allowed(svc: MemoryService):
    mem = await svc.create(_req(category="preference"))
    ok = await svc.delete(mem.id)
    assert ok
    assert await svc.get(mem.id) is None


@pytest.mark.asyncio
async def test_delete_incident_forbidden(svc: MemoryService):
    mem = await svc.create(_req(category="incident", source="dup-order-001",
                                source_type="incident"))
    with pytest.raises(ValueError, match="不可删除"):
        await svc.delete(mem.id)
    assert await svc.get(mem.id) is not None


@pytest.mark.asyncio
async def test_delete_nonexistent_returns_false(svc: MemoryService):
    assert await svc.delete("mem-nope") is False


@pytest.mark.asyncio
async def test_all_owners_sees_guest_memory_from_personal_view(svc: MemoryService):
    """Agent 经 MCP 写入的记忆落 GUEST；个人空间界面必须能看到它。

    否则「记忆可视化」在登录态下永远是一张空表——用户以为 Agent 什么都没记。
    """
    await svc.create(_req(key="agent_written"), owner_scope="GUEST")
    personal_only = await svc.list(owner_scope="PERSON")
    assert len(personal_only) == 0
    untyped = await svc.list(owner_scope="PERSON", all_owners=True)
    assert len(untyped) == 1


@pytest.mark.asyncio
async def test_all_owners_delete_removes_row_for_agent(svc: MemoryService):
    mem = await svc.create(_req(key="to_forget"), owner_scope="GUEST")
    # 个人空间按 PERSON 过滤删不到（会 404），正是需要 all_owners 的原因
    assert await svc.delete(mem.id, owner_scope="PERSON") is False
    assert await svc.delete(mem.id, owner_scope="PERSON", all_owners=True) is True
    assert await svc.get(mem.id) is None


@pytest.mark.asyncio
async def test_incident_still_undeletable_with_all_owners(svc: MemoryService):
    mem = await svc.create(_req(category="incident", source="dup-001",
                                source_type="incident"), owner_scope="GUEST")
    with pytest.raises(ValueError, match="不可删除"):
        await svc.delete(mem.id, all_owners=True)
    assert await svc.get(mem.id) is not None


@pytest.mark.asyncio
async def test_persistence_across_reopen(tmp_path: Path):
    s1 = MemoryService(MemoryStore(tmp_path / "p.db"))
    mem = await s1.create(_req())
    s1.store.close()
    s2 = MemoryService(MemoryStore(tmp_path / "p.db"))
    loaded = await s2.get(mem.id)
    assert loaded is not None and loaded.value == "保守"
    s2.store.close()
