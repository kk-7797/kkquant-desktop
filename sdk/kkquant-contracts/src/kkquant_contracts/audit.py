"""工具调用审计契约（稳定外围，MIT）。

Phase2-B 给 ToolCall 加了 ``evidence`` 字段（数据来源可展开核对）。本模块定义 evidence
的**稳定键约定**，让外部审计工具 / AI 客户端能一致地消费，不依赖核心实现。

核心 ``quant_desk.contracts.agent.ToolCall`` 结构上满足 :class:`ToolCallContract`；
evidence 的具体 dict 内容由各工具填充，但 ``source`` 键是本契约承诺的稳定字段。
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = ["ToolCallContract", "EvidenceContract", "SOURCE_NAMES"]


@runtime_checkable
class EvidenceContract(Protocol):
    """审计证据的稳定形状：至少能追到数据来源。"""

    source: str


@runtime_checkable
class ToolCallContract(Protocol):
    """一次工具调用的稳定形状；``evidence`` 可展开核对来源。"""

    name: str
    args: dict[str, Any]
    result: str
    ok: bool
    duration_ms: int
    evidence: dict[str, Any]


# evidence["source"] 的稳定前缀约定——外部审计工具按前缀归类数据来源。
SOURCE_NAMES: dict[str, str] = {
    "local": "local:* —— 本机计算/模板，不出网",
    "kkdate": "kkdate:* —— kkdate 本机行情网关",
    "fqgate": "kkdate:* —— 历史来源前缀别名，语义已是 kkdate",
    "kernel": "kernel:* —— 本机回测内核",
    "trader": "trader:* —— 本机受控端交易/持仓",
    "advice": "advice:* —— 本机建议台账",
}
