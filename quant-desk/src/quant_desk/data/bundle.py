"""DataBundle：一次策略调用需要的全部数据，装在一个对象里。

P1 起装单标的日线 + 同日标量位（``scalars`` 预留）；P3b 起 bars 里会带
7 条派生线（涨停/跌停/连板/首板/炸板/涨跌幅/每手）。目的是把
「拿 K 线」和「策略消费」解耦：策略只看到 ``bundle.bars``（与原先注入的
K 线列表同构），运行器与回测则按 manifest 决定装什么、装不到就报缺。

刻意保持薄：真正的多能力路由（Resolver）在 P2，这里先给运行时一个稳定
的投递形状，避免以后再改 ``runtime.push`` 的签名。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["DataBundle", "build_bundle"]


@dataclass
class DataBundle:
    manifest: dict[str, Any]
    bars: list[dict[str, Any]]
    source: str = ""
    # 缺失/降级的可选能力，随 bundle 带到事件与回测报告里，不吞掉
    quality: list[dict[str, Any]] = field(default_factory=list)
    scalars: dict[str, Any] = field(default_factory=dict)

    def __bool__(self) -> bool:
        # 运行器里 ``if not bundle`` 的直觉是「有没有 K 线」，不是「对象存在」
        return bool(self.bars)

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest": self.manifest,
            "bars": len(self.bars),
            "source": self.source,
            "quality": self.quality,
            "scalars": self.scalars,
        }


def build_bundle(manifest: dict[str, Any], bars: list[dict[str, Any]], *,
                 source: str = "",
                 quality: list[dict[str, Any]] | None = None,
                 scalars: dict[str, Any] | None = None) -> DataBundle:
    if not isinstance(bars, list):
        raise TypeError("DataBundle.bars 必须是 list[dict]（FQGate klines 的形状）")
    return DataBundle(
        manifest=dict(manifest or {}),
        bars=bars,
        source=str(source or ""),
        quality=list(quality or []),
        scalars=dict(scalars or {}),
    )
