"""trading 包单元测试：specs + pregate + contract_gate + channel_registry。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from quant_desk.trading import (
    ALL_SPECS,
    KKTRADE_SPEC,
    GULING_SPEC,
    ChannelRegistry,
    ContractGate,
    FQGatePreGate,
    GulingPreGate,
    KKTradePreGate,
    desktop_specs,
    get_registry,
    get_spec,
    spec_to_dict,
)

# ── specs ──────────────────────────────────────────────────────

class TestSpecs:
    def test_four_channels_registered(self):
        assert [s.code for s in ALL_SPECS] == ["kktrade", "guling", "qmt", "paper"]

    def test_desktop_only_fqgate_guling(self):
        codes = [s.code for s in desktop_specs()]
        assert codes == ["kktrade"]

    def test_get_spec(self):
        assert get_spec("kktrade") is KKTRADE_SPEC
        assert get_spec("nonexistent") is None

    def test_fqgate_market_codes(self):
        assert KKTRADE_SPEC.market_codes["北"] == "XBEI"
        assert KKTRADE_SPEC.market_codes != GULING_SPEC.market_codes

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

    def test_guling_cancel_no_security_needed(self):
        cg = ContractGate(GULING_SPEC)
        r = cg.check_cancel(order_ref="entrust_123", security=None)
        assert r.ok

    def test_guling_modify_not_supported(self):
        cg = ContractGate(GULING_SPEC)
        r = cg.check_capability("modify")
        assert not r.ok
        assert r.code == "not_supported"

    def test_fqgate_modify_not_supported(self):
        cg = ContractGate(KKTRADE_SPEC)
        r = cg.check_capability("modify")
        assert not r.ok
        assert r.code == "not_supported"

    def test_guling_buy_float_price_ok(self):
        cg = ContractGate(GULING_SPEC)
        r = cg.check_order(
            operation="buy",
            idempotency_key="gl-12345678-1234-7abc-9def-1234567890ab",
            market="USHA", code="600000",
            price=10.5, amount=100,  # float/int ok for guling
        )
        assert r.ok

    def test_guling_buy_invalid_idempotency(self):
        cg = ContractGate(GULING_SPEC)
        r = cg.check_order(
            operation="buy",
            idempotency_key="bad-id",
            market="USHA", code="600000",
            price=10.5, amount=100,
        )
        assert not r.ok
        assert any("idempotency_key" in v for v in r.violations)


# ── PreGate（mock 客户端）────────────────────────────────────

class TestFQGatePreGate:
    def test_not_available_without_client(self):
        pg = FQGatePreGate(client=None)
        result = asyncio.run(pg.probe())
        assert result.status == "not_available"
        assert not result.live_allowed

    def test_query_blocked(self):
        client = MagicMock()
        client.client_state = AsyncMock(return_value=MagicMock(
            ok=True, data={"data": {"loggedIn": True, "running": True,
                                    "selectedAccount": "*12z", "tradingMode": "ordinary"}}
        ))
        client.summary = AsyncMock(return_value=MagicMock(
            ok=True, data={"data": {"partial": True}}
        ))
        client.xiadan_query = AsyncMock(return_value=MagicMock(
            ok=False, code="501", data={"errorCode": "xiadan_native_profile_mismatch:102"},
            message="profile mismatch"
        ))
        pg = FQGatePreGate(client=client)
        result = asyncio.run(pg.probe(force=True))
        assert result.status == "query_blocked"
        assert not result.live_allowed
        assert result.fields["logged_in"] is True
        assert result.fields["query_available"] is False
        assert "profile_mismatch" in (result.block_reason or "")

    def test_login_required(self):
        client = MagicMock()
        client.client_state = AsyncMock(return_value=MagicMock(
            ok=True, data={"data": {"loggedIn": False}}
        ))
        client.summary = AsyncMock(return_value=MagicMock(ok=False, data={}))
        client.xiadan_query = AsyncMock(return_value=MagicMock(ok=False, code="501", data={}))
        pg = FQGatePreGate(client=client)
        result = asyncio.run(pg.probe(force=True))
        assert result.status == "login_required"


class TestGulingPreGate:
    def test_not_available_without_trader(self):
        pg = GulingPreGate(trader=None)
        result = asyncio.run(pg.probe())
        assert result.status == "not_available"

    def test_ready(self):
        trader = MagicMock()
        hub = MagicMock()
        hub.online = True
        hub.pair_state = "bind_ok"
        trader._hub = hub
        trader.is_available = AsyncMock(return_value=True)
        pg = GulingPreGate(trader=trader)
        result = asyncio.run(pg.probe(force=True))
        assert result.status == "ready"
        assert result.live_allowed
        assert result.fields["hub_online"] is True

    def test_ready_with_real_trader_hub_attribute(self):
        """TraderClient 的真实属性名是 `hub`（不是 `_hub`），这里钉住回归。

        线上事故形态：受控端已配对（/api/health sessions=1），guling 通道却报
        "TraderHub 不可访问"——就是只读了 `_hub` 造成的。
        """
        trader = SimpleNamespace(hub=SimpleNamespace(online=True, pair_state="bind_ok"))
        pg = GulingPreGate(trader=trader)
        result = asyncio.run(pg.probe(force=True))
        assert result.status == "ready"
        assert result.live_allowed
        assert result.fields["hub_online"] is True
        assert result.details["trader_probe"] == "unsupported:fallback_to_hub"

    def test_login_required_when_hub_offline(self):
        trader = MagicMock()
        hub = MagicMock()
        hub.online = False
        hub.pair_state = "disconnected"
        trader._hub = hub
        trader.is_available = AsyncMock(return_value=False)
        pg = GulingPreGate(trader=trader)
        result = asyncio.run(pg.probe(force=True))
        assert result.status == "login_required"
        assert not result.live_allowed


# ── ChannelRegistry ────────────────────────────────────────────

class TestChannelRegistry:
    def test_registry_has_all_channels(self):
        reg = ChannelRegistry()
        entries = reg.all_entries()
        assert len(entries) == 4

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

    def test_registry_configure_fqgate(self):
        reg = ChannelRegistry()
        client = MagicMock()
        reg.configure(fqgate_client=client, guling_trader=None)
        entry = reg.get("kktrade")
        assert entry.pregate is not None
        assert isinstance(entry.pregate, KKTradePreGate)

    def test_registry_probe_all_not_available(self):
        reg = ChannelRegistry()
        results = asyncio.run(reg.probe_all(force=True))
        assert len(results) == 4
        for r in results:
            assert r["pregate"]["status"] == "not_available"  # no clients configured

    def test_registry_singleton(self):
        r1 = get_registry()
        r2 = get_registry()
        assert r1 is r2

