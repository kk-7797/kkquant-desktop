"""契约一致性（REQ-AGT-41）：能力目录 ↔ MCP ↔ OpenAI ↔ TS 类型。

MCP 与 OpenAI 必须与目录同源逐字段一致；若提供 TS 能力 id 集合，还须全覆盖。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ...catalog.exporter import to_mcp_tools, to_openai_tools

__all__ = ["ContractReport", "check_consistency"]


@dataclass
class ContractReport:
    ok: bool
    missing_in_mcp: list[str] = field(default_factory=list)
    missing_in_openai: list[str] = field(default_factory=list)
    schema_mismatch: list[str] = field(default_factory=list)
    ts_missing: list[str] = field(default_factory=list)


def check_consistency(entries: list[Any],
                      ts_capability_ids: list[str] | None = None) -> ContractReport:
    complete = [e for e in entries if e.is_complete()]
    entry_ids = {e.capability_id for e in complete}
    mcp = {t["name"]: t for t in to_mcp_tools(complete)}
    openai = {t["function"]["name"]: t for t in to_openai_tools(complete)}

    missing_in_mcp = sorted(entry_ids - set(mcp))
    missing_in_openai = sorted(entry_ids - set(openai))

    schema_mismatch: list[str] = []
    for name in set(mcp) & set(openai):
        if mcp[name]["inputSchema"] != openai[name]["function"]["parameters"]:
            schema_mismatch.append(name)

    ts_set = set(ts_capability_ids) if ts_capability_ids is not None else None
    ts_missing = sorted(entry_ids - ts_set) if ts_set is not None else []

    ok = not (missing_in_mcp or missing_in_openai or schema_mismatch or ts_missing)
    return ContractReport(
        ok=ok,
        missing_in_mcp=missing_in_mcp,
        missing_in_openai=missing_in_openai,
        schema_mismatch=schema_mismatch,
        ts_missing=ts_missing,
    )
