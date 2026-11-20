"""回执卡装配测试（W2-4）。

这里的断言盯两件事：
1. 状态不明时必须只给"查询委托"，绝不能出现重新下单 —— 重复下单是拿真金白银试的错；
2. 成交/持仓这些数字要么来自券商与快照，要么明说算不出，不能编。
"""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from quant_desk.local.receipt import (
    STATE_ACCEPTED_PENDING,
    STATE_BROKER_REJECTED,
    STATE_CANCELLED,
    STATE_FILLED,
    STATE_NOT_ACCEPTED,
    STATE_NOT_SUBMITTED,
    STATE_PARTIALLY_FILLED,
    STATE_SUBMITTED_UNCONFIRMED,
    ReceiptStore,
    build_receipt,
    find_in_rows,
    find_order,
    position_view,
    resolve_order_truth,
)


def _advice(**kw) -> SimpleNamespace:
    base = dict(id="adv-1", symbol="600519", side="buy", qty=100,
                status="accepted", order_client_id=None)
    base.update(kw)
    return SimpleNamespace(**base)


def _build(**kw):
    params = dict(advice=_advice(), placement=None, clock=lambda fmt: "2026-11-10T10:00:00")
    params.update(kw)
    return build_receipt(**params)


# --- resolve_order_truth（outbox 补传真值刷新）---------------------------

def test_resolve_truth_guling_shape():
    """guling 委托回执：list 包装 + client_order_id + filled/avg_price。"""
    payload = {"list": [{"client_order_id": "gl-1", "status": "filled",
                         "filled": 100, "avg_price": 10.5}]}
    truth = resolve_order_truth(payload, client_order_id="gl-1", wanted_qty=100)
    assert truth["found"] is True
    assert truth["state"] == STATE_FILLED
    assert truth["filled_qty"] == 100
    assert truth["avg_price"] == 10.5


def test_resolve_truth_fqgate_matched_shape():
    """fqgate query_order 把命中行放在 data.matched，键名是 clientRequestId。"""
    payload = {"data": {"matched": [
        {"clientRequestId": "fq-1", "status": "partially filled",
         "filled_qty": 30, "avg_price": 9.8}]}}
    truth = resolve_order_truth(payload, client_order_id="fq-1", wanted_qty=100)
    assert truth["found"] is True
    assert truth["state"] == STATE_PARTIALLY_FILLED
    assert truth["filled_qty"] == 30


def test_resolve_truth_not_found_is_unconfirmed():
    """券商在线但查不到这一笔：结果不明，绝不猜成没成交。"""
    truth = resolve_order_truth({"list": []}, client_order_id="gl-x", wanted_qty=100)
    assert truth["found"] is False
    assert truth["state"] == STATE_SUBMITTED_UNCONFIRMED
    assert truth["filled_qty"] is None


def test_find_in_rows_loose_match_fqgate_fill():
    """成交明细(cmd_qu_chengjiao)是自由 schema，按编号子串宽松命中。"""
    fills = {"data": {"list": [
        {"订单号": "FQ-20261119-001", "成交数量": 100, "成交均价": 10.3},
        {"订单号": "FQ-20261119-002", "成交数量": 50, "成交均价": 9.9},
    ]}}
    row = find_in_rows(fills, "FQ-20261119-002")
    assert row is not None
    assert row["成交数量"] == 50


def test_resolve_truth_from_fill_row_chinese_keys():
    """成交行用中文键（成交数量/成交均价），resolve 仍能归一出价量。"""
    row = find_in_rows({"data": {"list": [
        {"clientRequestId": "fq-2", "成交数量": 100, "成交均价": 10.3, "状态": "已成"}]}}, "fq-2")
    truth = resolve_order_truth({"list": [row]}, client_order_id="fq-2", wanted_qty=100)
    assert truth["state"] == STATE_FILLED
    assert truth["filled_qty"] == 100
    assert truth["avg_price"] == 10.3


# --- 状态 ---------------------------------------------------------------

def test_proposed_advice_has_no_receipt():
    receipt = _build(advice=_advice(status="proposed"))
    assert receipt["state"] == STATE_NOT_ACCEPTED
    assert receipt["actions"] == []


def test_accepted_without_order_can_still_be_placed():
    receipt = _build()
    assert receipt["state"] == STATE_NOT_SUBMITTED
    assert [a["key"] for a in receipt["actions"]] == ["place_order"]
    assert receipt["can_place_again"] is False


def test_unconfirmed_only_offers_query_order():
    """DoD：submitted_unconfirmed 只出现"查询委托"，不出现重新下单。"""
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     unconfirmed=True)
    assert receipt["state"] == STATE_SUBMITTED_UNCONFIRMED
    assert [a["key"] for a in receipt["actions"]] == ["query_order"]
    assert all("下单" not in a["label"] for a in receipt["actions"])
    assert receipt["can_place_again"] is False
    assert any("重复下单" in n for n in receipt["notes"])


