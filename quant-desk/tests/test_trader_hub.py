"""TraderHub 测试：握手、RPC 往返、超时、离线、白名单、事件流。

TraderHub 是 relay 的核心——它管连接注册、RPC 编排、配对。逻辑错误会导致
「结果不可知」被误报成「未提交」或反之，直接关系重复下单风险。
"""
from __future__ import annotations

import asyncio
import json
import time

import pytest

from quant_desk.relay.hub import (
    METHOD_WHITELIST,
    READONLY_METHODS,
    TraderHub,
    TraderOffline,
    TraderSession,
    TraderTimeout,
)


class MockWS:
    """极简 WebSocket 替身：记录发出的帧，供测试断言。"""

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


def _session(hub: TraderHub, device_id: str = "dev-1") -> tuple[TraderSession, MockWS]:
    ws = MockWS()
    s = TraderSession(device_id=device_id, ws=ws)
    hub.attach(s)
    return s, ws


# --- 连接生命周期 ---------------------------------------------------------

def test_online_property_reflects_sessions():
    hub = TraderHub()
    assert not hub.online
    _session(hub)
    assert hub.online


def test_session_picks_most_recent():
    hub = TraderHub()
    s1, _ = _session(hub, "old")
    s1.connected_at = time.time() - 100
    s2, _ = _session(hub, "new")
    assert hub.session() is s2


def test_session_by_device_id():
    hub = TraderHub()
    _session(hub, "a")
    s2, _ = _session(hub, "b")
    assert hub.session("b") is s2
    assert hub.session("nope") is None


def test_detach_clears_session():
    hub = TraderHub()
    _session(hub, "x")
    hub.detach("x")
    assert not hub.online
    assert hub.session("x") is None


def test_reconnect_replaces_old_session():
    hub = TraderHub()
    s1, _ = _session(hub, "dup")
    s2, _ = _session(hub, "dup")
    assert hub.session("dup") is s2
    assert len(hub.snapshot()) == 1


def test_snapshot_shape():
    hub = TraderHub()
    s, _ = _session(hub, "d1")
    s.account_name = "测试账户"
    snap = hub.snapshot()
    assert len(snap) == 1
    assert snap[0]["device_id"] == "d1"
    assert snap[0]["label"] == "测试账户"
    assert "connected_secs" in snap[0]


# --- 握手 -----------------------------------------------------------------

@pytest.mark.asyncio
async def test_pair_init_returns_pair_pending():
    hub = TraderHub()
    ws = MockWS()
    s = TraderSession(device_id="d", ws=ws)
    resp = await hub.on_hello(s, {"mode": "pair_init", "user_id": "u",
                                  "tenant_id": "t", "client_ver": "1.0"})
    assert resp["type"] == "pair_pending"
    assert "code" in resp and len(resp["code"]) == 6
    assert resp["expires_at"] > time.time()


@pytest.mark.asyncio
async def test_resume_with_token_returns_welcome():
    hub = TraderHub()
    ws = MockWS()
    s = TraderSession(device_id="d", ws=ws)
    resp = await hub.on_hello(s, {"mode": "resume", "agent_token": "tok"})
    assert resp["type"] == "welcome"


@pytest.mark.asyncio
async def test_resume_without_token_rejected():
    hub = TraderHub()
    s, _ = _session(hub)
    resp = await hub.on_hello(s, {"mode": "resume"})
    assert resp["type"] == "reject"
    assert "token" in resp["reason"]


@pytest.mark.asyncio
async def test_unsupported_mode_rejected():
    hub = TraderHub()
    s, _ = _session(hub)
    resp = await hub.on_hello(s, {"mode": "hacker"})
    assert resp["type"] == "reject"


def test_bind_ok_frame_has_token_and_session_id():
    hub = TraderHub()
    s, _ = _session(hub)
    frame = hub.bind_ok_frame(s, account_name="我的账户")
    assert frame["type"] == "bind_ok"
    assert frame["account_name"] == "我的账户"
    assert len(frame["agent_token"]) > 20
    assert len(frame["session_id"]) > 0


