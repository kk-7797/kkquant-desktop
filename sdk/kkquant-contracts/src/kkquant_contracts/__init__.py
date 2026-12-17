"""KKQuant 稳定外围契约（MIT）。

本包只定义**接口契约**，不含任何实现、不含撮合 / 风控 / 实盘逻辑，也不引用
quant-desk 核心。第三方可只依赖本包编写数据源插件、因子插件或工具审计消费方，
而不必触碰 PolyForm NC 授权的核心代码。

设计纪律：

* **结构化契约**：全部用 :mod:`typing.Protocol` + ``@runtime_checkable``，核心现有类
  只要属性 / 方法对得上就算满足，不需要 import 本包——因此 MIT 契约不会反向污染 NC 核心。
* **稳定优先**：契约一经发布只增不改；废弃走 ``deprecated`` 语义，不重命名。
* **失败显性**：契约只描述"怎么表达算不出"，不替实现方决定数值——算不出就返回 error / None，
  不许拿 0 冒充结论。

授权：MIT（见本包 LICENSE）。核心引擎与客户端仍为 PolyForm Noncommercial 1.0.0。
"""
from __future__ import annotations

from .data import CapabilityContract, ProviderContract, FACTOR_KEYS, provider_source_of
from .factor import FactorContract, FactorValue
from .audit import ToolCallContract, EvidenceContract, SOURCE_NAMES

__all__ = [
    "CapabilityContract", "ProviderContract", "FACTOR_KEYS", "provider_source_of",
    "FactorContract", "FactorValue",
    "ToolCallContract", "EvidenceContract", "SOURCE_NAMES",
]

__version__ = "0.1.0"
