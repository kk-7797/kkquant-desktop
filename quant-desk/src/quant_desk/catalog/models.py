"""能力条目 12 字段模型（REQ-AGT-06）。

字段分组对齐需求文本的 12 项：
``capability_id / semantic_name / source_system / route / input_schema /
output_schema / risk_level / required_scope / idempotency / timeout_ms+rate_limit /
confirmation / rollback_ref+contract_version``。

缺任一概念字段的条目不得暴露给模型（``is_complete`` 返回 False）。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = [
    "RISK_LEVELS",
    "CONFIRMATION_LEVELS",
    "CAPABILITY_FIELD_GROUPS",
    "CapabilityEntry",
]

# 四档风险等级，由低到高；越级需要更严格的确认。
RISK_LEVELS: tuple[str, ...] = (
    "read",
    "reversible_write",
    "irreversible_write",
    "capital",
)

# 确认强度档位，由弱到强。
CONFIRMATION_LEVELS: tuple[str, ...] = (
    "none",
    "single",
    "strong",
    "dual_sign",
)


@dataclass(frozen=True)
class CapabilityEntry:
    """一条可被 Agent 调用的能力。

    ``risk_level`` 未知时构造方应传入 ``capital``（本模块不擅自猜测，
    由 ``risk.normalize_risk_level`` 统一收敛）。
    """

    capability_id: str
    semantic_name: str
    source_system: str
    route: str
    method: str = "GET"
    input_schema: dict[str, Any] = field(default_factory=dict)
    output_schema: dict[str, Any] = field(default_factory=dict)
    risk_level: str = "capital"
    required_scope: str = "capital"
    idempotency: str = "none"          # none | natural | required
    timeout_ms: int = 15000
    rate_limit: str = ""               # 例如 "10/s"，空表示未声明
    confirmation: str = "dual_sign"    # 必须与 risk_level 匹配且不得降低
    rollback_ref: str | None = None    # 逆操作能力 id；None 表示无逆操作
    contract_version: str = "v1"

    # ------------------------------------------------------------------
    # 12 字段完备性
    # ------------------------------------------------------------------
    def missing_fields(self) -> list[str]:
        """返回缺失的概念字段名（空列表表示 12 项齐备）。"""
        missing: list[str] = []
        for name, predicate in CAPABILITY_FIELD_GROUPS:
            if not predicate(self):
                missing.append(name)
        return missing

    def is_complete(self) -> bool:
        return not self.missing_fields()

    def is_write(self) -> bool:
        return self.risk_level != "read"

    # ------------------------------------------------------------------
    # 同源导出（MCP / OpenAI）——单一真值
    # ------------------------------------------------------------------
    def to_openai_tool(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.capability_id,
                "description": self.semantic_name,
                "parameters": self.input_schema or {"type": "object", "properties": {}},
            },
        }

    def to_mcp_tool(self) -> dict[str, Any]:
        return {
            "name": self.capability_id,
            "description": self.semantic_name,
            "inputSchema": self.input_schema or {"type": "object", "properties": {}},
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "capability_id": self.capability_id,
            "semantic_name": self.semantic_name,
            "source_system": self.source_system,
            "route": self.route,
            "method": self.method,
            "input_schema": self.input_schema,
            "output_schema": self.output_schema,
            "risk_level": self.risk_level,
            "required_scope": self.required_scope,
            "idempotency": self.idempotency,
            "timeout_ms": self.timeout_ms,
            "rate_limit": self.rate_limit,
            "confirmation": self.confirmation,
            "rollback_ref": self.rollback_ref,
            "contract_version": self.contract_version,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CapabilityEntry:
        return cls(**{k: data[k] for k in data if k in cls.__dataclass_fields__})


# 12 个概念字段及其判定函数。``timeout_ms+rate_limit`` 与
# ``rollback_ref+contract_version`` 各合并计一项。
CAPABILITY_FIELD_GROUPS: tuple[tuple[str, Any], ...] = (
    ("capability_id", lambda e: bool(e.capability_id)),
    ("semantic_name", lambda e: bool(e.semantic_name)),
    ("source_system", lambda e: bool(e.source_system)),
    ("route", lambda e: bool(e.route)),
    ("input_schema", lambda e: isinstance(e.input_schema, dict)),
    ("output_schema", lambda e: isinstance(e.output_schema, dict)),
    ("risk_level", lambda e: e.risk_level in RISK_LEVELS),
    ("required_scope", lambda e: bool(e.required_scope)),
    ("idempotency", lambda e: bool(e.idempotency)),
    ("timeout_ms+rate_limit", lambda e: isinstance(e.timeout_ms, int) and e.timeout_ms > 0
     and isinstance(e.rate_limit, str)),
    ("confirmation", lambda e: e.confirmation in CONFIRMATION_LEVELS),
    ("rollback_ref+contract_version", lambda e: isinstance(e.rollback_ref, (str, type(None)))
     and bool(e.contract_version)),
)
