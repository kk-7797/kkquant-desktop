"""交易通道协议层（trading 包）。

提供「通道协议维度」的抽象，与现有「券商维度」（BrokerPort）正交：

    通道协议（怎么连）× 券商账户（连谁的柜台）

导出：
- ``TradeChannelSpec`` / ``ALL_SPECS`` / ``get_spec`` — 通道规格
- ``PreGate`` / ``PreGateResult`` / ``FQGatePreGate`` / ``GulingPreGate`` — 前置校验
- ``ContractGate`` / ``ContractGateResult`` — 协议契约校验
- ``ChannelRegistry`` — 注册表（串 specs + pregate + contract_gate）
"""

from .specs import (
    TradeChannelSpec,
    ALL_SPECS,
    FQGATE_SPEC,
    GULING_SPEC,
    QMT_SPEC,
    PAPER_SPEC,
    get_spec,
    desktop_specs,
    spec_to_dict,
)
from .pregate import (
    PreGate,
    PreGateResult,
    FQGatePreGate,
    GulingPreGate,
    make_pregate,
)
from .contract_gate import ContractGate, ContractGateResult
from .channel_registry import ChannelRegistry, ChannelEntry, get_registry, CONTRACT_GATE_ENFORCED

__all__ = [
    "TradeChannelSpec", "ALL_SPECS", "FQGATE_SPEC", "GULING_SPEC", "QMT_SPEC", "PAPER_SPEC",
    "get_spec", "desktop_specs", "spec_to_dict",
    "PreGate", "PreGateResult", "FQGatePreGate", "GulingPreGate", "make_pregate",
    "ContractGate", "ContractGateResult",
    "ChannelRegistry", "ChannelEntry", "get_registry", "CONTRACT_GATE_ENFORCED",
]
