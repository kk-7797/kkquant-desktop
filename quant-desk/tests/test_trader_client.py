"""TraderClient / RpcResult 测试：信封解析、风控拦截、幂等语义。

RpcResult.unconfirmed 是最关键的属性——它区分「未提交」和「结果不可知」，
判错会导致重复下单。风控拦截路径也要确认返回的是合规信封而非裸异常。
"""
from __future__ import annotations

import asyncio

import pytest

from quant_desk.clients.risk_gate import RiskGate
from quant_desk.clients.trader import ORDER_TYPES, RpcResult, TraderClient, new_client_order_id
from quant_desk.config import RiskConfig
from quant_desk.relay.hub import TraderHub, TraderSession


class MockWS:
    sent: list[str]

    def __init__(self) -> None:
        self.sent = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


# --- RpcResult 信封解析 ---------------------------------------------------

def test_rpc_result_status_default():
    r = RpcResult(ok=True, envelope={})
    assert r.status == "failed"
    assert r.code == ""


def test_rpc_result_unconfirmed_by_code():
    r = RpcResult(ok=False, envelope={"status": "failed",
                                      "code": "submitted_unconfirmed"})
    assert r.unconfirmed is True


def test_rpc_result_unconfirmed_by_error_class():
    r = RpcResult(ok=False, envelope={"status": "failed",
                                      "error": {"class": "unknown_outcome"}})
    assert r.unconfirmed is True


def test_rpc_result_confirmed_succeed():
    r = RpcResult(ok=True, envelope={"status": "succeed", "code": "ok"})
    assert not r.unconfirmed


def test_rpc_result_message_from_error_dict():
    r = RpcResult(ok=False, envelope={"error": {"message": "超时"}},
                  error="fallback")
    assert r.message == "超时"


def test_rpc_result_message_fallback_to_error_field():
    r = RpcResult(ok=False, envelope={}, error="裸错误")
    assert r.message == "裸错误"


def test_rpc_result_as_dict_shape():
    r = RpcResult(ok=True, envelope={"status": "succeed", "code": "ok",
                                     "data": {"x": 1}})
    d = r.as_dict()
    assert d["ok"] is True
    assert d["status"] == "succeed"
    assert d["data"] == {"x": 1}
    assert "unconfirmed" in d


# --- 风控拦截路径 ---------------------------------------------------------

@pytest.mark.asyncio
async def test_order_blocked_by_dry_run_returns_risk_envelope():
    """dry_run 拦截应返回合规信封（ok=False, code=risk_dry_run），不抛异常。"""
    hub = TraderHub()
    risk = RiskGate(RiskConfig(dry_run=True))
    client = TraderClient(hub, risk)
    result = await client.buy("600000", 100, price=8.5)
    assert not result.ok
    assert result.code == "risk_dry_run"
    assert result.error_class == "risk_blocked"
    assert "dry_run" in result.message


@pytest.mark.asyncio
async def test_order_blocked_does_not_touch_hub():
    """风控拦截时不应向 hub 发任何帧（hub 无在线 session 也不应报 Offline）。"""
    hub = TraderHub()
    risk = RiskGate(RiskConfig(dry_run=True))
    client = TraderClient(hub, risk)
    result = await client.buy("600000", 100, price=8.5)
    assert not result.ok
    assert not hub.online


@pytest.mark.asyncio
async def test_order_blocked_by_symbol_whitelist():
    hub = TraderHub()
    risk = RiskGate(RiskConfig(dry_run=False, allowed_symbols=("000001",)))
    client = TraderClient(hub, risk)
    result = await client.buy("600000", 100, price=8.5)
    assert not result.ok
    assert result.code == "risk_symbol_denied"


@pytest.mark.asyncio
async def test_invalid_order_type_raises_value_error():
    hub = TraderHub()
    risk = RiskGate(RiskConfig(dry_run=False))
    client = TraderClient(hub, risk)
    ws = MockWS()
    hub.attach(TraderSession(device_id="d", ws=ws))
    with pytest.raises(ValueError, match="order_type"):
        await client.buy("600000", 100, price=8.5, order_type="MAGIC")


# --- 查询方法走 hub.call --------------------------------------------------

@pytest.mark.asyncio
async def test_balance_calls_hub_balance_method():
    hub = TraderHub(call_timeout_secs=1.0)
    ws = MockWS()
    hub.attach(TraderSession(device_id="d", ws=ws))
    client = TraderClient(hub)

    task = asyncio.create_task(client.balance())
    await asyncio.sleep(0.01)
    import json
    call = json.loads(ws.sent[0])
    assert call["method"] == "balance"
    hub.resolve_reply({"type": "reply", "id": call["id"], "ok": True,
                       "result": {"status": "succeed", "code": "ok",
                                  "data": {"可用": "100"}}})
    result = await task
    assert result.ok and result.data["可用"] == "100"


# --- 常量 -----------------------------------------------------------------

def test_order_types_contains_limit_and_ioc():
    assert "LIMIT" in ORDER_TYPES
    assert "FIVE_LEVEL_IOC" in ORDER_TYPES


def test_new_client_order_id_format():
    coid = new_client_order_id()
    assert coid.startswith("gl-")
    assert len(coid) == 3 + 36  # "gl-" + uuid
