"""T+N 结算任务：对已执行建议按 horizon_days 结算盈亏。

独立于 agent 运行——避免 agent 自己给自己打分（方案 4.2.2）。
结算价通过 ``price_fetcher`` 回调获取，解耦行情源，便于测试与替换。
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta

from .models import AdviceOutcome
from .service import AdviceService

logger = logging.getLogger(__name__)

__all__ = ["SettleTask", "PriceFetcher"]

PriceFetcher = Callable[[str, str, date], Awaitable[float | None]]
"""``(symbol, market, settle_date) -> settle_price | None``。

settle_date 是「建议创建日 + horizon」那一天的收盘口径，取价方按它挑 K 线，
不能一律用最新价——任务停摆几天后再补结算，拿今天的价去结两周前的建议会算错盈亏。
返回 None 表示行情不可得，该条建议本次跳过，下次再结算。"""


class SettleTask:
    """T+N 结算任务。"""

    def __init__(self, service: AdviceService,
                 price_fetcher: PriceFetcher) -> None:
        self.service = service
        self.price_fetcher = price_fetcher

    async def run(self, horizon_days: int = 5) -> list[AdviceOutcome]:
        """对所有 executed 且未结算的建议做 T+N 结算。

        只结算 ``created_at + horizon_days < today`` 的建议：结算日当天的日 K 还没收盘，
        这时取到的「收盘价」可能是盘中价，宁可在收盘后（或次日）再结，也不写错数。
        行情不可得的建议跳过（返回 None），不报错，下次再试。
        """
        executed = await self.service.list(status="executed")
        existing = {o.advice_id for o in await self.service.list_outcomes()}
        today = datetime.now().date()

        results: list[AdviceOutcome] = []
        for advice in executed:
            if advice.id in existing:
                continue
            created = datetime.fromisoformat(advice.created_at).date()
            settle_date = created + timedelta(days=horizon_days)
            if settle_date >= today:
                logger.debug("建议 %s 未到 T+%d 结算日（created=%s）",
                             advice.id, horizon_days, created)
                continue
            try:
                price = await self.price_fetcher(
                    advice.symbol, advice.market, settle_date)
            except Exception as exc:
                logger.warning("获取 %s 结算价失败：%s", advice.symbol, exc)
                continue
            if price is None or price <= 0:
                logger.debug("建议 %s 行情不可得，跳过", advice.id)
                continue
            try:
                outcome = await self.service.settle(
                    advice.id, horizon_days, price)
                results.append(outcome)
                logger.info("结算 %s %s T+%d: pnl=%.2f%% outcome=%s",
                            advice.id, advice.symbol, horizon_days,
                            outcome.pnl_pct, outcome.outcome)
            except Exception as exc:
                logger.warning("结算建议 %s 失败：%s", advice.id, exc)
        return results

    async def run_rejected(self, horizon_days: int = 5) -> list[AdviceOutcome]:
        """对 rejected 建议也做结算——回答「如果听 AI 的会怎样」。

        单独统计，不混入采纳胜率（方案 4.2.2）。
        """
        rejected = await self.service.list(status="rejected")
        existing = {o.advice_id for o in await self.service.list_outcomes()}
        today = datetime.now().date()

        results: list[AdviceOutcome] = []
        for advice in rejected:
            if advice.id in existing:
                continue
            created = datetime.fromisoformat(advice.created_at).date()
            settle_date = created + timedelta(days=horizon_days)
            if settle_date >= today:
                continue
            try:
                price = await self.price_fetcher(
                    advice.symbol, advice.market, settle_date)
            except Exception:
                continue
            if price is None or price <= 0:
                continue
            try:
                outcome = await self.service.settle(
                    advice.id, horizon_days, price)
                results.append(outcome)
            except Exception as exc:
                logger.debug("结算 rejected 建议 %s 失败：%s", advice.id, exc)
        return results
