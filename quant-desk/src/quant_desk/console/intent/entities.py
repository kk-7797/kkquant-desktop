"""确定性实体解析（REQ-AGT-10）。

先做可判定的实体抽取（证券代码/数量/金额/账户别名），把这些"标准可判定项"
**不交给模型**，减少歧义与幻觉。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Entities", "extract_entities"]

_CODE_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
_QTY_RE = re.compile(r"(\d+)\s*股")
_LOTS_RE = re.compile(r"(\d+)\s*手")
_AMOUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")
_ACCOUNT_RE = re.compile(r"账户[：:\s]?([A-Za-z0-9_\u4e00-\u9fff]{1,12})")


@dataclass
class Entities:
    securities: list[str] = field(default_factory=list)
    quantity: int | None = None
    lots: int | None = None
    amount: float | None = None
    account_alias: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)


def extract_entities(text: str) -> Entities:
    text = text or ""
    securities = _CODE_RE.findall(text)
    qty_match = _QTY_RE.search(text)
    lots_match = _LOTS_RE.search(text)
    amount_match = _AMOUNT_RE.search(text)
    account_match = _ACCOUNT_RE.search(text)
    qty = int(qty_match.group(1)) if qty_match else None
    lots = int(lots_match.group(1)) if lots_match else None
    entity = Entities(
        securities=securities,
        quantity=qty,
        lots=lots,
        amount=float(amount_match.group(1)) if amount_match else None,
        account_alias=account_match.group(1) if account_match else None,
    )
    entity.raw = {
        "securities": securities,
        "quantity": qty,
        "lots": lots,
        "amount": entity.amount,
        "account_alias": entity.account_alias,
    }
    return entity
