"""MarketService 2.0.1：行情只走 kkdate，失败明确报错、不回退 guling。

历史版本有 FQGate→受控端兜底；职责拆分后兜底被删除，这些测试锁住新契约：
- 成功时 source 固定 ``kkdate``；
- kkdate 不可用时抛 ``MarketUnavailable``，即使有在线受控端也不发行情 RPC；
- 批量快照按 200 一批，不再按市场分组。
"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.clients.kkdate import KKDateClient, KKDateUnavailable
from quant_desk.clients.market import MarketService, MarketUnavailable
from quant_desk.clients.trader import TraderClient
from quant_desk.relay.hub import TraderHub, TraderSession


class MockWS:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send_text(self, text: str) -> None:
        self.sent.append(text)


class FakeKKDate(KKDateClient):
    def __init__(self, response: Any = None, error: Exception | None = None):
        self._fake = response
        self._error = error

    async def quote(self, securities, market_group: str = "cn") -> Any:
        if self._error:
            raise self._error
        return self._fake

    async def klines(self, market: str, code: str, **kw: Any) -> Any:
        if self._error:
            raise self._error
        return self._fake


def _trader_with_session() -> tuple[TraderClient, MockWS]:
    hub = TraderHub(call_timeout_secs=1.0)
    ws = MockWS()
    hub.attach(TraderSession(device_id="d", ws=ws))
    return TraderClient(hub), ws


@pytest.mark.asyncio
async def test_quote_uses_kkdate():
    fqgate = FakeKKDate(response={"USHA600000": {"price": 8.5}})
    market = MarketService(fqgate)
    source, data = await market.quote(["USHA600000"])
    assert source == "kkdate"
    assert data["USHA600000"]["price"] == 8.5


@pytest.mark.asyncio
async def test_quote_does_not_fallback_to_trader():
    fqgate = FakeKKDate(error=KKDateUnavailable("down"))
    trader, ws = _trader_with_session()
    market = MarketService(fqgate, trader)

    with pytest.raises(MarketUnavailable, match="kkdate 行情不可用"):
        await market.quote(["USHA600000"])
    assert ws.sent == [], "2.0.1 起行情不再走 guling 受控端兜底"


@pytest.mark.asyncio
async def test_quote_down_is_short_circuited():
    fqgate = FakeKKDate(error=KKDateUnavailable("down"))
    market = MarketService(fqgate)
    with pytest.raises(MarketUnavailable):
        await market.quote(["USHA600000"])
    with pytest.raises(MarketUnavailable, match="近期连接失败|down"):
        await market.quote(["USHA600000"])


@pytest.mark.asyncio
async def test_klines_uses_kkdate():
    rows = [{"date": "2026-01-01", "close": 8.0}]
    market = MarketService(FakeKKDate(response=rows))
    source, result = await market.klines("USHA", "600000", count=1)
    assert source == "kkdate"
    assert result == rows


@pytest.mark.asyncio
async def test_klines_error_is_market_unavailable():
    market = MarketService(FakeKKDate(error=KKDateUnavailable("boom")))
    with pytest.raises(MarketUnavailable, match="kkdate K 线不可用"):
        await market.klines("USHA", "600000", count=1)


@pytest.mark.asyncio
async def test_catalog_cn_is_explicitly_unsupported():
    market = MarketService(FakeKKDate())
    with pytest.raises(MarketUnavailable, match="暂不提供 A 股证券目录"):
        await market.catalog_cn()


class _RecordingQuoteKKDate:
    """记录每批证券，验证批量快照不再按市场拆批。"""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []
        self.groups: list[str] = []

    async def quote(self, securities, market_group: str = "cn"):
        self.batches.append(list(securities))
        self.groups.append(market_group)
        rows = [{"5": s, "10": "10.5", "6": "10.0", "13": "100000",
                 "19": "1050000", "55": s} for s in securities]
        return {"records": [rows]}


@pytest.mark.asyncio
async def test_quote_snapshots_batches_flat_by_200():
    fqgate = _RecordingQuoteKKDate()
    market = MarketService(fqgate)
    symbols = [f"USHA{600000 + i}" for i in range(150)] + ["USZA000001", "USZA002346"]
    rows = await market.quote_snapshots(symbols, batch_size=300)
    assert len(rows) == 152
    # 上限压到 200：150+2 一批即可
    assert [len(b) for b in fqgate.batches] == [152]


@pytest.mark.asyncio
async def test_quote_snapshots_preserves_prev_close():
    market = MarketService(_RecordingQuoteKKDate())
    rows = await market.quote_snapshots(["USZA300750"])
    assert rows == [{
        "symbol": "USZA300750", "market": "USZA", "code": "300750",
        "name": "USZA300750", "price": 10.5, "prev_close": 10.0,
        "change": 0.5, "pctChg": 5.0,
        "volume": 100000.0, "amount": 1050000.0,
        "turnoverRate": None, "ts": None,
    }]


@pytest.mark.parametrize("prev_close", ["0", "", None])
@pytest.mark.asyncio
async def test_quote_snapshot_without_prev_close_keeps_change_none(prev_close):
    """缺昨收（新股/异常行）时涨跌额/幅保持 None，不能拿 0 当昨收算出 +inf%。"""
    class _NoPrev:
        async def quote(self, securities, market_group: str = "cn"):
            return {"records": [[{"5": "USHA600519", "10": "10.5", "6": prev_close, "55": "贵州茅台"}]]}

    rows = await MarketService(_NoPrev()).quote_snapshots(["USHA600519"])
    assert rows[0]["change"] is None
    assert rows[0]["pctChg"] is None
    assert rows[0]["turnoverRate"] is None


@pytest.mark.asyncio
async def test_quote_snapshot_parses_timestamp_and_optional_turnover():
    class _WithMeta:
        async def quote(self, securities, market_group: str = "cn"):
            return {"records": [[{
                "5": "USHA600519", "10": "10.5", "6": "10.0", "55": "贵州茅台",
                "ts": "2026-12-19T02:30:00+00:00", "turnoverRate": "0.42",
            }]]}

    rows = await MarketService(_WithMeta()).quote_snapshots(["USHA600519"])
    assert rows[0]["ts"] == 1797647400000


@pytest.mark.asyncio
async def test_quote_snapshots_missing_turnover_stays_none():
    """缺 13/19 字段时留 None，真零成交才是 0.0——下游靠这个区分停牌与缺数。"""
    class _Partial:
        async def quote(self, securities, market_group: str = "cn"):
            rows = [{"5": s, "10": "10.5", "6": "10.0", "55": s} for s in securities]
            rows.append({"5": "USHA600001", "10": "9.0", "6": "9.0",
                         "13": "0", "19": "0", "55": "USHA600001"})
            return {"records": [rows]}

    rows = await MarketService(_Partial()).quote_snapshots(
        ["USHA600519", "USHA600001"])
    by_symbol = {r["symbol"]: r for r in rows}
    assert by_symbol["USHA600519"]["volume"] is None
    assert by_symbol["USHA600519"]["amount"] is None
    assert by_symbol["USHA600001"]["amount"] == 0.0


@pytest.mark.asyncio
async def test_quote_snapshots_strict_raises_when_all_batches_fail():
    market = MarketService(FakeKKDate(error=KKDateUnavailable("down")))
    with pytest.raises(MarketUnavailable, match="批量行情失败"):
        await market.quote_snapshots(["USHA600519"], strict=True)


def test_kkdate_down_ttl_covers_a_few_ui_polls():
    from quant_desk.clients.market import _KKDATE_DOWN_TTL

    assert _KKDATE_DOWN_TTL >= 30.0