def test_pending_pair_code_expiry():
    hub = TraderHub(pair_code_ttl_secs=0)

    hub._pair_codes["d"] = ("123456", time.time() - 1)
    assert hub.pending_pair_code("d") is None


# --- RPC -----------------------------------------------------------------

@pytest.mark.asyncio
async def test_rpc_roundtrip_returns_reply_frame():
    hub = TraderHub(call_timeout_secs=1.0)
    _, ws = _session(hub)

    task = asyncio.create_task(hub.call("balance", {}))
    await asyncio.sleep(0.01)
    call = json.loads(ws.sent[0])
    assert call["type"] == "call" and call["method"] == "balance"

    hub.resolve_reply({"type": "reply", "id": call["id"], "ok": True,
                       "result": {"status": "succeed", "code": "ok",
                                  "data": {"可用": "100"}}})
    reply = await task
    assert reply["ok"] is True
    assert reply["result"]["data"]["可用"] == "100"


@pytest.mark.asyncio
async def test_rpc_offline_raises_trader_offline():
    hub = TraderHub()
    with pytest.raises(TraderOffline):
        await hub.call("balance", {})


@pytest.mark.asyncio
async def test_rpc_timeout_raises_trader_timeout():
    hub = TraderHub(call_timeout_secs=0.05)
    _session(hub)
    with pytest.raises(TraderTimeout):
        await hub.call("balance", {})


@pytest.mark.asyncio
async def test_non_whitelisted_method_rejected():
    hub = TraderHub()
    _session(hub)
    with pytest.raises(ValueError, match="白名单"):
        await hub.call("evil_method", {})


@pytest.mark.asyncio
async def test_send_failure_detaches_and_raises_offline():
    hub = TraderHub()

    class BrokenWS:
        async def send_text(self, _):
            raise ConnectionError("broken")

    s = TraderSession(device_id="broken", ws=BrokenWS())
    hub.attach(s)
    with pytest.raises(TraderOffline):
        await hub.call("balance", {})
    assert not hub.online


@pytest.mark.asyncio
async def test_detach_fails_pending_with_timeout():
    hub = TraderHub(call_timeout_secs=5.0)
    _, ws = _session(hub, "d1")
    task = asyncio.create_task(hub.call("balance", {}))
    await asyncio.sleep(0.01)
    hub.detach("d1")
    with pytest.raises(TraderTimeout):
        await task


def test_resolve_reply_unknown_id_returns_false():
    hub = TraderHub()
    assert hub.resolve_reply({"id": "nope"}) is False


# --- 事件 ----------------------------------------------------------------

def test_events_buffered_and_pushed_to_subscribers():
    hub = TraderHub()
    received: list[dict] = []
    unsub = hub.subscribe(lambda e: received.append(e))
    hub.attach(TraderSession(device_id="d", ws=MockWS()))
    assert any(e["type"] == "session_online" for e in received)
    assert any(e["type"] == "session_online" for e in hub.events())
    unsub()
    hub.detach("d")
    assert any(e["type"] == "session_offline" for e in hub.events())
    assert not any(e["type"] == "session_offline" for e in received)


def test_subscriber_exception_does_not_crash():
    hub = TraderHub()

    def bad(_):
        raise RuntimeError("boom")

    hub.subscribe(bad)
    hub.attach(TraderSession(device_id="d", ws=MockWS()))


# --- 白名单不变量 ---------------------------------------------------------

def test_readonly_methods_subset_of_whitelist():
    assert READONLY_METHODS <= METHOD_WHITELIST


def test_write_methods_not_in_readonly():
    for m in ("buy", "sell", "cancel", "confirm_external_cancel", "switch_account"):
        assert m in METHOD_WHITELIST
        assert m not in READONLY_METHODS
