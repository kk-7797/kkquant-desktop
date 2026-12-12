"""三层校验链（REQ-AGT-11）：schema → 业务规则（M2 注入）→ 只读预检。

任一层失败即返回不通过，调用方不得带非法参数发起上游调用。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .precheck import PrecheckResult, ReadPrecheck
from .schema_check import SchemaError, missing_required, validate_args

__all__ = ["ValidationResult", "ParamValidator"]

BusinessRules = Callable[[dict[str, Any]], list[SchemaError]]


@dataclass
class ValidationResult:
    ok: bool
    schema_errors: list[SchemaError] = field(default_factory=list)
    missing_required: list[str] = field(default_factory=list)
    precheck: PrecheckResult | None = None


class ParamValidator:
    def __init__(self, precheck: ReadPrecheck | None = None,
                 business_rules: BusinessRules | None = None) -> None:
        self.precheck = precheck or ReadPrecheck()
        self.business_rules = business_rules

    def validate(self, capability_id: str, schema: dict[str, Any] | None,
                 args: dict[str, Any] | None) -> ValidationResult:
        args = args or {}
        missing = missing_required(schema, args)
        errors = validate_args(schema, args)
        if self.business_rules is not None:
            errors = errors + list(self.business_rules(args))
        if missing or errors:
            return ValidationResult(ok=False, schema_errors=errors, missing_required=missing)
        pre = self.precheck.check(capability_id, args)
        return ValidationResult(ok=pre.ok, precheck=pre)
