"""策略业务逻辑：异步包装 + 状态流转校验。"""
from __future__ import annotations

import asyncio

from .diff import ItemRollbackResult, VersionDiff, apply_item_rollback, diff_versions
from .explain import BacktestExplanation, build_explanation
from .models import Strategy, StrategyBacktest, StrategyCreate, StrategyUpdate, StrategyVersion
from .store import StrategyStore

__all__ = ["StrategyService", "StrategyStateError", "VALID_TRANSITIONS"]

VALID_TRANSITIONS: dict[str, set[str]] = {
    "draft": {"verified", "stopped"},
    "verified": {"simulating", "stopped", "draft"},
    "simulating": {"live", "stopped", "verified"},
    "live": {"stopped"},
    "stopped": {"draft"},
}


class StrategyStateError(ValueError):
    """非法状态转移。"""


class StrategyService:
    def __init__(self, store: StrategyStore) -> None:
        self.store = store

    async def create(self, req: StrategyCreate, *,
                     owner_scope: str = "GUEST", owner_id: str = "") -> Strategy:
        # owner_* 必须透传给 store：游客与个人空间策略按归属隔离；漏传会 TypeError（/api/strategy/generate 500）
        return await asyncio.to_thread(
            self.store.create, req, owner_scope=owner_scope, owner_id=owner_id)

    async def get(self, strategy_id: str) -> Strategy | None:
        return await asyncio.to_thread(self.store.get, strategy_id)

    async def get_owner(self, strategy_id: str) -> tuple[str, str] | None:
        """取策略归属 (owner_scope, owner_id)，供写接口的越权校验使用。"""
        return await asyncio.to_thread(self.store.get_owner, strategy_id)

    async def list(self, *, status: str | None = None,
                   tag: str | None = None,
                   owner_scope: str | None = None,
                   owner_id: str | None = None) -> list[Strategy]:
        # owner_* 必须透传：个人端「我的策略」按归属过滤，漏传会 TypeError（/api/strategy 500）
        return await asyncio.to_thread(
            self.store.list, status=status, tag=tag,
            owner_scope=owner_scope, owner_id=owner_id)

    async def update(self, strategy_id: str, req: StrategyUpdate) -> Strategy | None:
        return await asyncio.to_thread(self.store.update, strategy_id, req)

    async def link_to_cloud(self, strategy_id: str, cloud_id: str,
                            rev: int = 1) -> Strategy | None:
        """转存结果记账（D3）：标 cloud_linked + 记云端 id，不做上传。"""
        return await asyncio.to_thread(
            self.store.link_to_cloud, strategy_id, cloud_id, rev)

    async def unlink_from_cloud(self, strategy_id: str) -> Strategy | None:
        """取消转存：退回 local_only（run_target 一并回落 local），不删云端副本。"""
        return await asyncio.to_thread(self.store.unlink_from_cloud, strategy_id)

    async def delete(self, strategy_id: str) -> bool:
        return await asyncio.to_thread(self.store.delete, strategy_id)

    async def transition_status(self, strategy_id: str,
                                new_status: str) -> Strategy:
        strategy = await self.get(strategy_id)
        if strategy is None:
            raise StrategyStateError(f"策略 {strategy_id} 不存在")
        allowed = VALID_TRANSITIONS.get(strategy.status, set())
        if new_status not in allowed:
            raise StrategyStateError(
                f"策略 {strategy_id} 状态 {strategy.status} 不能转到 {new_status}，"
                f"合法目标：{allowed or '无'}")
        updated = await self.update(strategy_id, StrategyUpdate(status=new_status))
        assert updated is not None
        return updated

    async def list_versions(self, strategy_id: str) -> list[StrategyVersion]:
        return await asyncio.to_thread(self.store.list_versions, strategy_id)

    async def get_version(self, strategy_id: str,
                          version: int) -> StrategyVersion | None:
        return await asyncio.to_thread(self.store.get_version, strategy_id, version)

    async def diff_versions(self, strategy_id: str, from_version: int,
                            to_version: int | None = None) -> VersionDiff | None:
        """对照两个版本；to_version 缺省用当前版本。"""
        strategy = await self.get(strategy_id)
        if strategy is None:
            return None
        target = to_version or strategy.version
        old = await self.get_version(strategy_id, from_version)
        new = await self.get_version(strategy_id, target)
        if old is None or new is None:
            return None
        return diff_versions(strategy, old, new)

    async def rollback_items(self, strategy_id: str, from_version: int,
                             keys: list[str]) -> ItemRollbackResult:
        """逐项回滚：按旧版本恢复选中的参数/假设，生成**新版本**（不回写历史）。"""
        strategy = await self.get(strategy_id)
        if strategy is None:
            return ItemRollbackResult(ok=False, error=f"策略 {strategy_id} 不存在")
        old = await self.get_version(strategy_id, from_version)
        if old is None:
            return ItemRollbackResult(ok=False, error=f"版本 {from_version} 不存在")
        result = await asyncio.to_thread(apply_item_rollback, strategy, old, keys)
        if not result.ok:
            return result
        updated = await self.update(strategy_id, StrategyUpdate(
            code=result.code, params=result.params, replace_params=True, status="draft"))
        result.strategy = updated.model_dump() if updated else None
        return result

    async def rollback(self, strategy_id: str, version: int) -> Strategy | None:
        return await asyncio.to_thread(self.store.rollback, strategy_id, version)

    async def save_backtest(self, strategy_id: str, market: str, code: str,
                            count: int, result: dict,
                            *, owner_scope: str = "GUEST") -> StrategyBacktest:
        # 回测记录同样按归属隔离：漏传会让 generate 流程把回测结果记成 GUEST，
        # 个人端查不到自己的回测（异常还被 app.py 的 except 吞成「回测失败」）
        return await asyncio.to_thread(
            self.store.save_backtest, strategy_id, market, code, count, result,
            owner_scope=owner_scope)

    async def list_backtests(self, strategy_id: str) -> list[StrategyBacktest]:
        return await asyncio.to_thread(self.store.list_backtests, strategy_id)

    async def explain_backtest(self, strategy_id: str,
                               backtest_id: str | None = None) -> BacktestExplanation | None:
        """解释一次回测：缺省解释该策略最新一次。没跑过回测返回 None（调用方转 404）。"""
        strategy = await self.get(strategy_id)
        if strategy is None:
            return None
        backtests = await self.list_backtests(strategy_id)
        if not backtests:
            return None
        if backtest_id:
            backtests = [b for b in backtests if b.id == backtest_id]
            if not backtests:
                return None
        target = max(backtests, key=lambda b: b.created_at)
        return await asyncio.to_thread(build_explanation, strategy, target)
