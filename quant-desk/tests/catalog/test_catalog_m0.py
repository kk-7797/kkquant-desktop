"""M0 能力目录单测（T-AGT-003～007，REQ-AGT-05～09、45）。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.catalog.collector import (
    collect_from_agent_tools,
    collect_from_openapi,
    collect_from_tauri_lib,
)
from quant_desk.catalog.coverage import WhitelistError, build_coverage
from quant_desk.catalog.exporter import assert_same_source, to_mcp_tools, to_openai_tools
from quant_desk.catalog.merger import merge_routes
from quant_desk.catalog.models import CapabilityEntry
from quant_desk.catalog.risk import (
    RiskPolicyError,
    normalize_risk_level,
    validate_confirmation,
)
from quant_desk.catalog.store import ApprovalRequired, CatalogStore
from quant_desk.catalog.versioning import diff_entries, requires_approval


def _entry(cid: str, route: str, risk: str = "read", scope: str = "read",
           confirmation: str = "none", method: str = "GET",
           source_system: str = "quant-desk") -> CapabilityEntry:
    return CapabilityEntry(
        capability_id=cid,
        semantic_name=f"{cid} 语义",
        source_system=source_system,
        route=route,
        method=method,
        input_schema={"type": "object"},
        output_schema={"type": "object"},
        risk_level=risk,
        required_scope=scope,
        idempotency="none",
        timeout_ms=15000,
        rate_limit="",
        confirmation=confirmation,
        rollback_ref=None,
        contract_version="v1",
    )


# ---------------------------------------------------------------------------
# 风险分级
# ---------------------------------------------------------------------------
def test_normalize_unknown_risk_defaults_to_capital():
    assert normalize_risk_level("unknown") == "capital"
    assert normalize_risk_level(None) == "capital"
    assert normalize_risk_level("read") == "read"


def test_capital_confirm_cannot_be_downgraded():
    with pytest.raises(RiskPolicyError):
        validate_confirmation("capital", "single")
    assert validate_confirmation("capital", "dual_sign") == "dual_sign"
    assert validate_confirmation("read", "none") == "none"


# ---------------------------------------------------------------------------
# 12 字段完备性
# ---------------------------------------------------------------------------
def test_complete_entry_has_no_missing_fields():
    assert _entry("get_quote", "/v1/quote").missing_fields() == []


def test_entry_with_blank_route_reports_missing():
    entry = CapabilityEntry(capability_id="x", semantic_name="", source_system="",
                            route="", input_schema={}, output_schema={},
                            risk_level="read", required_scope="read")
    missing = entry.missing_fields()
    assert "semantic_name" in missing and "route" in missing
    assert entry.is_complete() is False


# ---------------------------------------------------------------------------
# 三来源采集
# ---------------------------------------------------------------------------
def test_collect_from_openapi_paths_and_methods():
    spec = {
        "paths": {
            "/v1/quote": {
                "get": {
                    "operationId": "quote",
                    "parameters": [
                        {"name": "symbol", "in": "query", "required": True,
                         "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"content": {"application/json": {"schema": {}}}}},
                }
            }
        }
    }
    routes = collect_from_openapi(spec, "kkdate")
    assert len(routes) == 1
    route = routes[0]
    assert route.method == "GET" and route.route == "/v1/quote"
    assert route.input_schema["properties"]["symbol"]["type"] == "string"


def test_collect_from_tauri_handlers_dedupes_and_strips_path():
    text = """
    .invoke_handler(tauri::generate_handler![
        commands::place_order,
        commands::cancel_order,
        commands::place_order, // duplicated
    ])
    """
    routes = collect_from_tauri_lib(text)
    names = sorted(r.route for r in routes)
    assert names == ["tauri://ipc/cancel_order", "tauri://ipc/place_order"]
    assert all(r.method == "IPC" for r in routes)


def test_collect_from_agent_tools_maps_contract_fields():
    tools = [{
        "name": "quick_trade",
        "description": "快速下单",
        "scope": "capital",
        "riskLevel": "capital",
        "idempotency": "required",
        "version": "v2",
        "backend": {"route": "/api/agent/v1/quick-trade", "method": "post"},
        "parameters": {"type": "object"},
    }]
    routes = collect_from_agent_tools(tools, "wang-z")
    assert routes[0].required_scope == "capital"
    assert routes[0].idempotency == "required"
    assert routes[0].contract_version == "v2"
    assert routes[0].method == "POST"


# ---------------------------------------------------------------------------
# 合并与冲突裁决
# ---------------------------------------------------------------------------
def test_merge_prefers_runtime_route_and_reports_conflict():
    openapi_route = collect_from_openapi(
        {"paths": {"/x": {"get": {"responses": {"200": {}}}}}}, "kkdate")[0]
    contract_route = collect_from_agent_tools(
        [{"name": "x", "backend": {"route": "/x", "method": "get"},
          "inputSchema": {"type": "object", "properties": {"a": {"type": "string"}}}}],
        "kkdate")[0]
    result = merge_routes([contract_route, openapi_route])
    assert result.duplicates_removed == 1
    assert len(result.conflicts) == 1
    assert result.conflicts[0].resolution == "runtime_preferred:openapi"
    assert result.routes[0].origin == "openapi"


# ---------------------------------------------------------------------------
# 覆盖率
# ---------------------------------------------------------------------------
def test_coverage_counts_unmanaged_and_requires_whitelist_reason(tmp_path: Path):
    enumerable = collect_from_openapi(
        {"paths": {"/a": {"get": {}}, "/b": {"get": {}}}}, "kkdate")
    managed = [_entry("a", "/a", source_system="kkdate")]
    report = build_coverage(enumerable, managed, {}, [])
    assert report.total_enumerable == 2 and report.managed == 1
    assert report.coverage_rate == 0.5
    assert len(report.unmanaged) == 1 and report.unmanaged[0]["key"][2] == "/b"

    with pytest.raises(WhitelistError):
        build_coverage(enumerable, managed,
                       {("kkdate", "GET", "/b"): {"reason": "", "responsible": ""}}, [])


def test_coverage_whitelisted_counts_as_explained_not_managed():
    enumerable = collect_from_openapi({"paths": {"/b": {"get": {}}}}, "kkdate")
    report = build_coverage(
        enumerable, [],
        {("kkdate", "GET", "/b"): {"reason": "仅人工", "responsible": "ops"}}, [])
    assert report.managed == 0
    assert report.unmanaged[0]["whitelisted"] is True


# ---------------------------------------------------------------------------
# 版本差异与发布/回退
# ---------------------------------------------------------------------------
def test_write_capability_requires_approval():
    old = [_entry("a", "/a", risk="read")]
    new = old + [_entry("w", "/w", risk="reversible_write", scope="reversible_write",
                        confirmation="single", method="POST")]
    changes = diff_entries(old, new)
    assert requires_approval(changes) is True


def test_read_only_change_needs_no_approval():
    old = [_entry("a", "/a")]
    new = old + [_entry("b", "/b")]
    assert requires_approval(diff_entries(old, new)) is False


def test_store_publish_rollback_roundtrip(tmp_path: Path):
    store = CatalogStore(tmp_path / "catalog.json")
    read_v1 = [_entry("a", "/a")]
    v1 = store.publish(read_v1, note="初始只读")
    assert v1.version == 1

    write_entries = read_v1 + [
        _entry("w", "/w", risk="reversible_write", scope="reversible_write",
               confirmation="single", method="POST")]
    with pytest.raises(ApprovalRequired):
        store.publish(write_entries)

    v2 = store.publish(write_entries, approval_id="APR-1", note="新增写能力")
    assert v2.version == 2
    assert store.current().version == 2

    v3 = store.rollback(1)
    assert v3.version == 3
    assert [e.capability_id for e in store.current().capability_entries()] == ["a"]
    assert v3.approval_id == "rollback:1"


# ---------------------------------------------------------------------------
# 同源导出
# ---------------------------------------------------------------------------
def test_mcp_and_openai_exports_are_same_source():
    entries = [_entry("a", "/a"), _entry("b", "/b")]
    assert_same_source(entries)
    assert len(to_mcp_tools(entries)) == len(to_openai_tools(entries)) == 2
