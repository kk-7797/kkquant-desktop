"""三层校验的业务规则层（REQ-AGT-11 业务规则）。

规则以可配置形式声明：A 股委托数量 100 整数倍、证券代码 6 位、金额为正、
账户归属（可注入检查器）。校验失败指出具体字段与原因。
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from .schema_check import SchemaError

__all__ = ["validate_business_rules", "build_business_rules"]

_CODE_RE = re.compile(r"^\d{6}$")
_QTY_KEYS = ("quantity", "qty")
AccountChecker = Callable[[str], str | None]


def validate_business_rules(args: dict[str, Any] | None,
                            account_checker: AccountChecker | None = None) -> list[SchemaError]:
    args = args or {}
    errors: list[SchemaError] = []

    for key in _QTY_KEYS:
        value = args.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            if value <= 0:
                errors.append(SchemaError(key, "数量必须为正整数"))
            elif value % 100 != 0:
                errors.append(SchemaError(key, "数量必须为 100 的整数倍"))

    for key in ("code", "symbol"):
        value = args.get(key)
        if isinstance(value, str) and value and not _CODE_RE.match(value):
            errors.append(SchemaError(key, "证券代码应为 6 位数字"))

    amount = args.get("amount")
    if isinstance(amount, (int, float)) and not isinstance(amount, bool) and amount <= 0:
        errors.append(SchemaError("amount", "金额必须为正"))

    alias = args.get("account_alias")
    if account_checker is not None and isinstance(alias, str) and alias:
        reason = account_checker(alias)
        if reason:
            errors.append(SchemaError("account_alias", reason))

    return errors


def build_business_rules(account_checker: AccountChecker | None = None) -> Callable:
    def _rules(args: dict[str, Any]) -> list[SchemaError]:
        return validate_business_rules(args, account_checker)

    return _rules