def test_broker_offline_also_counts_as_unconfirmed():
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     broker_error="本机交易通道不可用：未连接")
    assert receipt["state"] == STATE_SUBMITTED_UNCONFIRMED
    assert [a["key"] for a in receipt["actions"]] == ["query_order"]
    assert any("通道不可用" in n for n in receipt["notes"])


def test_broker_online_but_order_not_found_is_still_unconfirmed():
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     broker_payload={"list": [{"client_order_id": "other",
                                               "status": "filled", "filled": 100}]})
    assert receipt["state"] == STATE_SUBMITTED_UNCONFIRMED
    assert any("查不到这一笔" in n for n in receipt["notes"])


def test_filled_order_carries_price_and_qty():
    payload = {"data": {"list": [{"client_order_id": "coid-1", "status": "filled",
                                  "filled": 100, "avg_price": 1720.5}]}}
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     broker_payload=payload)
    assert receipt["state"] == STATE_FILLED
    assert receipt["order"] == {"filled_qty": 100, "avg_price": 1720.5}


def test_partial_fill_is_not_reported_as_filled():
    payload = {"list": [{"client_order_id": "coid-1", "status": "partial",
                         "filled": 40, "avg_price": 1719.0}]}
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     broker_payload=payload)
    assert receipt["state"] == STATE_PARTIALLY_FILLED
    assert [a["key"] for a in receipt["actions"]] == ["query_order", "cancel_order"]


def test_pending_cancel_and_reject_states():
    def state_for(status: str) -> str:
        payload = {"list": [{"client_order_id": "coid-1", "status": status, "filled": 0}]}
        return _build(advice=_advice(status="executed", order_client_id="coid-1"),
                      broker_payload=payload)["state"]

    assert state_for("pending") == STATE_ACCEPTED_PENDING
    assert state_for("已撤") == STATE_CANCELLED
    assert state_for("废单") == STATE_BROKER_REJECTED


# --- 持仓 ---------------------------------------------------------------

def test_position_delta_uses_snapshot_and_current_position():
    placement = {"client_order_id": "coid-1",
                 "position_before": {"qty": 0, "cost": None}}
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     placement=placement,
                     broker_payload={"list": [{"client_order_id": "coid-1",
                                               "status": "filled", "filled": 100,
                                               "avg_price": 1720.0}]},
                     position_now={"list": [{"stock_no": "600519", "amount": 100,
                                             "cost_price": 1720.0}]})
    assert receipt["position"]["delta"] == {"before_qty": 0, "after_qty": 100,
                                           "delta_qty": 100}


def test_missing_snapshot_says_cannot_compute():
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     broker_payload={"list": [{"client_order_id": "coid-1",
                                               "status": "filled", "filled": 100,
                                               "avg_price": 1720.0}]},
                     position_now={"list": [{"stock_no": "600519", "amount": 100}]})
    assert receipt["position"]["before"] is None
    assert receipt["position"]["delta"] is None
    assert any("算不出持仓变化" in n for n in receipt["notes"])


def test_position_view_ignores_symbols_it_cannot_read():
    assert position_view({"list": [{"stock_no": "000001"}]}, "600519") is None


# --- 复核 ---------------------------------------------------------------

def test_review_pending_until_settled():
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     broker_payload={"list": [{"client_order_id": "coid-1",
                                               "status": "filled", "filled": 100}]})
    assert receipt["review"]["state"] == "pending"
    assert "编" in receipt["review"]["note"]


def test_review_uses_settlement_when_present():
    receipt = _build(advice=_advice(status="executed", order_client_id="coid-1"),
                     broker_payload={"list": [{"client_order_id": "coid-1",
                                               "status": "filled", "filled": 100}]},
                     outcome={"result": "win", "note": "T+5 收益 +4.2%"})
    assert receipt["review"] == {"state": "settled", "result": "win",
                                 "note": "T+5 收益 +4.2%"}


# --- 工具 ---------------------------------------------------------------

def test_find_order_matches_client_order_id_only():
    payload = {"list": [{"client_order_id": "a"}, {"client_order_id": "b"}]}
    assert find_order(payload, "b")["client_order_id"] == "b"
    assert find_order(payload, "c") is None


# --- 快照存储 -----------------------------------------------------------

def test_receipt_store_persists_and_survives_bad_file(tmp_path: Path):
    store = ReceiptStore(tmp_path)
    store.record_placement("adv-1", "coid-1", {"qty": 0, "cost": None})
    assert store.get("adv-1")["client_order_id"] == "coid-1"

    tmp_path.joinpath("receipts.json").write_text("{not json", encoding="utf-8")
    assert store.get("adv-1") is None


def test_receipt_store_writes_valid_json(tmp_path: Path):
    store = ReceiptStore(tmp_path)
    store.record_placement("adv-2", "coid-2", {"qty": 100, "cost": 10.0})
    raw = json.loads((tmp_path / "receipts.json").read_text(encoding="utf-8"))
    assert raw["adv-2"]["position_before"] == {"qty": 100, "cost": 10.0}
    assert "placed_at" in raw["adv-2"]
