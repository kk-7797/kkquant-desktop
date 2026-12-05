from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from quant_desk import core, core_transport  # noqa: E402
from quant_desk.kkcore.app import create_core_app  # noqa: E402
from quant_desk.kkcore.registry import (  # noqa: E402
    Registry,
    UnknownMethodError,
    UnknownServiceError,
)
from quant_desk.memory import MemoryCreate, MemoryUpdate  # noqa: E402


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode()

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


def _registry(tmp_path: Path) -> Registry:
    from quant_desk.memory import MemoryService, MemoryStore

    store = MemoryStore(tmp_path / "quant_desk.sqlite3")
    registry = Registry()
    registry.register("memory", lambda: MemoryService(store))
    return registry


def test_open_is_idempotent(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    assert registry.open("memory") == "memory"
    assert registry.open("memory") == "memory"


def test_invoke_converts_models(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    registry.open("memory")
    created = asyncio.run(registry.invoke(
        "memory", "create",
        [{"category": "lesson", "key": "k1", "value": "v1",
          "source": "review-2026-12-05", "source_type": "review"}],
        {"owner_scope": "PERSON"},
    ))
    assert created["key"] == "k1"
    assert created["category"] == "lesson"

    listed = asyncio.run(registry.invoke("memory", "list", [], {"category": "lesson"}))
    assert [item["id"] for item in listed] == [created["id"]]


def test_unknown_service_and_method(tmp_path: Path) -> None:
    registry = _registry(tmp_path)
    with pytest.raises(UnknownServiceError):
        registry.open("nope")
    registry.open("memory")
    with pytest.raises(UnknownMethodError):
        asyncio.run(registry.invoke("memory", "nope", [], {}))


def test_rpc_endpoint_roundtrip(tmp_path: Path) -> None:
    with TestClient(create_core_app(_registry(tmp_path))) as client:
        opened = client.post("/v1/handles", json={"name": "memory"}).json()
        assert opened["ok"] is True
        assert opened["result"]["handle"] == "memory"

        response = client.post("/v1/rpc", json={
            "handle": "memory",
            "method": "create",
            "args": [{"category": "preference", "key": "k2", "value": "v2",
                      "source": "manual", "source_type": "manual"}],
            "kwargs": {"owner_scope": "GUEST"},
        }).json()
        assert response["ok"] is True
        assert response["result"]["key"] == "k2"

        missing = client.post("/v1/handles", json={"name": "nope"})
        assert missing.status_code == 404


def test_call_maps_value_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(
        core_transport.urllib.request, "urlopen",
        lambda *args, **kwargs: _FakeResponse(
            {"ok": False, "error": {"type": "ValueError", "msg": "incident 类记忆不可删除"}}),
    )
    with pytest.raises(ValueError):
        core_transport.call("/v1/rpc", {})


def test_remote_memory_service_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registry = _registry(tmp_path)
    monkeypatch.setenv("QD_CORE_MODE", "http")

    def fake_open(name: str) -> str:
        return registry.open(name)

    def fake_rpc(handle: str, method: str, *args: object, **kwargs: object) -> object:
        return asyncio.run(registry.invoke(handle, method, list(args), dict(kwargs)))

    monkeypatch.setattr(core, "_core_open", fake_open)
    monkeypatch.setattr(core, "_core_rpc", fake_rpc)

    service, store = core.make_memory_service(tmp_path / "ignored.sqlite3")
    assert store is None

    async def scenario() -> None:
        created = await service.create(
            MemoryCreate(category="lesson", key="k3", value="v3",
                         source="review-2026-12-05", source_type="review"),
            owner_scope="GUEST")
        assert created.key == "k3"
        assert (await service.get(created.id)).value == "v3"

        updated = await service.update(created.id, MemoryUpdate(value="v4"))
        assert updated.value == "v4"

        items = await service.list(category="lesson", all_owners=True)
        assert [item.id for item in items] == [created.id]

        assert await service.delete(created.id) is True
        assert await service.get(created.id) is None

    asyncio.run(scenario())
