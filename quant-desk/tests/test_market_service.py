"""MarketService 兜底测试：FQGate 直连优先，失败走受控端，两者都挂则 MarketUnavailable。

兜底逻辑是行情可用性的最后一道保障——FQGate 30 天到期是常态，受控端兜底
让系统在 FQGate 续期前不至于完全失明。
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from quant_desk.clients.fqgate import FQGateClient, FQGateUnavailable
from quant_desk.clients.market import MarketService, MarketUnavailable
from quant_desk.clients.trader import TraderClient
from quant_desk.relay.hub import TraderHub, TraderSession


class MockWS:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


class FakeFQGate(FQGateClient):
    def __init__(self, response: Any = None, error: Exception | None = None):
        self._fake = response
        self._error = error

    async def _request(self, method: str, path: str,
                       payload: dict | None = None) -> Any:
        if self._error:
            raise self._error
        return self._fake


def _trader_with_session() -> tuple[TraderClient, MockWS]:
    hub = TraderHub(call_timeout_secs=1.0)
    ws = MockWS()
    hub.attach(TraderSession(device_id="d", ws=ws))
    return TraderClient(hub), ws



# --- quote: FQGate 直连 ---------------------------------------------------

@pytest.mark.asyncio
async def test_quote_fqgate_primary():
    fqgate = FakeFQGate(response={"USHA600000": {"price": 8.5}})
    hub = TraderHub()
    trader = TraderClient(hub)
    market = MarketService(fqgate, trader)
    source, data = await market.quote(["USHA600000"])
    assert source == "fqgate"
    assert data["USHA600000"]["price"] == 8.5


@pytest.mark.asyncio
async def test_quote_fallback_to_trader_when_fqgate_down():
    fqgate = FakeFQGate(error=FQGateUnavailable("down"))
    trader, ws = _trader_with_session()
    market = MarketService(fqgate, trader)

    task = asyncio.create_task(market.quote(["USHA600000"]))
    await asyncio.sleep(0.01)
    call = json.loads(ws.sent[0])
    assert call["method"] == "market.quote"
    hub = trader.hub
    hub.resolve_reply({"type": "reply", "id": call["id"], "ok": True,
                       "result": {"status": "succeed", "code": "ok",
                                  "data": {"USHA600000": {"price": 8.5}}}})
    source, data = await task
    assert source == "trader_fallback"
    assert data["USHA600000"]["price"] == 8.5


@pytest.mark.asyncio
async def test_quote_both_down_raises_market_unavailable():
    fqgate = FakeFQGate(error=FQGateUnavailable("down"))
    hub = TraderHub()  # 无在线受控端
    trader = TraderClient(hub)
    market = MarketService(fqgate, trader)
    with pytest.raises(MarketUnavailable, match="均不可用"):
        await market.quote(["USHA600000"])


@pytest.mark.asyncio
async def test_quote_fqgate_down_trader_returns_failure():
    fqgate = FakeFQGate(error=FQGateUnavailable("down"))
    trader, ws = _trader_with_session()
    market = MarketService(fqgate, trader)

    task = asyncio.create_task(market.quote(["USHA600000"]))
    await asyncio.sleep(0.01)
    call = json.loads(ws.sent[0])
    trader.hub.resolve_reply({"type": "reply", "id": call["id"], "ok": False,
                              "result": {"status": "failed", "code": "error",
                                         "error": {"message": "受控端行情挂了"}}})
    with pytest.raises(MarketUnavailable, match="受控端行情失败"):
        await task


# --- klines: FQGate 直连 --------------------------------------------------

@pytest.mark.asyncio
async def test_klines_fqgate_primary():
    rows = [{"date": "2026-01-01", "close": 8.0}]
    fqgate = FakeFQGate(response=rows)
    hub = TraderHub()
    trader = TraderClient(hub)
    market = MarketService(fqgate, trader)
    source, result = await market.klines("USHA", "600000", count=1)
    assert source == "fqgate"
    assert result == rows


@pytest.mark.asyncio
async def test_klines_fallback_to_trader():
    fqgate = FakeFQGate(error=FQGateUnavailable("down"))
    trader, ws = _trader_with_session()
    market = MarketService(fqgate, trader)

    task = asyncio.create_task(market.klines("USHA", "600000", count=1))
    await asyncio.sleep(0.01)
    call = json.loads(ws.sent[0])
    assert call["method"] == "market.klines"
    trader.hub.resolve_reply({"type": "reply", "id": call["id"], "ok": True,
                              "result": {"status": "succeed", "code": "ok",
                                         "data": {"klines": [{"date": "2026-01-01"}]}}})
    source, rows = await task
    assert source == "trader_fallback"
    assert rows == [{"date": "2026-01-01"}]


@pytest.mark.asyncio
async def test_klines_both_down_raises_market_unavailable():
    fqgate = FakeFQGate(error=FQGateUnavailable("down"))
    hub = TraderHub()
    trader = TraderClient(hub)
    market = MarketService(fqgate, trader)
    with pytest.raises(MarketUnavailable):
        await market.klines("USHA", "600000", count=1)


# --- klines 兜底返回归一化 ------------------------------------------------

@pytest.mark.asyncio
async def test_klines_fallback_list_data():
    fqgate = FakeFQGate(error=FQGateUnavailable("down"))
    trader, ws = _trader_with_session()
    market = MarketService(fqgate, trader)
    task = asyncio.create_task(market.klines("USHA", "600000", count=1))
    await asyncio.sleep(0.01)
    call = json.loads(ws.sent[0])
    trader.hub.resolve_reply({"type": "reply", "id": call["id"], "ok": True,
                              "result": {"status": "succeed", "code": "ok",
                                         "data": [{"date": "x"}]}})
    _, rows = await task
    assert rows == [{"date": "x"}]
