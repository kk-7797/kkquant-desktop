"""数据能力 / 数据源 Provider 契约（稳定外围，MIT）。

字段口径与核心 ``quant_desk.data.catalog.Capability`` / ``data.registry.Provider``
一致；核心类结构上满足这两个 Protocol（由 ``tests/test_core_alignment.py`` 验证），
但核心不需要 import 本包——MIT 契约与 NC 核心保持单向依赖。
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

__all__ = [
    "CapabilityContract", "ProviderContract", "FACTOR_KEYS", "provider_source_of",
]


@runtime_checkable
class CapabilityContract(Protocol):
    """一项数据能力的稳定形状。策略依赖能力 ID，不依赖具体网关接口名。"""

    id: str                      # 域.对象[.粒度]，全小写点分，如 bar.daily
    label: str
    description: str
    phase: str                   # P0/P1/P2/P3/后续；"后续"= 缺口显式可见

    def to_dict(self) -> dict[str, Any]: ...


@runtime_checkable
class ProviderContract(Protocol):
    """一个数据源提供者的稳定形状。

    ``enabled`` 为 False 时**不得**被计入有效选源——这是"假多源"治理的契约层约定，
    核心 ``effective_sources()`` 已按此实现。
    """

    id: str
    label: str
    kind: str                    # gateway | fallback | local | file | plugin
    capabilities: tuple[str, ...]
    enabled: bool

    def to_dict(self) -> dict[str, Any]: ...


# 四类行情通道的能力 ID——对齐 Phase1 provider 契约与 TSP 的可切源口径。
FACTOR_KEYS: dict[str, str] = {
    "daily": "bar.daily",
    "minute": "bar.minute",
    "realtime": "quote.snapshot",
    "adjust": "adj.factor",
}


def provider_source_of(provider: ProviderContract, capability_id: str) -> str | None:
    """按契约取某能力的数据源名；停用或未声明返回 ``None``（失败显性）。"""
    if not provider.enabled:
        return None
    return provider.id if capability_id in provider.capabilities else None
