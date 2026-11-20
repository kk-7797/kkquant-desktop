"""quant_desk.ai.train.fetch_real_rows 测试 —— 真实日线取数路径。

不依赖 FQGate 进程，也不真正发网络请求：用 monkeypatch 把
``quant_desk.clients.fqgate.FQGateClient`` 换成桩客户端，覆盖三种结局：
- 成功：klines 返回非空列表 → 原样返回，且 market/code 正确拆分、count/interval 透传、正常 aclose
- FQGate 不可用（抛 FQGateUnavailable）→ 返回 None（不向上抛，交由调用方回退合成数据）
- 返回空列表 → 返回 None

依赖 torch：train.py 顶层经 models 依赖 torch，缺失时整文件跳过（与 test_ai_train 一致）。
"""
from __future__ import annotations

import asyncio

import pytest

torch = pytest.importorskip("torch")

from quant_desk.ai import train as train_mod
from quant_desk.clients.fqgate import FQGateUnavailable


class _StubFQGateClient:
    """记录 klines/aclose 调用；klines 按预设返回结果或抛出异常。"""

    def __init__(self, *, result=None, error=None):
        self._result = result
        self._error = error
        self.klines_calls: list[tuple] = []
        self.closed = False

    async def klines(self, market, code, *, count=None, interval="day", **kwargs):
        self.klines_calls.append((market, code, count, interval))
        if self._error is not None:
            raise self._error
        return self._result

    async def aclose(self):
        self.closed = True


def _patch_client(monkeypatch, **stub_kwargs):
    stub = _StubFQGateClient(**stub_kwargs)
    monkeypatch.setattr("quant_desk.clients.fqgate.FQGateClient", lambda: stub)
    return stub


_SAMPLE_ROWS = [
    {"date": "2026-10-22", "open": 9.66, "high": 9.73, "low": 9.55,
     "close": 9.62, "volume": 62529869.0, "amount": 602885520.0},
    {"date": "2026-10-23", "open": 9.69, "high": 9.73, "low": 9.52,
     "close": 9.53, "volume": 75592632.0, "amount": 726344400.0},
]


def test_fetch_real_rows_success(monkeypatch):
    stub = _patch_client(monkeypatch, result=_SAMPLE_ROWS)
    rows = asyncio.run(train_mod.fetch_real_rows("USHA600000", count=100))
    assert rows == _SAMPLE_ROWS
    # market/code 拆分正确，count/interval 透传，且正常 aclose
    assert stub.klines_calls == [("USHA", "600000", 100, "day")]
    assert stub.closed is True


def test_fetch_real_rows_unavailable_returns_none(monkeypatch):
    stub = _patch_client(monkeypatch, error=FQGateUnavailable("网关未启动"))
    rows = asyncio.run(train_mod.fetch_real_rows("USHA600000"))
    assert rows is None
    # 异常发生在 klines，未走到 aclose
    assert stub.closed is False


def test_fetch_real_rows_empty_returns_none(monkeypatch):
    stub = _patch_client(monkeypatch, result=[])
    rows = asyncio.run(train_mod.fetch_real_rows("USHA600000"))
    assert rows is None
    assert stub.closed is True
