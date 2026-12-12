"""目录导出器：MCP tools 与 OpenAI function-calling 同源（REQ-AGT-45）。

两份视图都由**同一个目录版本**的 ``CapabilityEntry`` 派生，逐字段一致；
任一视图不一致时校验失败并列出差异。
"""
from __future__ import annotations

from typing import Any

from .models import CapabilityEntry

__all__ = ["export", "to_mcp_tools", "to_openai_tools", "assert_same_source"]


def to_mcp_tools(entries: list[CapabilityEntry]) -> list[dict[str, Any]]:
    return [e.to_mcp_tool() for e in entries if e.is_complete()]


def to_openai_tools(entries: list[CapabilityEntry]) -> list[dict[str, Any]]:
    return [e.to_openai_tool() for e in entries if e.is_complete()]


def export(entries: list[CapabilityEntry], kind: str) -> Any:
    kind = (kind or "").strip().lower()
    if kind == "mcp":
        return to_mcp_tools(entries)
    if kind == "openai":
        return to_openai_tools(entries)
    raise ValueError(f"未知导出类型：{kind}")


def assert_same_source(entries: list[CapabilityEntry]) -> None:
    """校验 MCP 与 OpenAI 两份视图逐字段一致，不一致时抛错并列出差异。"""
    mcp = {t["name"]: t for t in to_mcp_tools(entries)}
    openai = {t["function"]["name"]: t for t in to_openai_tools(entries)}
    diffs: list[str] = []
    if set(mcp) != set(openai):
        diffs.append(f"工具集合不一致：mcp={sorted(mcp)} openai={sorted(openai)}")
    for name in set(mcp) & set(openai):
        if mcp[name]["description"] != openai[name]["function"]["description"]:
            diffs.append(f"{name} description 不一致")
        if mcp[name]["inputSchema"] != openai[name]["function"]["parameters"]:
            diffs.append(f"{name} inputSchema 不一致")
    if diffs:
        raise ValueError("；".join(diffs))
