"""能力目录引导测试（RawRoute → 12 字段条目 → 发布）。"""
from __future__ import annotations

from pathlib import Path

import pytest

from quant_desk.catalog.collector import RawRoute, collect_from_openapi
from quant_desk.catalog.store import ApprovalRequired, CatalogStore
from quant_desk.console.bootstrap import (
    bootstrap_catalog,
    capability_id_for,
    entries_from_routes,
    entry_from_raw,
)


def _route(system: str = "kkdate", method: str = "GET",
           route: str = "/v1/quote") -> RawRoute:
    return RawRoute(source_system=system, method=method, route=route,
                    input_schema={"type": "object"},
                    output_schema={"type": "object"},
                    semantic_name="quote", origin="openapi")


def test_capability_id_is_deterministic():
    assert capability_id_for(_route()) == "kkdate.get.v1_quote"
    assert capability_id_for(_route(route="/v1/orders/{id}/cancel")) == \
        "kkdate.get.v1_orders_id_cancel"


def test_entry_defaults_to_capital_fail_closed():
    entry = entry_from_raw(_route())
    assert entry.risk_level == "capital"
    assert entry.required_scope == "capital"
    assert entry.confirmation == "dual_sign"
    assert entry.idempotency == "required"
    assert entry.is_complete() is True


def test_risk_override_to_read():
    routes = collect_from_openapi(
        {"paths": {"/v1/quote": {"get": {"operationId": "quote",
                                         "responses": {"200": {}}}}}}, "kkdate")
    entries = entries_from_routes(routes, {"kkdate.get.v1_quote": "read"})
    assert entries[0].risk_level == "read"
    assert entries[0].confirmation == "none"
    assert entries[0].idempotency == "none"


def test_bootstrap_requires_approval_for_write(tmp_path: Path):
    store = CatalogStore(tmp_path / "catalog.json")
    routes = [_route()]
    with pytest.raises(ApprovalRequired):
        bootstrap_catalog(store, routes)
    version = bootstrap_catalog(store, routes,
                                risk_overrides={"kkdate.get.v1_quote": "read"},
                                note="只读引导")
    assert version.version == 1
    assert store.current().capability_entries()[0].risk_level == "read"
