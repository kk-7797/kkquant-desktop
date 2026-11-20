"""FQGate 插件交易客户端测试：字段映射、dry-run 闸门与「真相不可知」语义。

全部用 FakeTrade 拦截 _request，不连真实网关、不提交任何委托。
"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.clients.fqgate_trade import (
    FQGateTradeClient,
    FQGateTradeConfig,
    FQGateTradeTimeout,
    _check_request_id,
    _decimal_str,
    infer_market,
)


class FakeTrade(FQGateTradeClient):
    def __init__(self, status: int = 200, body: dict | None = None,
                 error: Exception | None = None,
                 cfg: FQGateTradeConfig | None = None) -> None:
        super().__init__(cfg=cfg)
        self.status = status
        self.body = body or {"code": 0, "message": "ok", "data": {"contractNumber": "123456"}}
        self.error = error
        self.calls: list[tuple[str, str, dict | None]] = []

    async def _request(self, method: str, path: str,
                       payload: dict | None = None) -> tuple[int, dict]:
        self.calls.append((method, path, payload))
        if self.error:
            raise self.error
        return self.status, self.body


def _live() -> FQGateTradeConfig:
    return FQGateTradeConfig(allow_live=True, base_url="http://127.0.0.1:17281")


# --- 纯函数 ---------------------------------------------------------------

def test_infer_market():
    assert infer_market("600000") == "XSHG"
    assert infer_market("688981") == "XSHG"
    assert infer_market("000001") == "XSHE"
    assert infer_market("300750") == "XSHE"
    assert infer_market("430047") == "XBSE"
    assert infer_market("830799") == "XBSE"
    assert infer_market("999999") == ""
    assert infer_market("ABC") == ""


def test_decimal_str_rejects_float_science_and_negative():
    assert _decimal_str(10.5, name="price") == "10.5"
    # 字符串输入原样保留无损前导零/尾零；数值输入走 Decimal 规范化
    assert _decimal_str("000100", name="amount") == "000100"
    assert _decimal_str("20.00", name="price") == "20.00"
    assert _decimal_str(1e-7, name="price") == "0.0000001"
    for bad in (0, -1, "abc", "1e-3", None, True):
        with pytest.raises(ValueError):
            _decimal_str(bad, name="price")


def test_client_request_id_rules():
    assert _check_request_id("gl-01936a6c-1234-7abc-8def-0123456789ab")
    for bad in ("short", "x" * 129, "bad\nid", "        "):
        with pytest.raises(ValueError):
            _check_request_id(bad)


# --- 下单映射 -------------------------------------------------------------

def test_order_payload_is_exact_fqgate_v2_contract():
    c = FakeTrade(cfg=_live())
    payload = c._order_payload("buy", "600000", 100, 10.5,
                               "gl-01936a6c-1234-7abc-8def-0123456789ab")
    assert payload["action"] == "cash_buy"
    assert payload["security"] == {"market": "XSHG", "code": "600000"}
    assert payload["price"] == "10.5" and isinstance(payload["price"], str)
    assert payload["amount"] == "100" and isinstance(payload["amount"], str)
    assert payload["clientRequestId"].startswith("gl-")

    sell = c._order_payload("sell", "300750", 200, "20.00", None)
    assert sell["action"] == "cash_sell"
    assert sell["security"]["market"] == "XSHE"


@pytest.mark.asyncio
async def test_dry_run_default_never_sends_write():
    c = FakeTrade()  # allow_live=False（默认）
    result = await c.buy("600000", 100, 10.5)
    assert c.calls == [], "dry-run 不得发出任何 HTTP 请求"
    assert not result.ok and result.code == "risk_dry_run"
    assert result.data["would_send"]["security"]["market"] == "XSHG"


@pytest.mark.asyncio
async def test_live_buy_posts_one_request_and_normalizes():
    c = FakeTrade(cfg=_live())
    result = await c.buy("600000", 100, 10.5)
    assert len(c.calls) == 1 and c.calls[0][1] == "/v2/trade/orders/place"
    assert result.ok and result.data["contractNumber"] == "123456"


@pytest.mark.asyncio
async def test_market_order_and_unknown_code_are_rejected():
    c = FakeTrade(cfg=_live())
    r1 = await c.buy("600000", 100, None)
    assert not r1.ok and r1.code == "invalid_params"
    r2 = await c.buy("999999", 100, 10.5)
    assert not r2.ok and r2.code == "invalid_params"
    assert c.calls == []


# --- 幂等 / 真相不可知 -----------------------------------------------------

@pytest.mark.asyncio
async def test_504_becomes_submitted_unconfirmed():
    c = FakeTrade(status=504, body={"code": "timeout", "message": "unknown",
                                    "data": {"resultState": "unknown"}}, cfg=_live())
    r = await c.buy("600000", 100, 10.5)
    assert not r.ok and r.unconfirmed
    assert r.code == "submitted_unconfirmed"
    assert r.data["retryable"] is False


@pytest.mark.asyncio
async def test_timeout_on_write_is_unconfirmed_but_read_is_not():
    c = FakeTrade(error=FQGateTradeTimeout("timeout"), cfg=_live())
    r = await c.buy("600000", 100, 10.5)
    assert r.unconfirmed and r.code == "submitted_unconfirmed"

    c2 = FakeTrade(error=FQGateTradeTimeout("timeout"))
    r2 = await c2.balance()
    assert not r2.unconfirmed and r2.code == "upstream_timeout"


@pytest.mark.asyncio
async def test_501_host_limited_is_not_unconfirmed():
    c = FakeTrade(status=501, body={
        "code": "plugin_trade_query_failed", "message": "插件未能完成交易查询",
        "upstream_error": {"code": "host_limited", "message": "profile mismatch"}}, cfg=_live())
    r = await c.buy("600000", 100, 10.5)
    assert not r.ok and not r.unconfirmed
    assert r.error_class == "host_limited"


@pytest.mark.asyncio
async def test_cancel_requires_security():
    c = FakeTrade(cfg=_live())
    r = await c.cancel("123456")
    assert not r.ok and r.code == "security_required"
    assert len(c.calls) == 1 and c.calls[0][2]["command"] == "cmd_qu_weituo"

    c2 = FakeTrade(cfg=_live())
    r2 = await c2.cancel("123456", security={"market": "XSHG", "code": "600000"})
    assert r2.ok
    payload = c2.calls[0][2]
    assert payload["contractNumber"] == "123456"
    assert payload["security"] == {"market": "XSHG", "code": "600000"}
    assert 8 <= len(payload["clientRequestId"]) <= 128


@pytest.mark.asyncio
async def test_readonly_queries_use_native_commands():
    c = FakeTrade()
    await c.balance()
    await c.position()
    await c.orders_active()
    assert [x[2]["command"] for x in c.calls] == [
        "cmd_qu_zijin", "cmd_qu_gupiao", "cmd_qu_weituo"]
