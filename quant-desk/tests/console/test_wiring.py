"""控制面装配工厂测试（fake 依赖，端到端装配，不联网）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from quant_desk.catalog.models import CapabilityEntry
from quant_desk.console.config import ConsoleConfig
from quant_desk.console.invoke.local_read import LocalReadInvoker
from quant_desk.console.wiring import build_console_stack, install_console_stack


def _entry() -> CapabilityEntry:
    return CapabilityEntry(
        capability_id="market_quote", semantic_name="行情查询", source_system="quant-desk",
        route="/api/market/quote", method="GET",
        input_schema={"type": "object",
                      "properties": {"securities": {"type": "array"}},
                      "required": ["securities"]},
        output_schema={"type": "object"}, risk_level="read", required_scope="read",
        idempotency="none", timeout_ms=15000, rate_limit="", confirmation="none",
        rollback_ref=None, contract_version="v1")


def test_build_and_install_stack_end_to_end(tmp_path: Path):
    cfg = ConsoleConfig(host="127.0.0.1", base_dir=tmp_path)

    invoker = LocalReadInvoker()

    async def _quote(args: dict[str, Any]) -> dict[str, Any]:
        return {"price": 12.3, "securities": args.get("securities")}

    invoker.register("market_quote", _quote)

    stack = build_console_stack(cfg, read_invoker=invoker)
    stack.store.publish([_entry()], note="初始化")

    app = FastAPI()
    install_console_stack(app, stack)
    client = TestClient(app)

    health = client.get("/console/health").json()
    assert health["ok"] is True and health["catalog_version"] == 1

    response = client.post("/console/session/command", json={
        "session_id": "s1", "raw_text": "查询 600519 行情"})
    body = response.json()
    assert response.status_code == 200
    assert body["status"] == "ok"
    assert "12.3" in body["reply_text"]
