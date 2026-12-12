"""联调适配层测试（默认不联网，全部注入 fake）。"""
from __future__ import annotations

from typing import Any

import pytest

from quant_desk.console.integrations.agent_read import AgentChatReadInvoker
from quant_desk.console.integrations.fetcher import (
    FetcherUnavailable,
    HttpxFetcher,
    InMemoryFetcher,
    NullFetcher,
)
from quant_desk.console.integrations.openapi import OpenApiCollector
from quant_desk.console.integrations.prometheus import (
    PrometheusExporter,
    render_prometheus,
)
from quant_desk.console.integrations.speech import HttpAsrGateway, HttpTtsGateway
from quant_desk.console.integrations.trade_executor import AgentToolExecutorAdapter


# ---------------------------------------------------------------------------
# HTTP 采集
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_null_fetcher_never_networks():
    with pytest.raises(FetcherUnavailable):
        await NullFetcher().get_json("http://127.0.0.1:8787/openapi.json")


@pytest.mark.asyncio
async def test_httpx_fetcher_rejects_host_outside_whitelist():
    fetcher = HttpxFetcher(allowed_hosts={"api.local"})
    with pytest.raises(FetcherUnavailable):
        await fetcher.get_json("http://evil.example/openapi.json")


@pytest.mark.asyncio
async def test_openapi_collector_isolates_failed_source():
    spec = {"paths": {"/v1/quote": {"get": {"operationId": "quote",
                                            "responses": {"200": {}}}}}}
    fetcher = InMemoryFetcher({"http://k/date.json": spec})
    collector = OpenApiCollector(fetcher, {
        "kkdate": "http://k/date.json",
        "kktrade": "http://k/trade.json",
    })
    result = await collector.collect()
    assert result.errors and "kktrade" in result.errors
    assert [r.route for r in result.merge.routes] == ["/v1/quote"]


# ---------------------------------------------------------------------------
# Agent 只读白名单接线
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_agent_read_invoker_enforces_whitelist():
    received: list[str] = []

    class _Resp:
        reply_text = "行情 12.3"

    async def _chat(message: str) -> Any:
        received.append(message)
        return _Resp()

    invoker = AgentChatReadInvoker(_chat, allowed_tools=frozenset({"market_quote"}))
    out = await invoker.invoke("market_quote", {"securities": ["600519"]})
    assert out == "行情 12.3"
    assert "market_quote" in received[0]

    with pytest.raises(PermissionError):
        await invoker.invoke("place_order", {})


# ---------------------------------------------------------------------------
# Prometheus 导出
# ---------------------------------------------------------------------------
def test_render_prometheus_skips_missing_and_sanitizes_names():
    text = render_prometheus({"market.quote.latency_ms": 12,
                              "service.upstream.health": None})
    assert "# TYPE market_quote_latency_ms gauge" in text
    assert "market_quote_latency_ms 12" in text
    assert "service_upstream_health" not in text


@pytest.mark.asyncio
async def test_prometheus_exporter_uses_collector():
    class _Collector:
        async def collect(self, adapters: dict[str, Any]) -> Any:
            return type("R", (), {"values": {"a.b": 1.0}})()

    exporter = PrometheusExporter(_Collector(), {})
    text = await exporter.render()
    assert "a_b 1.0" in text


# ---------------------------------------------------------------------------
# ASR / TTS
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_speech_adapters_use_injected_transport():
    async def _asr(audio: bytes) -> dict[str, Any]:
        return {"text": "你好", "confidence": 0.92}

    async def _tts(text: str) -> bytes:
        return f"AUDIO:{text}".encode()

    text, confidence = await HttpAsrGateway(_asr).transcribe(b"wav")
    assert text == "你好" and confidence == 0.92
    assert await HttpTtsGateway(_tts).synthesize("完成") == b"AUDIO:\xe5\xae\x8c\xe6\x88\x90"


# ---------------------------------------------------------------------------
# 交易执行器透传
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_trade_executor_adapter_passes_context():
    captured: dict[str, Any] = {}

    async def _execute(capability_id: str, args: dict[str, Any],
                       context: dict[str, str]) -> Any:
        captured.update({"cid": capability_id, "args": args, "context": context})
        return {"ok": True}

    adapter = AgentToolExecutorAdapter(
        _execute, context_provider=lambda: {"idempotencyKey": "k1",
                                            "contractVersion": "v2"})
    result = await adapter.invoke("place_order", {"symbol": "600519"})
    assert result == {"ok": True}
    assert captured["context"] == {"idempotencyKey": "k1", "contractVersion": "v2"}
