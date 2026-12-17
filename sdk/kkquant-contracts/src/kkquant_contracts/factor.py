"""因子插件契约（稳定外围，MIT）。

定义"一个因子长什么样"的最小约定：与 bar 一一对齐的序列、只用当根及之前数据（无前视）、
算不出用 ``None`` 而非 0。核心 ``quant_desk.factor.definitions.FactorSpec`` 结构上满足
:class:`FactorContract`，但不 import 本包。

注意：本契约只描述**纯函数签名**，不开放任意代码注入——核心的 ``register`` 仅供内核
内置扩展（策略代码有沙箱，因子不能开无沙箱执行口）。第三方因子插件应在自己的进程 /
受控环境里实现契约，按 MIT 条款分发。
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol, runtime_checkable

__all__ = ["FactorContract", "FactorValue"]

# 因子在每根 bar 的取值：None = 这一根算不出（训练窗不足/数据缺失），禁止补 0。
FactorValue = list[float | None]


@runtime_checkable
class FactorContract(Protocol):
    """一个因子的稳定形状：有名字、有最小样本要求、能校验、能计算。"""

    name: str
    label: str
    min_bars: int

    def validate(self, bars: Sequence[dict[str, Any]], params: dict[str, Any]) -> str | None:
        """返回不可计算的原因；``None`` 表示可算。失败必须给原因，不静默。"""
        ...

    def compute(self, bars: Sequence[dict[str, Any]],
                params: dict[str, Any] | None = None) -> FactorValue:
        """返回与 bars 等长的序列；第 i 项只可用 bars[:i+1]，杜绝前视。"""
        ...
