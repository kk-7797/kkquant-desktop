"""内核服务装配（S3 / B3）：kkcore 侧的依赖图。

客户端只保留契约面与基础设施；私有服务连同它们的库连接一起归 kkcore。
每个服务在进程内单例，第一次被 open 时构造。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..config import Settings, get_settings
from .registry import Registry


class Kernel:
    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings
        self._memo: dict[str, Any] = {}

    @property
    def settings(self) -> Settings:
        if self._settings is None:
            self._settings = get_settings()
        return self._settings

    @property
    def db_path(self) -> Path:
        return self.settings.data_dir / "quant_desk.sqlite3"

    def _get(self, name: str, factory: Callable[[], Any]) -> Any:
        if name not in self._memo:
            self._memo[name] = factory()
        return self._memo[name]

    def memory(self) -> Any:
        from ..memory import MemoryService, MemoryStore

        def build() -> Any:
            store = self._get("memory_store", lambda: MemoryStore(self.db_path))
            return MemoryService(store)

        return self._get("memory", build)

    def advice(self) -> Any:
        from ..advice import AdviceService, AdviceStore

        def build() -> Any:
            store = self._get("advice_store", lambda: AdviceStore(self.db_path))
            return AdviceService(store)

        return self._get("advice", build)

    def trust(self) -> Any:
        from ..trust import TrustService

        return self._get(
            "trust", lambda: TrustService(self.settings.risk, self.advice(), self.memory()))

    def plaza(self) -> Any:
        from ..strategy.plaza import PlazaService

        return self._get("plaza", lambda: PlazaService(self.db_path))

    def allocation(self) -> Any:
        from ..strategy import AllocationService

        return self._get(
            "allocation",
            lambda: AllocationService(self.settings.data_dir / "allocation.json"))


def default_registry(kernel: Kernel | None = None) -> Registry:
    k = kernel or Kernel()
    registry = Registry()
    registry.register("memory", k.memory)
    registry.register("trust", k.trust)
    registry.register("plaza", k.plaza)
    registry.register("allocation", k.allocation)
    return registry
