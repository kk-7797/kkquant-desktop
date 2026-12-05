"""回测引擎面（S3 / B4）：内置策略的撮合与绩效在 kkcore，客户端只取 K 线。

inproc 是本进程直接跑；http 是 K 线送进 kkcore、由内核跑完回传。同一份日线，
两边必须逐字段一致（``run`` / ``overfit`` / ``sweep``）。
"""
from __future__ import annotations

import asyncio
import json
import threading
from pathlib import Path

import pytest

from quant_desk import core, core_transport
from quant_desk.backtest import sample_klines
from quant_desk.config import Settings
from quant_desk.kkcore.bootstrap import Kernel, default_registry

BARS = 150


def _klines() -> list[dict]:
    return sample_klines("USHA", "600519", BARS)


def _without_refs(result: dict) -> dict:
    """``fills[].ref`` 是 backtrader 的进程级自增序号，同一进程跑两次都不同。

    它只用于内部对单，不参与「同一份 K 线是否算出同一个结果」的比对。
    """
    return {
        **result,
        "fills": [{k: v for k, v in fill.items() if k != "ref"}
                  for fill in result.get("fills", [])],
    }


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
        return future.result(timeout=120)

    def close(self) -> None:
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(timeout=5)


class _FakeResponse:
    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def read(self) -> bytes:
        return json.dumps(self._payload).encode()

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


def test_registry_exposes_backtest(tmp_path: Path) -> None:
    """内核侧句柄要能单独打开：策略清单与回测结果都由它给。"""
    registry = default_registry(Kernel(Settings(data_dir=tmp_path)))
    assert "backtest" in registry.names()
    registry.open("backtest")

    strategies = asyncio.run(registry.invoke("backtest", "strategies", [], {}))
    assert "sma_cross" in strategies and "buy_and_hold" in strategies

    result = asyncio.run(registry.invoke(
        "backtest", "run", [_klines()],
        {"strategy": "sma_cross", "cash": 1_000_000.0}))
    assert result["strategy"] == "sma_cross"
    assert result["bars"] == BARS
    # 内核回包要能直接进 JSON（FastAPI 序列化）：numpy 标量会在这里炸出来
    json.dumps(result, ensure_ascii=False)


async def test_remote_backtest_matches_inproc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("QD_CORE_MODE", raising=False)
    local = core.make_backtest_service()
    klines = _klines()
    expected = await local.run(klines, strategy="sma_cross", cash=1_000_000.0,
                               fast=5, slow=20)
    expected_overfit = await local.overfit(
        klines, strategy="sma_cross", cash=1_000_000.0, split_ratio=0.7)
    assert await local.strategies() == ["sma_cross", "buy_and_hold",
                                        "rsi_reversal", "kdj_reversal"]

    kernel = Kernel(Settings(data_dir=tmp_path))
    kernel_thread = _KernelThread(kernel)
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(core, "_core_open", kernel_thread.registry.open)
    monkeypatch.setattr(core, "_core_rpc", kernel_thread.call)
    remote = core.make_backtest_service()
    try:
        actual = await remote.run(klines, strategy="sma_cross", cash=1_000_000.0,
                                  fast=5, slow=20)
        actual_overfit = await remote.overfit(
            klines, strategy="sma_cross", cash=1_000_000.0, split_ratio=0.7)
        # 策略清单只问一次内核，之后走本地缓存
        assert await remote.strategies() == ["sma_cross", "buy_and_hold",
                                             "rsi_reversal", "kdj_reversal"]
    finally:
        kernel_thread.close()

    assert _without_refs(actual) == _without_refs(expected)
    assert actual_overfit == expected_overfit
    assert actual["trades"]["total"] > 0


async def test_remote_backtest_unavailable_keeps_501_semantics(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    """内核没有回测后端时，客户端要还原成 ``BacktestUnavailable``（端点回 501）。"""
    monkeypatch.setenv("QD_CORE_MODE", "http")
    monkeypatch.setattr(
        core_transport.urllib.request, "urlopen",
        lambda *args, **kwargs: _FakeResponse({
            "ok": False,
            "error": {"type": "BacktestUnavailable", "msg": "未安装 backtrader",
                      "code": "backtest_unavailable", "status": 501},
        }))
    service = core.make_backtest_service()
    service._opened = True   # 跳过 handles 握手，只验证错误映射
    with pytest.raises(core.BacktestUnavailable):
        await service.run(_klines())
