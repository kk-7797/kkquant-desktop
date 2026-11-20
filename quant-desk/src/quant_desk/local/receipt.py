"""回执卡数据装配（W2-4）。

回执要回答四个问题：单子有没有真的到券商、成交了多少、我的仓位因此变了多少、这笔该算对还是算错。
其中第二个问题的真相在券商手里，本地只能"问"——问不到时必须承认问不到，而不是把"没消息"当成"没成交"。

一条硬规则（DoD）：``submitted_unconfirmed`` 状态下只允许"查询委托"，**绝不提供重新下单**。
换新单号重发是最典型的重复下单来源：第一笔可能已经成交，只是回执丢了。
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable

# 回执状态：本地能确定的就这些，其余一律归 unknown，不猜
STATE_NOT_ACCEPTED = "not_accepted"          # 建议还没被确认，不存在回执
STATE_NOT_SUBMITTED = "not_submitted"        # 已确认但还没发单
STATE_SUBMITTED_UNCONFIRMED = "submitted_unconfirmed"  # 发过单，结果不明
STATE_ACCEPTED_PENDING = "accepted_pending"  # 券商已受理，未成交
STATE_PARTIALLY_FILLED = "partially_filled"
STATE_FILLED = "filled"
STATE_BROKER_REJECTED = "broker_rejected"
STATE_CANCELLED = "cancelled"

STATE_TEXT: dict[str, str] = {
    STATE_NOT_ACCEPTED: "尚未确认，没有回执",
    STATE_NOT_SUBMITTED: "已确认，尚未发单",
    STATE_SUBMITTED_UNCONFIRMED: "结果不明：可能已成交，也可能没送到",
    STATE_ACCEPTED_PENDING: "券商已受理，等待成交",
    STATE_PARTIALLY_FILLED: "部分成交",
    STATE_FILLED: "已成交",
    STATE_BROKER_REJECTED: "券商拒单",
    STATE_CANCELLED: "已撤单",
}

# 状态 → 允许的动作。除 not_submitted 外，任何状态都不给"重新下单"。
_ACTION_QUERY = {"key": "query_order", "label": "查询委托"}
_ACTION_CANCEL = {"key": "cancel_order", "label": "撤单"}
_ACTION_PLACE = {"key": "place_order", "label": "提交下单"}

_ALLOWED: dict[str, list[dict[str, str]]] = {
    STATE_NOT_ACCEPTED: [],
    STATE_NOT_SUBMITTED: [_ACTION_PLACE],
    STATE_SUBMITTED_UNCONFIRMED: [_ACTION_QUERY],
    STATE_ACCEPTED_PENDING: [_ACTION_QUERY, _ACTION_CANCEL],
    STATE_PARTIALLY_FILLED: [_ACTION_QUERY, _ACTION_CANCEL],
    STATE_FILLED: [_ACTION_QUERY],
    STATE_BROKER_REJECTED: [_ACTION_QUERY],
    STATE_CANCELLED: [_ACTION_QUERY],
}


def _pick(row: dict[str, Any], keys: Iterable[str]) -> Any:
    for k in keys:
        if k in row and row[k] is not None:
            return row[k]
    return None


def _as_float(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _as_int(v: Any) -> int | None:
    f = _as_float(v)
    return None if f is None else int(f)


def rows_of(payload: Any) -> list[dict[str, Any]]:
    """从受控端各种信封里挖出"一行行记录"。

    受控端有时给 ``{"data": {"list": [...]}}``，有时直接给 list，有时给单个 dict。
    挖不出来就返回空列表——调用方据此报"查不到"，而不是崩。
    """
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if not isinstance(payload, dict):
        return []
    for key in ("list", "rows", "items", "orders", "positions"):
        if isinstance(payload.get(key), list):
            return [r for r in payload[key] if isinstance(r, dict)]
    if isinstance(payload.get("data"), (list, dict)):
        return rows_of(payload["data"])
    return [payload]


def find_order(payload: Any, client_order_id: str | None) -> dict[str, Any] | None:
    """在券商返回里按 ``client_order_id`` 找这一笔；找不到再退回按 ``entrust_no``。"""
    if not client_order_id:
        return None
    for row in rows_of(payload):
        # clientRequestId 是 fqgate 插件交易的幂等键（下单 payload 用它），
        # 与 guling 的 client_order_id 等价，必须一并认，否则成交明细无法归一。
        coid = _pick(row, ("client_order_id", "clientOrderId", "client_ord_id",
                           "clientRequestId", "client_request_id"))
        if coid and str(coid) == str(client_order_id):
            return row
    return None


def find_position(payload: Any, symbol: str) -> dict[str, Any] | None:
    code = str(symbol).split(".")[0]
    for row in rows_of(payload):
        raw = _pick(row, ("stock_no", "symbol", "code", "stock_code", "证券代码"))
        if raw is None:
            continue
        if str(raw).split(".")[0] == code:
            return row
    return None


def position_view(payload: Any, symbol: str) -> dict[str, Any] | None:
    row = find_position(payload, symbol)
    if row is None:
        return None
    qty = _as_int(_pick(row, ("amount", "qty", "current_amount", "持仓数量", "股票余额")))
    cost = _as_float(_pick(row, ("cost_price", "cost", "avg_cost", "成本价")))
    if qty is None and cost is None:
        return None
    return {"qty": qty, "cost": cost}


class ReceiptStore:
    """下单时刻的仓位快照，用来算"这笔单让仓位变了多少"。

    只存发单前的数量与成本价——没有它，"持仓变化"只能靠猜。
    """

    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "receipts.json"

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return raw if isinstance(raw, dict) else {}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.path.parent), prefix=".receipts-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def record_placement(self, advice_id: str, client_order_id: str,
                         position_before: dict[str, Any] | None,
                         channel: str = "guling") -> None:
        data = self._load()
        data[advice_id] = {
            "client_order_id": client_order_id,
            # 记下单通道：回执查委托/持仓必须回同一条通道，否则会把 relay 的状态当成 fqgate 的
            "channel": channel,
            "position_before": position_before,
            "placed_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }
        self._save(data)

    def get(self, advice_id: str) -> dict[str, Any] | None:
        entry = self._load().get(advice_id)
        return entry if isinstance(entry, dict) else None


def _order_view(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    filled = _as_int(_pick(row, ("filled", "filled_qty", "deal_amount", "成交数量")))
    avg_price = _as_float(_pick(row, ("avg_price", "deal_price", "成交均价", "成交价格")))
    if filled is None and avg_price is None:
        return None
    return {"filled_qty": filled, "avg_price": avg_price}


def _state_from_broker(order_row: dict[str, Any] | None,
                       wanted_qty: int, request_unconfirmed: bool,
                       broker_error: str | None) -> str:
    if request_unconfirmed or broker_error:
        return STATE_SUBMITTED_UNCONFIRMED
    if order_row is None:
        # 券商在线但查不到这一笔：本地确实发过单，结果仍然不可知
        return STATE_SUBMITTED_UNCONFIRMED
    status = str(_pick(order_row, ("status", "status_text", "委托状态", "state")) or "").lower()
    filled = _as_int(_pick(order_row, ("filled", "filled_qty", "deal_amount", "成交数量"))) or 0
    if any(k in status for k in ("撤", "cancel")):
        return STATE_CANCELLED
    if any(k in status for k in ("废", "拒", "reject", "fail", "invalid")):
        return STATE_BROKER_REJECTED
    if filled >= wanted_qty > 0:
        return STATE_FILLED
    if filled > 0:
        return STATE_PARTIALLY_FILLED
    return STATE_ACCEPTED_PENDING


def _position_delta(before: dict[str, Any] | None,
                    after: dict[str, Any] | None) -> dict[str, Any] | None:
    if before is None or after is None:
        return None
    b_qty, a_qty = before.get("qty"), after.get("qty")
    if b_qty is None or a_qty is None:
        return None
    return {"before_qty": b_qty, "after_qty": a_qty, "delta_qty": a_qty - b_qty}


def _review_view(advice_status: str, outcome: dict[str, Any] | None) -> dict[str, Any] | None:
    """复核结果：只有结算过才有结论。没结算就明说"待结算"。"""
    if outcome:
        return {"state": "settled",
                "result": _pick(outcome, ("result", "verdict", "label")),
                "note": _pick(outcome, ("note", "summary"))}
    if advice_status in ("executed", "rejected"):
        return {"state": "pending", "result": None,
                "note": "待 T+5 结算，现在给结论就是在编"}
    return None


def build_receipt(*, advice: Any, placement: dict[str, Any] | None,
                  broker_payload: Any = None, broker_error: str | None = None,
                  unconfirmed: bool = False,
                  position_now: Any = None,
                  outcome: dict[str, Any] | None = None,
                  clock: Any = None) -> dict[str, Any]:
    """把建议状态 + 券商查询结果 + 仓位快照拼成一张回执。

    ``advice`` 只需要有 ``id/symbol/side/qty/status/order_client_id`` 这几项属性。
    """
    status = str(getattr(advice, "status", "") or "")
    client_order_id = (placement or {}).get("client_order_id") or getattr(
        advice, "order_client_id", None)
    qty = int(getattr(advice, "qty", 0) or 0)

    if status == "proposed":
        state = STATE_NOT_ACCEPTED
    elif status in ("rejected", "expired"):
        state = STATE_NOT_ACCEPTED
    elif status == "accepted" and not client_order_id:
        state = STATE_NOT_SUBMITTED
    else:
        order_row = find_order(broker_payload, client_order_id)
        state = _state_from_broker(order_row, qty, unconfirmed, broker_error)

    order_view = _order_view(find_order(broker_payload, client_order_id))
    before = (placement or {}).get("position_before")
    after = position_view(position_now, str(getattr(advice, "symbol", "")))
    full_position = None
    if before is not None or after is not None:
        full_position = {
            "before": before,
            "after": after,
            "delta": _position_delta(before, after),
        }

    notes: list[str] = []
    if state == STATE_SUBMITTED_UNCONFIRMED:
        notes.append("这一笔可能已成交，先查询委托；换新单号重发会造成重复下单")
    if broker_error:
        notes.append(f"查询委托失败：{broker_error}")
    if state not in (STATE_NOT_ACCEPTED, STATE_NOT_SUBMITTED) and order_view is None \
            and not broker_error:
        notes.append("券商在线但查不到这一笔，按结果不明处理")
    if state in (STATE_FILLED, STATE_PARTIALLY_FILLED) and (
            full_position is None or full_position.get("delta") is None):
        notes.append("缺少发单前仓位快照，算不出持仓变化")

    return {
        "advice_id": str(getattr(advice, "id", "")),
        "symbol": str(getattr(advice, "symbol", "")),
        "side": str(getattr(advice, "side", "")),
        "qty": qty,
        "client_order_id": client_order_id,
        "state": state,
        "state_text": STATE_TEXT[state],
        "order": order_view,
        "position": full_position,
        "review": _review_view(status, outcome),
        "actions": _ALLOWED[state],
        "can_place_again": False,
        "notes": notes,
        "as_of": (clock or time.strftime)("%Y-%m-%dT%H:%M:%S"),
    }


def find_in_rows(payload: Any, client_order_id: str) -> dict[str, Any] | None:
    """宽松匹配：在成交列表等自由结构里找含该编号的行（fqgate xiadan 无公布 schema）。

    递归遍历 dict/list，只要某 dict 的任意 value 的字符串里包含 ``client_order_id``
    就算命中。比 ``find_order`` 的精确键匹配更宽，专供成交明细（键名不定）用。
    """
    needle = str(client_order_id or "").strip()
    if not needle:
        return None

    # 容器键：命中这些层不算"一行记录"，必须继续往下找叶子行，
    # 否则 {"data":{"list":[...]}} 的父 dict 会因 list 的字符串表示含编号而误命中。
    container_keys = {"data", "list", "rows", "items", "orders", "matched", "result"}

    def walk(node: Any) -> dict[str, Any] | None:
        if isinstance(node, dict):
            # 先递归子节点：叶子行优先于父容器
            for v in node.values():
                if isinstance(v, (dict, list)):
                    hit = walk(v)
                    if hit is not None:
                        return hit
            # 当前层像"一行记录"（不是纯容器）且自身含编号时才算命中
            meaningful = {k for k in node if k not in container_keys}
            if meaningful and any(needle in str(v) for v in node.values()
                                  if not isinstance(v, (dict, list))):
                return node
        elif isinstance(node, list):
            for v in node:
                hit = walk(v)
                if hit is not None:
                    return hit
        return None

    return walk(payload)


def resolve_order_truth(
    broker_payload: Any,
    *,
    client_order_id: str,
    wanted_qty: int,
    request_unconfirmed: bool = False,
    broker_error: str | None = None,
) -> dict[str, Any]:
    """只凭 client_order_id + 券商返回，归一出成交真值三元组（供 outbox 补传刷新用）。

    与 ``build_receipt`` 的区别：后者必须先有 advice 对象（人工建议单），而程序化单
    （``/api/order/channel``，Java 自动信号）没有 advice，只有 client_order_id。
    本函数复用同一套键名映射（``find_order`` / ``_order_view`` / ``_state_from_broker``），
    额外兼容 fqgate 的 ``matched`` 包装与 ``clientRequestId`` 键，输出：
      - state: 归一状态（filled/partially_filled/accepted_pending/submitted_unconfirmed 等）
      - filled_qty / avg_price: 成交价量（查不到为 None，绝不猜）
      - found: 是否在券商返回里精确命中这一笔

    查不到按 ``submitted_unconfirmed`` 处理——"券商在线但查不到"不等于"没成交"。
    """
    row = find_order(broker_payload, client_order_id)
    if row is None and isinstance(broker_payload, dict):
        # fqgate query_order 把命中行放在 {"data":{"matched":[...]}} 里，
        # rows_of 的 key 列表不含 "matched"，这里显式再捞一次。
        data = broker_payload.get("data")
        matched = data.get("matched") if isinstance(data, dict) else None
        if isinstance(matched, list):
            for candidate in matched:
                if not isinstance(candidate, dict):
                    continue
                cid = _pick(candidate, ("client_order_id", "clientOrderId",
                                        "clientRequestId", "client_request_id", "client_ord_id"))
                if cid and str(cid) == str(client_order_id):
                    row = candidate
                    break
    state = _state_from_broker(row, wanted_qty, request_unconfirmed, broker_error)
    view = _order_view(row)
    return {
        "state": state,
        "filled_qty": view["filled_qty"] if view else None,
        "avg_price": view["avg_price"] if view else None,
        "found": row is not None,
    }
