"""内核服务装配（S3 / B3）：kkcore 侧的依赖图。

客户端只保留契约面与基础设施；私有服务连同它们的库连接一起归 kkcore。
每个服务在进程内单例，第一次被 open 时构造。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..config import Settings, get_settings
from .registry import Registry

logger = logging.getLogger(__name__)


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

    def _ensure_db(self) -> None:
        """本地库迁移先于任何服务建连。

        http 模式下库由 kkcore 独占，客户端那份 ``run_migration`` 不会再跑；
        旧库缺 owner_scope 列、local_* 表也在这一步补上，否则建议/记忆写入直接报错。
        """
        from ..local.migration import run_migration

        self._get("migration", lambda: run_migration(self.db_path))

    def memory(self) -> Any:
        from ..memory import MemoryService, MemoryStore

        def build() -> Any:
            self._ensure_db()
            store = self._get("memory_store", lambda: MemoryStore(self.db_path))
            return MemoryService(store)

        return self._get("memory", build)

    def sync_outbox(self) -> Any:
        """云端补传队列。写建议/预警的后台任务都在 kkcore，入队也必须在这侧。"""
        from ..local.sync_outbox import SyncOutboxStore

        def build() -> Any:
            self._ensure_db()
            return SyncOutboxStore(self.db_path)

        return self._get("sync_outbox", build)

    def advice(self) -> Any:
        from ..advice import AdviceService, AdviceStore
        from ..local.business_sync import BusinessSyncBridge

        def build() -> Any:
            self._ensure_db()
            store = AdviceStore(self.db_path)
            # 变更钩子跟着库里走：迁移后写发生在 kkcore，桥就必须建在 kkcore 侧，
            # 否则监控/策略这些后台产生的建议不会进 outbox（漏推）。
            store.on_change = BusinessSyncBridge(self.sync_outbox()).emit_row
            return AdviceService(store)

        return self._get("advice", build)

    def trust(self) -> Any:
        from ..trust import TrustService

        return self._get(
            "trust", lambda: TrustService(self.settings.risk, self.advice(), self.memory()))

    def plaza(self) -> Any:
        from ..strategy.plaza import PlazaService

        def build() -> Any:
            self._ensure_db()
            return PlazaService(self.db_path)

        return self._get("plaza", build)

    def strategy_store(self) -> Any:
        from ..strategy import StrategyStore

        def build() -> Any:
            self._ensure_db()
            return StrategyStore(self.db_path)

        return self._get("strategy_store", build)

    def strategy(self) -> Any:
        from ..strategy import StrategyService

        return self._get("strategy", lambda: StrategyService(self.strategy_store()))

    def strategy_control(self) -> Any:
        """启停控制与策略服务共用同一个 store（幂等表、状态流转必须同库同事务语义）。"""
        from ..strategy import StrategyControlService

        return self._get(
            "strategy_control",
            lambda: StrategyControlService(self.strategy_store()))

    def allocation(self) -> Any:
        from ..strategy import AllocationService

        return self._get(
            "allocation",
            lambda: AllocationService(self.settings.data_dir / "allocation.json"))

    def monitor(self) -> Any:
        """规则台账 + 巡检评估。告警落在 advice 的 alert 表，必须与建议同库。"""
        from ..monitor.service import MonitorService, rules_file

        return self._get(
            "monitor",
            lambda: MonitorService(self.advice(), rules_file(self.settings.data_dir)))

    def data_store(self) -> Any:
        """派生数据只读：运行引擎投递 P3b 派生线时要用（与客户端同一份库）。"""
        from ..data.store import DataStore

        def build() -> Any:
            self._ensure_db()
            return DataStore(self.db_path)

        return self._get("data_store", build)

    def run(self) -> Any:
        """运行引擎面：台账 + tick 编排在内核，行情/通道/模拟盘 I/O 交给客户端。"""
        from ..runner.service import RunService

        return self._get("run", lambda: RunService(self))

    def agent(self) -> Any:
        """Agent 引擎面：对话编排在内核，行情/账户/风控/模型 I/O 交给客户端。"""
        from ..agent.service import AgentRuntime

        return self._get("agent", lambda: AgentRuntime(self))

    def risk(self) -> Any:
        """风险纯计算面：持仓归一、行情贴合、三指标与平仓规则；无库、无网络。"""
        from ..risk.service import RiskService

        return self._get("risk", RiskService)

    def backtest(self) -> Any:
        """回测引擎面：撮合与绩效在内核；K 线由客户端拉好后送进来算。"""
        from ..backtest.service import BacktestService

        return self._get("backtest", BacktestService)

    def decay(self) -> Any:
        """策略衰减评估：依赖建议台账与策略服务，两者都在内核。"""
        from ..strategy.decay import DecayService

        return self._get("decay", lambda: DecayService(self.advice(), self.strategy()))

    def ai(self) -> Any:
        """AI 推理面：模型加载与预测缓存在内核；K 线由客户端拉取后送进来算。"""
        from ..ai import AIEngine

        def build() -> Any:
            engine = AIEngine(self.settings.ai, None)
            if self.settings.ai.enabled:
                engine.load_default_model()
            else:
                logger.info("AI 推理已通过 QD_AI_ENABLED=false 关闭")
            return engine

        return self._get("ai", build)


def default_registry(kernel: Kernel | None = None) -> Registry:
    k = kernel or Kernel()
    registry = Registry()
    registry.register("memory", k.memory)
    registry.register("advice", k.advice)
    registry.register("trust", k.trust)
    registry.register("strategy", k.strategy)
    registry.register("strategy_control", k.strategy_control)
    registry.register("plaza", k.plaza)
    registry.register("allocation", k.allocation)
    registry.register("decay", k.decay)
    registry.register("monitor", k.monitor)
    registry.register("run", k.run)
    registry.register("agent", k.agent)
    registry.register("ai", k.ai)
    registry.register("risk", k.risk)
    registry.register("backtest", k.backtest)
    return registry
