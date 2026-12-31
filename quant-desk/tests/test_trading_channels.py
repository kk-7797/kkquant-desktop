"""trading 包单元测试：specs + pregate + contract_gate + channel_registry。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from quant_desk.trading import (
    ALL_SPECS,
    KKTRADE_SPEC,
    ChannelRegistry,
    ContractGate,
    KKTradePreGate,
    desktop_specs,
    get_registry,
    get_spec,
    spec_to_dict,
)

# ── specs ──────────────────────────────────────────────────────

class TestSpecs:
    def test_single_kktrade_channel_registered(self):
        assert [s.code for s in ALL_SPECS] == ["kktrade"]

    def test_desktop_only_kktrade(self):
        codes = [s.code for s in desktop_specs()]
        assert codes == ["kktrade"]

    def test_get_spec(self):
        assert get_spec("kktrade") is KKTRADE_SPEC
        assert get_spec("nonexistent") is None

    def test_kktrade_market_codes(self):
        assert KKTRADE_SPEC.market_codes["北"] == "XBEI"

    def test_spec_to_dict(self):
        d = spec_to_dict(KKTRADE_SPEC)
        assert d["code"] == "kktrade"
        assert d["desktop_supported"] is True
        assert "buy" in d["capabilities"]
        assert d["price_type"] == "string"


# ── ContractGate ───────────────────────────────────────────────

class TestContractGate:
    def test_fqgate_buy_valid(self):
        cg = ContractGate(KKTRADE_SPEC)
        r = cg.check_order(
            operation="buy",
            idempotency_key="kk-abc12345",
            market="XSHG", code="600000",
            price="10.50", amount=100,
        )
        assert r.ok
        assert r.code == "ok"

    def test_fqgate_buy_invalid_price_float(self):
        cg = ContractGate(KKTRADE_SPEC)
        r = cg.check_order(
            operation="buy",
            idempotency_key="kk-abc12345",
            market="XSHG", code="600000",
            price=10.5, amount="100",  # float not allowed
        )
        assert not r.ok
        assert any("invalid_price" in v for v in r.violations)

    def test_fqgate_buy_invalid_market(self):
        cg = ContractGate(KKTRADE_SPEC)
        r = cg.check_order(
            operation="buy",
            idempotency_key="kk-abc12345",
            market="USHA", code="600000",  # USHA 不是交易侧市场码
            price="10.5", amount="100",
        )
        assert not r.ok
        assert any("invalid_market" in v for v in r.violations)

    def test_fqgate_cancel_without_security_is_ok(self):
        cg = ContractGate(KKTRADE_SPEC)
        r = cg.check_cancel(order_ref="CN123", security=None)
        assert r.ok

    def test_fqgate_cancel_with_security(self):
        cg = ContractGate(KKTRADE_SPEC)
        r = cg.check_cancel(order_ref="CN123", security={"market": "XSHG", "code": "600000"})
        assert r.ok

    def test_fqgate_modify_not_supported(self):
        cg = ContractGate(KKTRADE_SPEC)
        r = cg.check_capability("modify")
        assert not r.ok
        assert r.code == "not_supported"



# ── PreGate（mock 客户端）────────────────────────────────────

class TestKKTradePreGate:
    def test_not_available_without_client(self):
        pg = KKTradePreGate(client=None)
        result = asyncio.run(pg.probe())
        assert result.status == "not_available"
        assert not result.live_allowed

    def test_not_available_when_gateway_down(self):
        client = MagicMock()
        client.health = AsyncMock(side_effect=RuntimeError("gateway down"))
        client.client_state = AsyncMock(return_value=MagicMock(ok=False, data={}))
        pg = KKTradePreGate(client=client)
        result = asyncio.run(pg.probe(force=True))
        assert result.status == "not_available"
        assert not result.live_allowed


# ── ChannelRegistry ────────────────────────────────────────────

class TestChannelRegistry:
    def test_registry_has_only_kktrade(self):
        reg = ChannelRegistry()
        entries = reg.all_entries()
        assert len(entries) == 1

    def test_registry_desktop_only(self):
        reg = ChannelRegistry()
        entries = reg.desktop_entries()
        assert [e.spec.code for e in entries] == ["kktrade"]

    def test_registry_get(self):
        reg = ChannelRegistry()
        entry = reg.get("kktrade")
        assert entry is not None
        assert entry.spec.code == "kktrade"
        assert entry.contract_gate is not None

    def test_registry_configure_kktrade(self):
        reg = ChannelRegistry()
        client = MagicMock()
        reg.configure(kktrade_client=client)
        entry = reg.get("kktrade")
        assert entry.pregate is not None
        assert isinstance(entry.pregate, KKTradePreGate)

    def test_registry_probe_all_not_available(self):
        reg = ChannelRegistry()
        results = asyncio.run(reg.probe_all(force=True))
        assert len(results) == 1
        for r in results:
            assert r["pregate"]["status"] == "not_available"  # no clients configured

    def test_registry_singleton(self):
        r1 = get_registry()
        r2 = get_registry()
        assert r1 is r2

