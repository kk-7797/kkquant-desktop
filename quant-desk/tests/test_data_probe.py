"""探测用例的执行编排测试：用 stub 客户端，不打真网关。"""
from __future__ import annotations

import time

import pytest

from quant_desk.data.probe import classify_exception, probe_fqgate
from quant_desk.data.registry import (
    STATUS_ABSENT,
    STATUS_ERROR,
    STATUS_OK,
    STATUS_UNKNOWN,
    STATUS_UNSUPPORTED,
)


def _ok_records(rows):
    return {"code": 0, "data": {"records": rows}}


class OkClient:
    """按 kkdate 最小响应形状返回，足够让 12 个用例全过。"""

    async def health(self):
        return {"connected": True}

    async def quote(self, symbols):
        # kkdate 支持沪深混批，不再要求按市场分组；按请求数量返回，避免被当成空结果
        rows = [{"5": s, "6": 9.8, "10": 10.2, "13": 1000, "19": 10200}
                for s in symbols]
        return _ok_records([rows])

    async def klines(self, market, code, count=5, interval="day"):
        return [{"date": "2026-11-27", "open": 10, "high": 10.5,
                 "low": 9.9, "close": 10.2, "volume": 1000}]

    async def depth(self, symbols):
        return _ok_records([[{"bid": 10.1, "ask": 10.2}]])

    async def tick(self, market, code):
        return _ok_records([[{"time": "09:30", "price": 10.1, "volume": 100}]])

    async def corporate_action(self, market, code):
        return {"code": 0, "data": {"records": []}}

    async def intraday(self, market, code):
        return _ok_records([[{"time": "09:31", "price": 10.1}]])

    async def trading_days(self, start, end):
        return _ok_records([{"date": "2026-11-27", "is_open": 1}])

    async def stock_cn(self, limit=5, offset=0):
        return _ok_records([{"5": "USHA600519", "10": "贵州茅台"}])

    async def trading_status(self, market, code):
        return {"code": 0, "data": {"status": "open"}}


class DownClient:
    async def health(self):
        raise RuntimeError("FQGate 不可达（未安装/未启动）：127.0.0.1:17281")


class HungClient:
    """网关在监听但卡死：健康检查也超时，不能逐项烧预算。"""

    async def health(self):
        raise RuntimeError("FQGate 未响应（连接 0.5s / 响应 6.0s 内超时）：/v1/market/health")


class MinuteUnsupportedClient(OkClient):
    async def klines(self, market, code, count=5, interval="day"):
        if interval != "day":
            raise RuntimeError("HTTP 404 方法不支持")
        return await super().klines(market, code, count, interval)


@pytest.mark.asyncio
async def test_all_cases_green() -> None:
    results = await probe_fqgate(OkClient())
    assert len(results) == 12
    assert [r.case for r in results][0] == "PB-01"
    assert all(r.status == STATUS_OK for r in results), [
        (r.case, r.status, r.error_msg) for r in results if r.status != STATUS_OK
    ]
    capsule = {r.capability for r in results if r.capability}
    assert "bar.daily" in capsule and "universe.cn" in capsule


@pytest.mark.asyncio
async def test_gateway_down_short_circuits_without_12_timeouts() -> None:
    started = time.perf_counter()
    results = await probe_fqgate(DownClient())
    elapsed = time.perf_counter() - started
    assert len(results) == 12
    assert all(r.status == STATUS_ABSENT for r in results)
    assert results[1].error_msg.startswith("网关未就绪")
    # 短路后不该再逐项等 connect 超时
    assert elapsed < 2.0


@pytest.mark.asyncio
async def test_hung_gateway_also_short_circuits() -> None:
    started = time.perf_counter()
    results = await probe_fqgate(HungClient())
    elapsed = time.perf_counter() - started
    assert all(r.status == "timeout" for r in results)
    assert results[1].error_msg.startswith("网关未响应")
    assert elapsed < 2.0


@pytest.mark.asyncio
async def test_single_case_failure_does_not_affect_others() -> None:
    results = await probe_fqgate(MinuteUnsupportedClient())
    by_cap = {r.capability: r for r in results if r.capability}
    assert by_cap["bar.minute"].status == STATUS_UNSUPPORTED
    assert by_cap["bar.daily"].status == STATUS_OK
    assert by_cap["quote.snapshot"].status == STATUS_OK


def test_kkdate_unsupported_wording_is_classified_as_unsupported() -> None:
    """「暂不提供该能力」是 kkdate 客户端自己的话术，不能落成红「异常」。"""
    status, error_class = classify_exception(
        RuntimeError("kkdate 行情网关暂不提供该能力：逐笔成交"))
    assert status == STATUS_UNSUPPORTED
    assert error_class == "unsupported"


def test_real_failure_still_classified_as_error() -> None:
    status, error_class = classify_exception(
        RuntimeError("kkdate 行情网关请求失败（HTTP 500）：upstream broke"))
    assert status == STATUS_ERROR
    assert error_class == "error"


class SlowClient(OkClient):
    async def klines(self, market, code, count=5, interval="day"):
        import asyncio
        await asyncio.sleep(2.0)
        return await super().klines(market, code, count, interval)


@pytest.mark.asyncio
async def test_total_budget_marks_remaining_as_unknown() -> None:
    results = await probe_fqgate(SlowClient(), budget_secs=1.5)
    statuses = {r.status for r in results}
    assert STATUS_UNKNOWN in statuses
    assert any(r.error_class == "budget_exhausted" for r in results)


class CalendarUnsupportedClient(OkClient):
    """网关没有日历端点（本机 kkdate 的默认形态），但日线照常有。"""

    def __init__(self, bars: list[dict] | None = None) -> None:
        self.bars = bars if bars is not None else [
            {"date": "2026-12-08"}, {"date": "2026-12-09"},
            {"date": "2026-12-10"}, {"date": "2026-12-11"}, {"date": "2026-12-14"},
        ]

    async def trading_days(self, start, end):
        raise RuntimeError("kkdate 行情网关暂不提供该能力：交易日历")

    async def klines(self, market, code, *, start_date=None, end_date=None,
                     interval="day", adjust="forward", **_):
        assert (market, code) == ("SH", "000001"), "反推只认上证指数"
        return list(self.bars)


@pytest.mark.asyncio
async def test_calendar_probe_falls_back_to_index_bars() -> None:
    """日历端点不支持时，探测按指数日线反推，不能记成「不支持」——功能其实能用。"""
    results = await probe_fqgate(CalendarUnsupportedClient())
    by_cap = {r.capability: r for r in results if r.capability}
    calendar = by_cap["calendar.trading"]
    assert calendar.status == STATUS_OK
    assert "反推" in calendar.detail
    assert "5 个交易日" in calendar.detail


@pytest.mark.asyncio
async def test_calendar_probe_reports_original_reason_when_both_fail() -> None:
    results = await probe_fqgate(CalendarUnsupportedClient(bars=[]))
    by_cap = {r.capability: r for r in results if r.capability}
    calendar = by_cap["calendar.trading"]
    # 两条路都断了：保留网关那边的原话（「暂不提供该能力」），不换成反推的失败
    assert calendar.status == STATUS_UNSUPPORTED
    assert "暂不提供该能力" in calendar.error_msg
