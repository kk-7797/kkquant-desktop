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


# --- 失败缓存：不可用时不要每次都重付 2 秒 ---------------------------------

@pytest.mark.asyncio
async def test_unsupported_fallback_is_remembered():
    """受控端回「不支持行情」后，短期内的第二次调用应立刻判不可用、不再等回执。

    2026-11-28 实测：FQGate 没启动时 /api/risk/overview 与 /api/risk/control 各自
    稳定 2 秒（撞一次连接失败 + 等受控端回「方法 'market.quote' 不支持」），
    每次刷新页面都重付一遍。
    """
    fqgate = FakeFQGate(error=FQGateUnavailable("down"))
    trader, ws = _trader_with_session()
    market = MarketService(fqgate, trader)

    task = asyncio.create_task(market.quote(["USHA600000"]))
    await asyncio.sleep(0.01)
    call = json.loads(ws.sent[0])
    trader.hub.resolve_reply({"type": "reply", "id": call["id"], "ok": False,
                              "result": {"status": "failed", "code": "error",
                                         "error": {"message": "方法 'market.quote' 不支持"}}})
    with pytest.raises(MarketUnavailable, match="不支持"):
        await task

    sent_before = len(ws.sent)
    with pytest.raises(MarketUnavailable, match="不支持"):
        await market.quote(["USHA600000"])
    assert len(ws.sent) == sent_before, "缓存期内不该再发一轮 RPC 等 2 秒"


@pytest.mark.asyncio
async def test_generic_failure_is_not_cached():
    """普通失败（不是「不支持」）不能进缓存，否则受控端偶发失败会连带封掉后续调用。"""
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

    task2 = asyncio.create_task(market.quote(["USHA600000"]))
    await asyncio.sleep(0.01)
    assert len(ws.sent) == 2, "普通失败后仍要重新尝试"
    task2.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task2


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


# --- quote_snapshots: 按市场分组 -----------------------------------------

class _RecordingQuoteFQGate:
    """记录每次 quote 的证券列表，用来验证"同一批只查一个市场"。"""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []
        self.groups: list[str] = []

    async def quote(self, securities, market_group: str = "cn"):
        self.batches.append(list(securities))
        self.groups.append(market_group)
        assert len({s[:4] for s in securities}) == 1, "同一批混了多个市场"
        rows = [{"5": s, "10": "10.5", "6": "10.0", "13": "100000",
                 "19": "1050000", "55": s} for s in securities]
        return {"records": [rows]}


@pytest.mark.asyncio
async def test_quote_snapshots_splits_by_market():
    """FQGate realtime 同批混沪深会整批 400；快照必须按市场分组再切批。"""
    fqgate = _RecordingQuoteFQGate()
    market = MarketService(fqgate, TraderClient(TraderHub()))
    symbols = [f"USHA{600000 + i}" for i in range(150)] + ["USZA000001", "USZA002346"]
    rows = await market.quote_snapshots(symbols, batch_size=100)
    assert len(rows) == 152
    # 沪 150 只拆成 100+50 两批，深 2 只一批
    assert [len(b) for b in fqgate.batches] == [100, 50, 2]
    assert {b[0][:4] for b in fqgate.batches} == {"USHA", "USZA"}


@pytest.mark.asyncio
async def test_quote_snapshots_split_preserves_prev_close():
    """归一化必须带昨收：风险接口算今日浮动靠它，不能只剩最新价。"""
    fqgate = _RecordingQuoteFQGate()
    market = MarketService(fqgate, TraderClient(TraderHub()))
    rows = await market.quote_snapshots(["USZA300750"])
    assert rows == [{
        "symbol": "USZA300750", "market": "USZA", "code": "300750",
        "name": "USZA300750", "price": 10.5, "prev_close": 10.0,
        "volume": 100000.0, "amount": 1050000.0,
    }]


@pytest.mark.asyncio
async def test_quote_snapshots_strict_raises_when_all_batches_fail():
    """strict=True 时全批失败要抛错，调用方才能把「行情挂了」和「没报价」分开。"""
    market = MarketService(
        FakeFQGate(error=FQGateUnavailable("down")), TraderClient(TraderHub()))
    with pytest.raises(MarketUnavailable, match="批量行情失败"):
        await market.quote_snapshots(["USHA600519"], strict=True)


@pytest.mark.asyncio
async def test_quote_snapshots_constrained_to_cn_endpoint():
    """接口分组固定 cn：不能用市场前缀当 path（/realtime/USHA 会 404）。"""
    fqgate = _RecordingQuoteFQGate()
    market = MarketService(fqgate, TraderClient(TraderHub()))
    await market.quote_snapshots(["USHA600519"])
    assert fqgate.batches and fqgate.groups == ["cn"]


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


# --- 失败记忆期（2026-11-28 实测：TTL 太短会让每次刷新都重付 2 秒） ----------

def test_fqgate_down_ttl_covers_a_few_ui_polls():
    """前端 10s 一轮询，TTL 太短等于每刷一次页面又撞一次连接失败。"""
    from quant_desk.clients.market import _FQGATE_DOWN_TTL, _TRADER_DOWN_TTL

    assert _FQGATE_DOWN_TTL >= 60.0
    assert _TRADER_DOWN_TTL >= 30.0
