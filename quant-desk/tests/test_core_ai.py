"""AI 推理面（S3 / B4）：内核持模型、客户端取行情，inproc 与 http 同结果。

inproc 是拆分前的形状（AIEngine 自己拉 K 线再算）；http 是 kkcore 持模型与缓存、
客户端按内核给的 ``need`` 取数后把行送进内核做纯计算。同一个标的、同一批 K 线，
两边必须给出逐字段一致的结果（``generated_at`` 除外）。
"""
from __future__ import annotations

import asyncio
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from quant_desk import core
from quant_desk.config import AIConfig, Settings
from quant_desk.kkcore.bootstrap import Kernel, default_registry


def _rows(n: int) -> list[dict[str, Any]]:
    """确定性的日线序列：价格缓慢上行并带周期性扰动，保证特征有区分度。"""
    start = date(2025, 1, 1)
    rows: list[dict[str, Any]] = []
    for i in range(n):
        close = 100.0 + i * 0.6 + (i % 7) * 0.3
        volume = 1000 + i * 13
        rows.append({
            "date": (start + timedelta(days=i)).isoformat(),
            "open": close - 0.4,
            "high": close + 0.9,
            "low": close - 1.1,
            "close": close,
            "volume": volume,
            "amount": close * volume,
        })
    return rows


class FakeMarket:
    """记录取数口径，返回与 count 等长的确定性日线。"""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def klines(self, market: str, code: str, count: int = 250,
                     **kwargs: Any) -> tuple[str, list[dict[str, Any]]]:
        self.calls.append({"market": market, "code": code,
                           "count": count, **kwargs})
        return "test", _rows(int(count or 0))


class _KernelThread:
    """在独立线程里跑 kkcore 的事件循环，模拟真实的独立进程边界。"""

    def __init__(self, kernel: Kernel) -> None:
        self.registry = default_registry(kernel)
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        asyncio.set_event_loop(self.loop)
        self.loop.run_forever()

    def call(self, handle: str, method: str, *args, **kwargs):
        future = asyncio.run_coroutine_threadsafe(
            self.registry.invoke(handle, method, list(args), dict(kwargs)),
            self.loop)
        return future.result(timeout=30)

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=5)


def _settings(tmp_path: Path) -> Settings:
    # 关掉模型加载：测试固定走规则基线，不受开发机上是否有 ai_model.onnx 影响
    return Settings(data_dir=tmp_path, ai=AIConfig(enabled=False))


def test_registry_exposes_ai(tmp_path: Path) -> None:
    """内核侧句柄要能被单独打开：风险开关与取数口径都从这里问。"""
    registry = default_registry(Kernel(_settings(tmp_path)))
    assert "ai" in registry.names()
    registry.open("ai")

    assert asyncio.run(registry.invoke("ai", "risk_enabled", [], {})) is False
    plan = asyncio.run(registry.invoke("ai", "plan", [], {}))
    assert plan == {"window": 30, "horizon": 5, "need": 45}


async def test_remote_ai_matches_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    local_market = FakeMarket()
    expected = await core.make_ai_service(settings, local_market).predict(
        "USHA", "600519")

    kernel = Kernel(settings)
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)
    remote_market = FakeMarket()
    remote = core.make_ai_service(settings, remote_market)
    try:
        actual = await remote.predict("USHA", "600519")
    finally:
        kernel_thread.close()

    # 客户端按内核给的 need 取数，取数口径两边一致
    assert local_market.calls[0]["count"] == 45
    assert remote_market.calls[0]["count"] == 45
    assert remote_market.calls[0]["interval"] == "day"

    expected.pop("generated_at")
    assert actual.pop("generated_at")
    assert actual == expected
    assert actual["kline_count"] == 45
    assert actual["source"] == "test"


async def test_remote_ai_without_risk_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """风险模型未启用：两边都说「关」，结果里也不含 risk_* / position_*。"""
    settings = _settings(tmp_path)
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    local = core.make_ai_service(settings, FakeMarket())
    assert await local.risk_enabled() is False
    local_result = await local.predict("USHA", "600519")
    assert "risk_prob" not in local_result
    assert "position_pct" not in local_result

    kernel = Kernel(settings)
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)
    remote = core.make_ai_service(settings, FakeMarket())
    try:
        assert await remote.risk_enabled() is False
        result = await remote.predict("USHA", "600519")
    finally:
        kernel_thread.close()

    assert "risk_prob" not in result
    assert "position_pct" not in result
