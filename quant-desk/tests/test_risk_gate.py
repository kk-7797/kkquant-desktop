"""RiskGate 四道闸门测试。

闸门是下单前最后一道人工可控护栏，逻辑错误 = 真金白银损失，所以每个分支都要覆盖。
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from quant_desk.clients.risk_gate import RiskGate
from quant_desk.config import RiskConfig


def _gate(**kw) -> RiskGate:
    cfg = RiskConfig(**kw)
    return RiskGate(cfg, state_path=None)


def test_dry_run_blocks_all_orders():
    gate = _gate(dry_run=True)
    v = gate.check(side="buy", symbol="600000", amount=100, price=8.5)
    assert not v.allowed
    assert v.code == "dry_run"
    assert "dry_run" in v.reason


def test_dry_run_off_allows_valid_order():
    gate = _gate(dry_run=False)
    v = gate.check(side="buy", symbol="600000", amount=100, price=8.5)
    assert v.allowed and v.code == "ok"


def test_symbol_whitelist_denies_unknown():
    gate = _gate(dry_run=False, allowed_symbols=("600000", "000001"))
    assert gate.check(side="buy", symbol="600000", amount=100, price=8.5).allowed
    v = gate.check(side="buy", symbol="999999", amount=100, price=8.5)
    assert not v.allowed and v.code == "symbol_denied"


def test_symbol_whitelist_empty_allows_all():
    gate = _gate(dry_run=False, allowed_symbols=())
    assert gate.check(side="buy", symbol="anything", amount=100, price=8.5).allowed


def test_qty_must_be_multiple_of_100():
    gate = _gate(dry_run=False)
    for bad in (0, -100, 50, 150, 99, 101, 550):
        v = gate.check(side="buy", symbol="600000", amount=bad, price=8.5)
        assert not v.allowed and v.code == "qty_exceeded", bad


def test_max_qty_cap():
    gate = _gate(dry_run=False, max_qty=500)
    assert gate.check(side="buy", symbol="600000", amount=500, price=8.5).allowed
    v = gate.check(side="buy", symbol="600000", amount=600, price=8.5)
    assert not v.allowed and v.code == "qty_exceeded"


def test_max_order_value_cap():
    gate = _gate(dry_run=False, max_order_value=10000)
    assert gate.check(side="buy", symbol="600000", amount=100, price=8.5).allowed
    v = gate.check(side="buy", symbol="600000", amount=2000, price=8.5)
    assert not v.allowed and v.code == "value_exceeded"


def test_daily_cap_accumulates():
    gate = _gate(dry_run=False, daily_cap=10000)
    gate.record(symbol="600000", amount=100, price=8.5)
    assert gate.daily_used() == 850.0
    v = gate.check(side="buy", symbol="600000", amount=2000, price=8.5)
    assert not v.allowed and v.code == "daily_cap"


def test_record_skipped_in_dry_run():
    gate = _gate(dry_run=True)
    gate.record(symbol="600000", amount=100, price=8.5)
    assert gate.daily_used() == 0.0
    assert gate.daily_orders() == 0


def test_record_skipped_when_price_none():
    gate = _gate(dry_run=False)
    gate.record(symbol="600000", amount=100, price=None)
    assert gate.daily_used() == 0.0


def test_market_price_skips_value_checks():
    """price=None（市价）时跳过金额类阈值，只校验数量与白名单。"""
    gate = _gate(dry_run=False, max_order_value=100, daily_cap=100)
    v = gate.check(side="buy", symbol="600000", amount=100, price=None)
    assert v.allowed


def test_daily_rolls_over(tmp_path: Path):
    state = tmp_path / "risk.json"
    state.write_text(json.dumps({
        "date": "1999-01-01", "used_value": 99999.0, "orders": 99}),
        encoding="utf-8")
    gate = RiskGate(RiskConfig(dry_run=False), state_path=state)
    assert gate.daily_used() == 0.0
    assert gate.daily_orders() == 0


def test_persistence_roundtrip(tmp_path: Path):
    state = tmp_path / "risk.json"
    gate = RiskGate(RiskConfig(dry_run=False, daily_cap=100000), state_path=state)
    gate.record(symbol="600000", amount=100, price=8.5)
    assert state.exists()
    saved = json.loads(state.read_text(encoding="utf-8"))
    assert saved["used_value"] == 850.0
    assert saved["orders"] == 1
    today = time.strftime("%Y-%m-%d")
    assert saved["date"] == today

    gate2 = RiskGate(RiskConfig(dry_run=False, daily_cap=100000), state_path=state)
    assert gate2.daily_used() == 850.0
    assert gate2.daily_orders() == 1


def test_corrupted_state_file_does_not_crash(tmp_path: Path):
    state = tmp_path / "risk.json"
    state.write_text("not json {{{", encoding="utf-8")
    gate = RiskGate(RiskConfig(dry_run=False), state_path=state)
    assert gate.daily_used() == 0.0


def test_summary_shape():
    gate = _gate(dry_run=True, allowed_symbols=("600000",), daily_cap=50000)
    s = gate.summary()
    assert s["dry_run"] is True
    assert s["allowed_symbols"] == ["600000"]
    assert s["daily_cap"] == 50000
    assert "used_value" in s and "orders" in s
