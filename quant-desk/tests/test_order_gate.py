"""下单来源闸门测试（W2-5）。

DoD：直调 ``/api/order`` 不带 advice_id 必须 4xx，并且留下审计。
这里既测判定函数，也测审计真的写进了 local_audit 表——"调了审计函数"不等于"审计落库"。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

from quant_desk.local.guest_profile import audit
from quant_desk.local.migration import run_migration
from quant_desk.local.order_gate import (
    CODE_ADVICE_REQUIRED,
    CODE_ADVICE_STATE,
    CODE_ADVICE_UNKNOWN,
    CODE_SIDE_MISMATCH,
    CODE_SYMBOL_MISMATCH,
    audit_actor,
    check_order_source,
)


def _advice(**kw) -> SimpleNamespace:
    base = dict(id="adv-1", symbol="600000", side="buy", qty=100, status="accepted")
    base.update(kw)
    return SimpleNamespace(**base)


def test_missing_advice_id_is_blocked():
    d = check_order_source(advice_id=None, side="buy", stock_no="600000", advice=None)
    assert d.ok is False
    assert d.status == 400
    assert d.code == CODE_ADVICE_REQUIRED
    assert d.audit_action == "order_blocked_no_advice"


def test_blank_advice_id_is_also_blocked():
    d = check_order_source(advice_id="   ", side="buy", stock_no="600000", advice=None)
    assert d.ok is False and d.code == CODE_ADVICE_REQUIRED


def test_unknown_advice_is_404():
    d = check_order_source(advice_id="adv-x", side="buy", stock_no="600000", advice=None)
    assert d.status == 404 and d.code == CODE_ADVICE_UNKNOWN


@pytest.mark.parametrize("status", ["proposed", "rejected", "executed", "expired"])
def test_advice_must_be_accepted_before_order(status: str):
    d = check_order_source(advice_id="adv-1", side="buy", stock_no="600000",
                           advice=_advice(status=status))
    assert d.ok is False and d.status == 409 and d.code == CODE_ADVICE_STATE
    assert status in d.message


def test_symbol_mismatch_is_blocked():
    d = check_order_source(advice_id="adv-1", side="buy", stock_no="000001",
                           advice=_advice())
    assert d.ok is False and d.code == CODE_SYMBOL_MISMATCH


def test_symbol_with_market_prefix_still_matches():
    d = check_order_source(advice_id="adv-1", side="buy", stock_no="600000",
                           advice=_advice(symbol="USHA.600000"))
    assert d.ok is True


def test_side_mismatch_is_blocked():
    d = check_order_source(advice_id="adv-1", side="sell", stock_no="600000",
                           advice=_advice())
    assert d.ok is False and d.code == CODE_SIDE_MISMATCH


def test_accepted_and_matching_passes():
    d = check_order_source(advice_id="adv-1", side="buy", stock_no="600000",
                           advice=_advice())
    assert d.ok is True
    assert d.audit_action == "order_placed"


def test_audit_actor_never_invents_a_user():
    assert audit_actor("GUEST", "") == "GUEST:local"
    assert audit_actor("person", "u-9") == "PERSON:u-9"
    assert audit_actor(None, None) == "GUEST:local"


def test_audit_row_actually_lands_in_local_audit(tmp_path: Path):
    db = tmp_path / "quant_desk.sqlite3"
    run_migration(db)
    audit(db, "GUEST:local", "order_blocked_no_advice", "advice=- buy 600000 x100")
    with sqlite3.connect(str(db)) as conn:
        rows = conn.execute(
            "SELECT actor, action, target FROM local_audit").fetchall()
    assert rows == [("GUEST:local", "order_blocked_no_advice",
                     "advice=- buy 600000 x100")]
