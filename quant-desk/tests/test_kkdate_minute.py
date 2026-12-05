"""kkdate 分钟线/分时取数口径：按交易日逐日取，别用一个跨周区间。"""
from __future__ import annotations

from datetime import date

import pytest

from quant_desk.clients.kkdate import KKDateClient, _recent_weekdays


def test_recent_weekdays_skips_weekend() -> None:
    saturday = date(2026, 12, 5)
    days = _recent_weekdays(saturday, 3)
    assert [d.isoformat() for d in days] == ["2026-12-04", "2026-12-03", "2026-12-02"]
    assert all(d.weekday() < 5 for d in days)


@pytest.mark.asyncio
async def test_minute_klines_use_single_day_windows(monkeypatch) -> None:
    client = KKDateClient()
    calls: list[tuple[date, date]] = []

    async def fake_bars_once(market, code, freq, start, end, adjustment):
        calls.append((start, end))
        if start.weekday() >= 5:
            return []
        return [{"trading_date": start.isoformat(),
                 "start_time": f"{start.isoformat()}T09:{30 + i // 60:02d}:{i % 60:02d}+08:00",
                 "open": 10, "high": 10, "low": 10, "close": 10,
                 "volume": 1} for i in range(240)]

    monkeypatch.setattr(client, "_bars_once", fake_bars_once)
    rows = await client.klines("XSHG", "600519", count=5, interval="1")

    assert len(rows) == 5
    # 每次只查一个交易日，且首日就是最近的工作日（今天周六 → 周五）
    assert calls and all(start == end for start, end in calls)
    assert calls[0][0].weekday() < 5


@pytest.mark.asyncio
async def test_minute_klines_fall_back_to_older_trading_day(monkeypatch) -> None:
    """今天没有分钟线时，继续往前找，而不是直接报 partial。"""
    client = KKDateClient()
    recent = _recent_weekdays(date.today(), 2)
    empty_day, data_day = recent[0], recent[1]

    async def fake_bars_once(market, code, freq, start, end, adjustment):
        if start == empty_day:
            return []
        return [{"trading_date": start.isoformat(),
                 "start_time": f"{start.isoformat()}T09:31:00+08:00",
                 "open": 10, "high": 10, "low": 10, "close": 10,
                 "volume": 1}]

    monkeypatch.setattr(client, "_bars_once", fake_bars_once)
    rows = await client.klines("XSHG", "600519", count=5, interval="1m")

    assert rows
    assert any(r["date"].startswith(data_day.isoformat()) for r in rows)
    # 今天的空结果不能把整批判失败
    assert all(not r["date"].startswith(empty_day.isoformat()) for r in rows)


@pytest.mark.asyncio
async def test_intraday_returns_latest_trading_day(monkeypatch) -> None:
    client = KKDateClient()
    recent = _recent_weekdays(date.today(), 2)
    target = recent[1]

    async def fake_klines(market, code, count=5, interval="day",
                          start_date=None, end_date=None, adjust="none"):
        if start_date == target.isoformat():
            return [{"date": f"{target.isoformat()} 09:31", "close": 10}]
        return []

    monkeypatch.setattr(client, "klines", fake_klines)
    data = await client.intraday("XSHG", "600519")

    assert data["data"]["trade_date"] == target.isoformat()
    assert len(data["data"]["items"]) == 1
