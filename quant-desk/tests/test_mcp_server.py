"""MCP 服务端封装测试：_get/_post/_delete 通道、错误归一化与工具层容错。

不起真实 QuantDesk 服务，用 httpx.MockTransport 拦截 AsyncClient。
"""
from __future__ import annotations

import json
from datetime import datetime
from typing import Any

import httpx
import pytest

import quant_desk.mcp_server as mcp


def _patch_transport(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient  # monkeypatch 前先保留真实构造器

    def factory(**kwargs: Any) -> httpx.AsyncClient:
        return real_client(transport=transport, **kwargs)

    monkeypatch.setattr(mcp.httpx, "AsyncClient", factory)


async def test_get_returns_json(monkeypatch: pytest.MonkeyPatch):
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/health"
        return httpx.Response(200, json={"online": True})

    _patch_transport(monkeypatch, handler)
    data = await mcp._get("/api/health")
    assert data == {"online": True}


async def test_get_raises_on_http_error(monkeypatch: pytest.MonkeyPatch):
    _patch_transport(monkeypatch,
                     lambda r: httpx.Response(500, text="boom"))
    with pytest.raises(RuntimeError, match="HTTP 500"):
        await mcp._get("/api/risk")


async def test_post_passes_payload_and_returns_json(monkeypatch: pytest.MonkeyPatch):
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["path"] = request.url.path
        captured["body"] = json.loads(request.content)
        return httpx.Response(200, json={"ok": True})

    _patch_transport(monkeypatch, handler)
    data = await mcp._post("/api/market/quote",
                           {"securities": ["600000"], "market_group": "cn"})
    assert data == {"ok": True}
    assert captured["path"] == "/api/market/quote"
    assert captured["body"]["securities"] == ["600000"]


async def test_delete_returns_json(monkeypatch: pytest.MonkeyPatch):
    _patch_transport(monkeypatch,
                     lambda r: httpx.Response(200, json={"removed": True}))
    data = await mcp._delete("/api/advice/a-1")
    assert data == {"removed": True}


def test_fmt_serializes_chinese_and_non_json_types():
    out = mcp._fmt({"name": "双均线", "ts": datetime(2026, 11, 30)})
    parsed = json.loads(out)
    assert parsed["name"] == "双均线"
    assert "2026-11-30" in parsed["ts"]


def test_hint_includes_exception_and_help_text():
    hint = mcp._hint(ConnectionError("refused"))
    assert "refused" in hint
    assert "QuantDesk 服务已启动" in hint


async def test_desk_status_formats_success_payload(monkeypatch: pytest.MonkeyPatch):
    _patch_transport(monkeypatch,
                     lambda r: httpx.Response(200, json={"online": True}))
    out = await mcp.desk_status()
    assert json.loads(out) == {"online": True}


async def test_desk_status_swallows_failure_into_hint(monkeypatch: pytest.MonkeyPatch):
    _patch_transport(monkeypatch,
                     lambda r: httpx.Response(503, text="offline"))
    out = await mcp.desk_status()
    assert out.startswith("获取状态失败：")
    assert "503" in out
