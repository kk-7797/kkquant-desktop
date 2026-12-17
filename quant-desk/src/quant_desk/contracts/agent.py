"""Agent 对话契约（S3 / B3）：对话结果与工具调用记录。

编排逻辑、提示词与工具白名单仍在私有 ``agent`` 模块；客户端只负责 HTTP 传输
与展示，因此这些 DTO 必须随客户端分发。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["ToolCall", "ChatResponse"]


@dataclass
class ToolCall:
    """一次工具调用的完整记录，前端用来展示 Agent 的"思考过程"。"""
    name: str
    args: dict[str, Any]
    result: str          # 结果摘要（前端展示用，不超过 ~200 字）
    ok: bool
    duration_ms: int
    # 数据来源审计：如 {"source": "fqgate:klines", "bars": 250}。
    # 放在末尾且有默认值——老代码按 5 个位置参数构造仍然可用。
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class ChatResponse:
    reply: str                              # Agent 最终文本回复
    tool_calls: list[ToolCall] = field(default_factory=list)
    advice_card: dict[str, Any] | None = None   # 结构化建议卡片（如有）
