"""日历对接：认 kkdate 的摘要式返回、按 covered_until 卡区间、请求路径与日期归一。

这三条锁的是「接上了但接错」这一类回归：能用旧形状解析却接不上新端点、
把没覆盖到的日子当休市、把 ``20261201`` 原样当 ISO 发出去。
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path

from quant_desk.trading_calendar import load_holidays, parse_calendar_payload, save_holidays

_SUMMARY = {
    "data": [
        {
            "trading_days": ["2026-01-05", "2026-01-06", "2026-01-07"],
            "holidays": [],
            "complete": True,
            "covered_until": "2026-01-07",
            "covers_today": False,
            "source": "tencent",
            "evidence": "index_daily:SH000001",
            "holiday_source": "derived",
            "reasons": [],
        }
    ],
    "partial": False,
}


def test_parse_calendar_payload_reads_kkdate_summary() -> None:
    payload = parse_calendar_payload(_SUMMARY)
    assert sorted(payload.days) == ["2026-01-05", "2026-01-06", "2026-01-07"]
    assert payload.complete is True
    assert payload.covered_until == "2026-01-07"
    assert payload.source == "tencent"
    # 认不出的形状返回空集合，绝不猜
    assert not parse_calendar_payload({"whatever": 1}).days


def test_parse_calendar_payload_reads_official_open_days() -> None:
    """放假日历给的未来开市日：指数反推永远排不出来，只能从这里拿。"""
    payload = parse_calendar_payload(
        {
            "data": [
                {
                    "trading_days": [],
                    "holidays": ["2026-12-25"],
                    "holiday_covered_until": "2026-12-31",
                    "open_days": ["2026-12-16", "20261217", "bad-day"],
                    "open_today": True,
                }
            ]
        }
    )
    assert payload.open_days == {"2026-12-16", "2026-12-17"}
    assert payload.holiday_covered_until == "2026-12-31"
    assert payload.open_today is True


def test_parse_calendar_payload_without_new_fields_stays_neutral() -> None:
    """老网关没有这三个字段：open_today 必须是 None，不能默认成「今天开市」。"""
    payload = parse_calendar_payload(_SUMMARY)
    assert payload.open_days == frozenset()
    assert payload.holiday_covered_until == ""
    assert payload.open_today is None


class _Account:
    """``storage_path`` 指向账本文件，数据目录取它的父目录（与真实账户一致）。"""

    def __init__(self, storage_path: Path, started_at: str) -> None:
        self.storage_path = storage_path
        self.started_at = started_at


class _SummaryGateway:
    """只覆到 01-07 的日历：01-08~01-30 是「没证据」，不是休市。"""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    async def trading_days(self, start_date: str, end_date: str):
        self.calls.append((start_date, end_date))
        return _SUMMARY


def test_sync_holidays_stops_at_covered_until(tmp_path: Path) -> None:
    from quant_desk.trading_calendar import sync_holidays

    save_holidays(tmp_path, [])
    account = _Account(tmp_path / "account.sqlite3", "2026-01-01")
    result = asyncio.run(
        sync_holidays(_SummaryGateway(), account, today=date(2026, 1, 31))
    )
    # 01-08 之后没有证据 → 一个字都不许写；01-02 是工作日却不在序列里 → 休市
    # （started_at 当天按口径不判，所以 01-01 不写）
    assert load_holidays(tmp_path) == {"2026-01-02"}
    assert result["judgedUntil"] == "2026-01-07"


def test_client_sends_iso_days_to_the_calendar_endpoint(monkeypatch) -> None:
    from quant_desk.clients import kkdate as kkdate_client

    seen: list[str] = []

    async def _fake_get(self, path: str):
        seen.append(path)
        return _SUMMARY

    monkeypatch.setattr(kkdate_client.KKDateClient, "_get", _fake_get, raising=False)
    client = kkdate_client.KKDateClient(base_url="http://127.0.0.1:8787")
    try:
        asyncio.run(client.trading_days("20260101", "20260131"))
    finally:
        close = getattr(client, "aclose", None) or getattr(client, "close", None)
        if close is not None:
            asyncio.run(close()) if asyncio.iscoroutinefunction(close) else close()
    assert seen == [
        "/v1/market/calendar/trading-days?start=2026-01-01&end=2026-01-31"
    ]
