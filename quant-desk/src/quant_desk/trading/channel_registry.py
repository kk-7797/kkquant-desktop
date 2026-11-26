"""通道注册表（串 specs + pregate + contract_gate）。

进程级单例，在 ``app.py`` lifespan 中按已注入的客户端初始化。
``GET /api/trade-channels`` 消费此注册表返回全通道状态。
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from typing import Any

from .contract_gate import ContractGate
from .pregate import PreGate, PreGateResult, make_pregate

# 哪些通道的下单路径真的会跑 ContractGate（目前只有 programmatic 入口 /api/order/channel
# 的 fqgate 分支；人工 /api/order 仍走 relay，未接契约校验）。加通道时同步改这里，
# 否则 /api/trade-channels 会谎报"已强制校验"。
CONTRACT_GATE_ENFORCED = frozenset({"fqgate"})
from .specs import TradeChannelSpec, ALL_SPECS, get_spec, spec_to_dict


@dataclass
class ChannelEntry:
    """单个通道的运行时条目。"""

    spec: TradeChannelSpec
    pregate: PreGate | None
    contract_gate: ContractGate

    async def probe(self, *, force: bool = False) -> PreGateResult:
        """探测该通道的可达性。"""
        if self.pregate is None:
            return PreGateResult(
                status="not_available",
                live_allowed=False,
                block_reason=f"通道 {self.spec.code} 的 PreGate 未实现（pregate_class={self.spec.pregate_class}）",
            )
        return await self.pregate.probe(force=force)


class ChannelRegistry:
    """通道注册表。"""

    def __init__(self) -> None:
        self._entries: dict[str, ChannelEntry] = {}
        for spec in ALL_SPECS:
            self._entries[spec.code] = ChannelEntry(
                spec=spec,
                pregate=None,
                contract_gate=ContractGate(spec),
            )

    def configure(
        self,
        *,
        fqgate_client: Any | None = None,
        guling_trader: Any | None = None,
    ) -> None:
        """按已注入的客户端配置 PreGate（在 lifespan 中调用）。"""
        for code, entry in self._entries.items():
            spec = entry.spec
            pg = make_pregate(
                spec,
                fqgate_client=fqgate_client,
                guling_trader=guling_trader,
            )
            # 只更新 pregate，contract_gate 保持不变
            self._entries[code] = ChannelEntry(spec=spec, pregate=pg, contract_gate=entry.contract_gate)

    def get(self, code: str) -> ChannelEntry | None:
        return self._entries.get(code)

    def all_entries(self) -> tuple[ChannelEntry, ...]:
        return tuple(self._entries.values())

    def desktop_entries(self) -> tuple[ChannelEntry, ...]:
        return tuple(e for e in self._entries.values() if e.spec.desktop_supported)

    async def probe_all(self, *, force: bool = False) -> list[dict[str, Any]]:
        """探测所有通道，返回序列化结果（供 API）。

        各通道相互独立，必须并发探测：串行时只要有一个通道在等远端超时，
        /api/trade-channels 就整体卡住（实测手动/行情端离线时 6s+）。
        """
        entries = list(self._entries.values())
        probed = await asyncio.gather(
            *(entry.probe(force=force) for entry in entries),
            return_exceptions=True,
        )
        results: list[dict[str, Any]] = []
        for entry, pregate_result in zip(entries, probed):
            if isinstance(pregate_result, BaseException):
                # 单个通道探测崩了不能拖垮整张表：按不可用上报，其余通道照常返回。
                pregate_result = PreGateResult(
                    status="not_available",
                    live_allowed=False,
                    block_reason=f"探测异常: {pregate_result}",
                )
            results.append({
                "spec": spec_to_dict(entry.spec),
                "pregate": pregate_result.as_dict(),
                # F3 修复：不再硬编码 True。ready 表示「契约校验器可实例化」，
                # enforced 表示「下单路径真的会跑它」——两者必须分开报，
                # 否则界面上的绿灯只是装饰。
                "contract_gate_ready": entry.contract_gate is not None,
                "contract_gate_enforced": entry.spec.code in CONTRACT_GATE_ENFORCED,
            })
        return results


_REGISTRY: ChannelRegistry | None = None


def get_registry() -> ChannelRegistry:
    """进程内单例。"""
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = ChannelRegistry()
    return _REGISTRY
