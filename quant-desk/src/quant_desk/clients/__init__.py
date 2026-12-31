"""Layer 3 客户端：行情统一 kkdate，下单统一 kktrade。

2.0.1 起客户端不再连接其它行情/交易网关：行情走 kkdate 本机网关，
实盘下单走 kktrade 本机网关。

懒加载说明（PEP 562）
--------------------
本包顶层**不再** eager import ``market`` / ``trader``：二者经 ``relay`` 间接依赖
fastapi（web 层）。而离线脚本（如 ``ai/train.py`` 的 ``fetch_real_rows``）只用轻量
的 ``kkdate``（仅需 httpx）——若顶层 eager import，「导入一个行情客户端」会被迫拖入
整条 web 栈，在只装了 AI 依赖（numpy/torch/onnx/httpx）的环境里直接 ImportError。

改为按需 ``__getattr__`` 后：
- ``from quant_desk.clients.kkdate import KKDateClient`` 只加载 kkdate（httpx），
  不再触发 market/trader/relay/fastapi；
- ``from quant_desk.clients import MarketService`` 等既有顶层用法经 ``__getattr__``
  懒加载兼容（后端场景 fastapi 已安装，行为不变）。
"""
from __future__ import annotations

from typing import Any

__all__ = [
    "FQGateUnavailable",  # 兼容别名 -> KKDateUnavailable
    "KKDateClient", "KKDateUnavailable",
    "MarketService", "MarketUnavailable",
    "TraderClient", "TraderOffline", "new_client_order_id",
    "KKTradeClient", "KKTradeConfig", "KKTradeError", "KKTradeTimeout",
    "infer_market", "security_from_order_row",
    "PublicResearchClient", "ResearchFetch", "PublicResearchUnavailable",
]

# 公共名 → (子模块, 属性)。首次访问时才 import 对应子模块。
_LAZY: dict[str, tuple[str, str]] = {
    "FQGateUnavailable": ("kkdate", "KKDateUnavailable"),
    "KKDateClient": ("kkdate", "KKDateClient"),
    "KKDateUnavailable": ("kkdate", "KKDateUnavailable"),
    "MarketService": ("market", "MarketService"),
    "MarketUnavailable": ("market", "MarketUnavailable"),
    "TraderClient": ("trader", "TraderClient"),
    "TraderOffline": ("trader", "TraderOffline"),
    "new_client_order_id": ("trader", "new_client_order_id"),
    "KKTradeClient": ("kktrade", "KKTradeClient"),
    "KKTradeConfig": ("kktrade", "KKTradeConfig"),
    "KKTradeError": ("kktrade", "KKTradeError"),
    "KKTradeTimeout": ("kktrade", "KKTradeTimeout"),
    "infer_market": ("kktrade", "infer_market"),
    "security_from_order_row": ("kktrade", "security_from_order_row"),
    "PublicResearchClient": ("public_research", "PublicResearchClient"),
    "ResearchFetch": ("public_research", "ResearchFetch"),
    "PublicResearchUnavailable": ("public_research", "PublicResearchUnavailable"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr = target
    from importlib import import_module

    return getattr(import_module(f".{module_name}", __name__), attr)


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(__all__))
