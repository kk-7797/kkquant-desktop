"""MarketService 可用性状态机单测（P1 / AC-02）。"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from quant_desk.clients import FQGateUnavailable
from quant_desk.clients.market import Availability, MarketService, MarketUnavailable


def _provider(health: object) -> SimpleNamespace:
    return SimpleNamespace(
        health=AsyncMock(return_value=health),
        quote=AsyncMock(return_value={}),
        klines=AsyncMock(return_value=[]),
    )


def test_probe_ok_sets_available():
    svc = MarketService(_provider({"status": "ok", "api_version": 1}))
    out = asyncio.run(svc.probe())
    assert out["status"] == Availability.AVAILABLE.value
    assert svc.availability()["status"] == Availability.AVAILABLE.value


def test_probe_degraded_when_health_degraded():
    svc = MarketService(_provider({"status": "degraded"}))
    asyncio.run(svc.probe())
    assert svc.availability()["status"] == Availability.DEGRADED.value


def test_probe_degraded_when_stale():
    svc = MarketService(_provider({"status": "ok", "stale": True}))
    asyncio.run(svc.probe())
    assert svc.availability()["status"] == Availability.DEGRADED.value


def test_probe_unavailable_short_circuits_business_calls():
    provider = SimpleNamespace(
        health=AsyncMock(side_effect=FQGateUnavailable("connection refused")),
        quote=AsyncMock(return_value={}),
        klines=AsyncMock(return_value=[]),
    )
    svc = MarketService(provider)
    asyncio.run(svc.probe())
    assert svc.availability()["status"] == Availability.UNAVAILABLE.value
    with pytest.raises(MarketUnavailable):
        asyncio.run(svc.quote(["SH600000"]))
    provider.quote.assert_not_awaited()
