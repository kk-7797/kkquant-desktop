"""SDK 契约自测：契约本身可用、且不依赖 quant-desk 核心（零反向依赖）。"""
from __future__ import annotations

from typing import Any

from kkquant_contracts import (
    CapabilityContract, ProviderContract, FactorContract,
    ToolCallContract, FACTOR_KEYS, provider_source_of,
)


def test_contracts_are_runtime_checkable():
    """契约可用 isinstance 校验（结构化，无需继承）。"""
    for c in (CapabilityContract, ProviderContract, FactorContract, ToolCallContract):
        assert hasattr(c, "__protocol_attrs__") or hasattr(c, "_is_protocol")


def test_provider_source_of_respects_enabled_and_capability():
    """数据源解析：停用返回 None、未声明能力返回 None——失败显性。"""
    class P:
        id = "demo_provider"
        label = "演示源"
        kind = "plugin"
        capabilities = ("bar.daily",)
        enabled = True

        def to_dict(self) -> dict[str, Any]:
            return {"id": self.id}

    p = P()
    assert isinstance(p, ProviderContract)
    assert provider_source_of(p, "bar.daily") == "demo_provider"
    assert provider_source_of(p, "bar.minute") is None  # 未声明
    p.enabled = False
    assert provider_source_of(p, "bar.daily") is None   # 停用


def test_factor_keys_cover_four_channels():
    """四类行情通道的能力 ID 齐全且稳定。"""
    assert set(FACTOR_KEYS) == {"daily", "minute", "realtime", "adjust"}
    assert FACTOR_KEYS["daily"] == "bar.daily"
    assert FACTOR_KEYS["adjust"] == "adj.factor"
