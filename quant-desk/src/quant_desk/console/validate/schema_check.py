"""参数 schema 校验（REQ-AGT-11）：必填/类型/枚举/长度。

校验失败必须指出具体字段与原因，且不得带非法参数调用上游。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = ["SchemaError", "missing_required", "validate_args"]

_TYPE_MAP: dict[str, tuple[type, ...]] = {
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "array": (list,),
    "object": (dict,),
}


@dataclass
class SchemaError:
    field: str
    reason: str


def missing_required(schema: dict[str, Any] | None, args: dict[str, Any] | None) -> list[str]:
    schema = schema or {}
    args = args or {}
    return [name for name in (schema.get("required") or []) if name not in args
            or args[name] in (None, "")]


def validate_args(schema: dict[str, Any] | None,
                  args: dict[str, Any] | None) -> list[SchemaError]:
    schema = schema or {}
    args = args or {}
    errors: list[SchemaError] = []

    for name in schema.get("required") or []:
        if name not in args or args[name] in (None, ""):
            errors.append(SchemaError(name, "缺失必填"))

    properties = schema.get("properties") or {}
    for name, value in args.items():
        rule = properties.get(name)
        if not isinstance(rule, dict):
            continue
        expected = rule.get("type")
        if expected in _TYPE_MAP and not isinstance(value, _TYPE_MAP[expected]):
            errors.append(SchemaError(name, f"类型应为 {expected}"))
            continue
        if expected == "integer" and isinstance(value, bool):
            errors.append(SchemaError(name, "类型应为 integer"))
        enum = rule.get("enum")
        if enum and value not in enum:
            errors.append(SchemaError(name, f"取值必须在 {enum} 中"))
        if isinstance(value, str):
            min_len = rule.get("minLength")
            max_len = rule.get("maxLength")
            if isinstance(min_len, int) and len(value) < min_len:
                errors.append(SchemaError(name, f"长度不得小于 {min_len}"))
            if isinstance(max_len, int) and len(value) > max_len:
                errors.append(SchemaError(name, f"长度不得大于 {max_len}"))
    return errors
