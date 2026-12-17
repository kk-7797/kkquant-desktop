"""核心对齐测试：证明 NC 核心的现有类**结构上满足** MIT 契约。

这是 SDK 分层的关键证据——若没有它，SDK 只是一堆没人用的接口声明（摆设）。
本测试从 quant-desk 源码读真实类，用 isinstance 校验结构化契约；核心代码不需要
import SDK，MIT 契约不反向污染 NC 核心。

运行方式（需把 quant-desk/src 加入 path）：
    cd quant-desk && .venv/Scripts/python.exe -m pytest ../sdk/kkquant-contracts/tests/test_core_alignment.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

CORE_SRC = Path(__file__).resolve().parents[3] / "quant-desk" / "src"
if str(CORE_SRC) not in sys.path:
    sys.path.insert(0, str(CORE_SRC))

from kkquant_contracts import (  # noqa: E402
    CapabilityContract, ProviderContract, FactorContract, ToolCallContract,
)
from quant_desk.data.catalog import CAPABILITIES  # noqa: E402
from quant_desk.data.registry import PROVIDERS  # noqa: E402
from quant_desk.factor.definitions import FACTORS  # noqa: E402
from quant_desk.contracts.agent import ToolCall  # noqa: E402


def test_core_capabilities_satisfy_contract():
    """核心 Capability 全部满足 MIT 契约。"""
    assert CAPABILITIES, "词表不应为空"
    for cap in CAPABILITIES:
        assert isinstance(cap, CapabilityContract), f"{cap.id} 不满足 CapabilityContract"


def test_core_providers_satisfy_contract():
    """核心 Provider 全部满足 MIT 契约（含停用项——停用仍是可展示的 provider）。"""
    assert PROVIDERS
    for p in PROVIDERS:
        assert isinstance(p, ProviderContract), f"{p.id} 不满足 ProviderContract"


def test_core_factors_satisfy_contract():
    """核心内置因子全部满足 MIT 因子契约。"""
    assert FACTORS
    for f in FACTORS.values():
        assert isinstance(f, FactorContract), f"{f.name} 不满足 FactorContract"


def test_core_toolcall_satisfies_audit_contract_with_evidence():
    """核心 ToolCall（带 evidence）满足 MIT 审计契约——5 参构造兼容。"""
    call = ToolCall(
        name="ledger_summary", args={"days": 7}, result="ok",
        ok=True, duration_ms=1, evidence={"source": "trader:orders_filled"},
    )
    assert isinstance(call, ToolCallContract)
    assert call.evidence["source"] == "trader:orders_filled"

    # 向后兼容：老代码 5 参构造，evidence 默认为空 dict。
    legacy = ToolCall("old", {}, "ok", True, 2)
    assert isinstance(legacy, ToolCallContract)


if __name__ == "__main__":
    pytest.main([__file__, "-q"])
