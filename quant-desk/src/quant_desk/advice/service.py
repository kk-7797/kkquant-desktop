"""建议台账业务逻辑：状态机 + 异步包装 + 结算计算。

状态机（方案 4.2.2）::

    proposed ──accept──> accepted ──executed──> executed ──T+N──> outcome
        │                  │
        └──reject──> rejected
        └──T+1 收盘──> expired

规则：
- 只能从 proposed 转 accepted/rejected（decide）
- 只能从 accepted 转 executed（mark_executed）
- rejected 的建议也要结算（回答「如果听 AI 的会怎样」），但单独统计
- 结算在独立任务里跑，避免 agent 自己给自己打分
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Literal

from .models import (
    Advice,
    AdviceCreate,
    AdviceDecide,
    AdviceOutcome,
    AdviceRevise,
    AdviceStats,
    Alert,
    AlertCreate,
)
from .signal_models import StrategySignal, StrategySignalCreate
from .store import AdviceStore

logger = logging.getLogger(__name__)

__all__ = ["AdviceService", "AdviceStateError"]


class AdviceStateError(ValueError):
    """状态机非法转移。"""


class AdviceService:
    """建议台账服务：异步 API，内部用 to_thread 包装 sqlite3 同步操作。"""

    def __init__(self, store: AdviceStore) -> None:
        self.store = store

    # --- advice -----------------------------------------------------------

    async def create(self, req: AdviceCreate, *,
                     owner_scope: str = "GUEST", owner_id: str = "") -> Advice:
        # owner_scope/owner_id 必须透传给 store：游客/个人/多账号共库，漏传会让
        # 在线模式的建议落成"无主行"（对所有账号可见）
        return await asyncio.to_thread(
            self.store.create, req, owner_scope=owner_scope, owner_id=owner_id)

    async def get(self, advice_id: str) -> Advice | None:
        return await asyncio.to_thread(self.store.get, advice_id)

    async def list(self, *, date: str | None = None,
                   date_from: str | None = None,
                   date_to: str | None = None,
                   status: str | None = None,
                   symbol: str | None = None,
                   reject_reason: str | None = None,
                   owner_scope: str | None = None,
                   owner_id: str | None = None) -> list[Advice]:
        return await asyncio.to_thread(
            self.store.list, date=date, date_from=date_from, date_to=date_to,
            status=status, symbol=symbol,
            reject_reason=reject_reason, owner_scope=owner_scope,
            owner_id=owner_id)

    async def decide(self, advice_id: str, req: AdviceDecide, *,
                     owner_scope: str | None = None,
                     owner_id: str | None = None) -> Advice:
        """用户决策：proposed → accepted / rejected。

        拒绝必须带原因码（太贵 / 不同意逻辑 / 已自己买），落在 ``reject_reason``，
        台账可按原因筛出——这是训练 Agent 的数据来源。
        """
        advice = await self.get(advice_id)
        if advice is None:
            raise AdviceStateError(f"建议 {advice_id} 不存在")
        if advice.status != "proposed":
            raise AdviceStateError(
                f"建议 {advice_id} 当前状态为 {advice.status}，只能从 proposed 决策")

        new_status = "accepted" if req.decision == "accept" else "rejected"
        decided_at = datetime.now().isoformat(timespec="seconds")
        ok = await asyncio.to_thread(
            self.store.update_status, advice_id, new_status,
            decided_at=decided_at,
            order_client_id=req.order_client_id if new_status == "accepted" else None,
            reject_reason=req.reject_reason if new_status == "rejected" else None,
            owner_scope=owner_scope, owner_id=owner_id)
        if not ok:
            raise AdviceStateError(
                f"更新建议 {advice_id} 失败（可能不属于当前归属：别的账号的建议不能替你决策）")
        updated = await self.get(advice_id)
        assert updated is not None
        return updated

    async def revise(self, advice_id: str, req: AdviceRevise,
                     *, owner_scope: str = "GUEST",
                     owner_id: str = "") -> Advice:
        """改量：原建议记为 rejected（原因 qty_adjusted），按新数量生成一条新建议。

        不原地改 qty：台账必须保留"Agent 原来建议了什么"，否则事后复盘无法判断
        是 Agent 判断错，还是用户改量后才亏。新建议仍是 proposed，需要再确认。
        """
        advice = await self.get(advice_id)
        if advice is None:
            raise AdviceStateError(f"建议 {advice_id} 不存在")
        if advice.status != "proposed":
            raise AdviceStateError(
                f"建议 {advice_id} 当前状态为 {advice.status}，改量只能针对 proposed")

        decided_at = datetime.now().isoformat(timespec="seconds")
        # 安全修复(P1)：与 decide() 一致，改量原建议的 rejected 写入必须带 owner 过滤，
        # 否则 A 可按 id 把 B 的 proposed 建议改成 rejected 并生成自己的新建议。
        ok = await asyncio.to_thread(
            self.store.update_status, advice_id, "rejected",
            decided_at=decided_at, reject_reason="qty_adjusted",
            owner_scope=owner_scope, owner_id=owner_id)
        if not ok:
            raise AdviceStateError(
                f"更新建议 {advice_id} 失败（可能不属于当前归属）")

        source = advice.source if advice.source in ("octop", "web", "cli") else "web"
        new_req = AdviceCreate(
            symbol=advice.symbol, market=advice.market, side=advice.side,
            qty=req.qty,
            price_ref=advice.price_ref,
            stop_loss=req.stop_loss if req.stop_loss is not None else advice.stop_loss,
            position_pct=advice.position_pct,
            thesis=advice.thesis, confidence=advice.confidence,
            evidence={**advice.evidence, "revised_from": advice.id,
                      "qty_before": advice.qty},
            source=source,
        )
        return await self.create(new_req, owner_scope=owner_scope, owner_id=owner_id)

    async def mark_executed(self, advice_id: str,
                            order_client_id: str) -> Advice:
        """下单成功后标记：accepted → executed。"""
        advice = await self.get(advice_id)
        if advice is None:
            raise AdviceStateError(f"建议 {advice_id} 不存在")
        if advice.status != "accepted":
            raise AdviceStateError(
                f"建议 {advice_id} 当前状态为 {advice.status}，只能从 accepted 标记 executed")
        ok = await asyncio.to_thread(
            self.store.update_status, advice_id, "executed",
            order_client_id=order_client_id)
        if not ok:
            raise AdviceStateError(f"更新建议 {advice_id} 失败")
        updated = await self.get(advice_id)
        assert updated is not None
        return updated

    async def expire_stale(self, *, owner_scope: str | None = None,
                           owner_id: str | None = None) -> int:
        """把 proposed 超过 T+1 收盘的建议标记为 expired。"""
        return await asyncio.to_thread(
            self.store.expire_stale, owner_scope=owner_scope, owner_id=owner_id)

    # --- outcome ----------------------------------------------------------

    async def settle(self, advice_id: str, horizon_days: int,
                     price_at_settle: float) -> AdviceOutcome:
        """对一条建议做 T+N 结算。

        pnl_pct 按方向计算：买入正向，卖出反向。触及止损则 hit_stop=True。
        rejected 的建议也允许结算（用于回答「如果听 AI 的会怎样」）。
        """
        advice = await self.get(advice_id)
        if advice is None:
            raise AdviceStateError(f"建议 {advice_id} 不存在")
        if advice.status not in ("executed", "rejected"):
            raise AdviceStateError(
                f"建议 {advice_id} 状态为 {advice.status}，只有 executed/rejected 可结算")
        if advice.price_ref is None or advice.price_ref <= 0:
            raise AdviceStateError(f"建议 {advice_id} 缺少 price_ref，无法计算收益")

        if advice.side == "buy":
            pnl_pct = (price_at_settle - advice.price_ref) / advice.price_ref * 100
            hit_stop = (advice.stop_loss is not None
                        and price_at_settle <= advice.stop_loss)
        else:
            pnl_pct = (advice.price_ref - price_at_settle) / advice.price_ref * 100
            hit_stop = (advice.stop_loss is not None
                        and price_at_settle >= advice.stop_loss)

        outcome: Literal["win", "loss", "flat"] = (
            "win" if pnl_pct > 0 else "loss" if pnl_pct < 0 else "flat")
        result = AdviceOutcome(
            advice_id=advice_id,
            settle_date=datetime.now().strftime("%Y-%m-%d"),
            horizon_days=horizon_days, price_at_settle=price_at_settle,
            pnl_pct=round(pnl_pct, 4), hit_stop=hit_stop, outcome=outcome)
        await asyncio.to_thread(self.store.save_outcome, result)
        return result

    async def get_outcome(self, advice_id: str) -> AdviceOutcome | None:
        return await asyncio.to_thread(self.store.get_outcome, advice_id)

    async def outcomes_for(self, advice_ids: list[str]) -> dict[str, AdviceOutcome]:
        """台账列表的结算列：一次查出，缺结果的条目不出现（由前端显示"待结算"）。"""
        return await asyncio.to_thread(self.store.outcomes_map, advice_ids)

    async def list_outcomes(self, *, date_from: str | None = None,
                            date_to: str | None = None) -> list[AdviceOutcome]:
        return await asyncio.to_thread(
            self.store.list_outcomes, date_from=date_from, date_to=date_to)

    # --- stats ------------------------------------------------------------

    async def stats(self, period: Literal["week", "month"] = "week",
                    *, owner_scope: str | None = None,
                    owner_id: str | None = None) -> AdviceStats:
        days = 7 if period == "week" else 30
        today = datetime.now().date()
        date_from = (today - timedelta(days=days)).isoformat()
        date_to = today.isoformat()
        return await asyncio.to_thread(
            self.store.stats, date_from=date_from, date_to=date_to,
            owner_scope=owner_scope, owner_id=owner_id)

    # --- alert ------------------------------------------------------------

    async def create_alert(self, req: AlertCreate) -> Alert:
        return await asyncio.to_thread(self.store.create_alert, req)

    async def list_alerts(self, *, date: str | None = None,
                          level: str | None = None,
                          acked: bool | None = None) -> list[Alert]:
        return await asyncio.to_thread(
            self.store.list_alerts, date=date, level=level, acked=acked)

    async def ack_alert(self, alert_id: str) -> bool:
        return await asyncio.to_thread(self.store.ack_alert, alert_id)

    async def ack_alerts_group(self, *, rule_id: str, symbol: str | None = None,
                               level: str | None = None) -> int:
        """按折叠组确认（同 rule_id + 标的 + 级别的未确认告警一起归档）。"""
        return await asyncio.to_thread(
            self.store.ack_alerts_group, rule_id=rule_id, symbol=symbol,
            level=level)

    async def ack_all_alerts(self, *, before: str | None = None) -> int:
        return await asyncio.to_thread(self.store.ack_all_alerts, before=before)

    async def get_alert(self, alert_id: str) -> Alert | None:
        return await asyncio.to_thread(self.store.get_alert, alert_id)

    # --- strategy_signal → advice 闭环（方案 4.5.7）----------------------

    async def create_signal(self, req: StrategySignalCreate, *,
                            owner_scope: str = "GUEST",
                            owner_id: str = "") -> StrategySignal:
        """策略产生信号：记录 → 冲突检测 → 转建议。

        冲突处理规则：
        - 同向 pending 信号 → 合并（取较大数量），不重复转建议
        - 反向 pending 信号 → 双方标记 conflict，交用户裁决
        - 无 pending → 转成建议进台账，标记 converted

        owner_scope 一路透传到转建议这一步：策略属于谁，它产生的建议就属于谁，
        否则个人端「待你处理」永远查不到自己策略发出的建议。
        """
        sid = await asyncio.to_thread(
            self.store.create_signal,
            req.strategy_id, req.symbol, req.market, req.side, req.qty,
            req.price_ref, req.stop_loss, req.reason, req.is_paper,
            owner_scope=owner_scope, owner_id=owner_id,
            account_slot=req.account_slot, account_name=req.account_name,
            fill_price=req.fill_price, amount=req.amount,
            commission=req.commission, stamp_duty=req.stamp_duty,
            transfer_fee=req.transfer_fee, total_fee=req.total_fee,
            fee_source=req.fee_source, fee_profile=req.fee_profile)

        if req.auto_executed:
            # 运行实例已经真实成交：只留信号审计记录，绝不生成可确认建议，
            # 否则用户再点一次「接受」会重复下单。
            await asyncio.to_thread(
                self.store.update_signal, sid, conflict_status="executed")
            signal = await asyncio.to_thread(self.store.get_signal, sid)
            assert signal is not None
            return signal

        pending = await asyncio.to_thread(
            self.store.find_active_signals, req.symbol, req.is_paper,
            owner_scope=owner_scope, owner_id=owner_id)
        # 排除自己
        pending = [s for s in pending if s.id != sid]

        if not pending:
            # 无冲突，直接转建议
            advice = await self._signal_to_advice(
                sid, req, owner_scope=owner_scope, owner_id=owner_id)
            await asyncio.to_thread(
                self.store.update_signal, sid,
                conflict_status="converted", advice_id=advice.id)
        else:
            same_side = [s for s in pending if s.side == req.side]
            opp_side = [s for s in pending if s.side != req.side]
            if same_side:
                # 同向合并：取数量较大的，其余标记 merged
                max_sig = max(same_side, key=lambda s: s.qty)
                if req.qty > max_sig.qty:
                    # 新信号更大，合并旧的
                    await asyncio.to_thread(
                        self.store.update_signal, max_sig.id,
                        conflict_status="merged")
                    advice = await self._signal_to_advice(
                        sid, req, owner_scope=owner_scope, owner_id=owner_id)
                    await asyncio.to_thread(
                        self.store.update_signal, sid,
                        conflict_status="converted", advice_id=advice.id)
                else:
                    # 旧信号更大，新信号合并
                    await asyncio.to_thread(
                        self.store.update_signal, sid,
                        conflict_status="merged")
            else:
                # 反向冲突：只标记新信号为 conflict，不改已转建议的信号状态
                # 已转建议的信号保留 advice_id，用户在建议台账里决策
                await asyncio.to_thread(
                    self.store.update_signal, sid,
                    conflict_status="conflict",
                    conflict_with=opp_side[0].id)

        signal = await asyncio.to_thread(self.store.get_signal, sid)
        assert signal is not None
        return signal

    async def _signal_to_advice(self, signal_id: str,
                                req: StrategySignalCreate,
                                *, owner_scope: str = "GUEST",
                                owner_id: str = "") -> Advice:
        """将信号转为建议进台账（建议归属与策略归属保持一致）。"""
        advice_req = AdviceCreate(
            symbol=req.symbol, market=req.market, side=req.side,
            qty=req.qty, price_ref=req.price_ref, stop_loss=req.stop_loss,
            thesis=f"[策略信号] {req.reason}" if req.reason else "策略信号",
            confidence="medium",
            evidence={"signal_id": signal_id, "strategy_id": req.strategy_id,
                      "is_paper": req.is_paper},
            source="octop")
        return await self.create(advice_req, owner_scope=owner_scope, owner_id=owner_id)

    async def list_signals(self, *, strategy_id: str | None = None,
                           symbol: str | None = None,
                           conflict_status: str | None = None,
                           is_paper: bool | None = None,
                           owner_scope: str | None = None,
                           owner_id: str | None = None
                           ) -> list[StrategySignal]:
        return await asyncio.to_thread(
            self.store.list_signals, strategy_id=strategy_id,
            symbol=symbol, conflict_status=conflict_status,
            is_paper=is_paper, owner_scope=owner_scope, owner_id=owner_id)

    async def resolve_conflict(self, signal_id: str,
                               accept: bool, *,
                               owner_scope: str = "GUEST",
                               owner_id: str = "") -> StrategySignal:
        """用户裁决冲突信号。

        accept=True：该信号转建议，对方标记 rejected。
        accept=False：该信号标记 rejected。
        """
        # 安全修复(P1)：裁决的读-改-写每一步都带 owner 过滤，
        # 杜绝 A 按 id 裁决 B 的冲突信号（转建议/置 rejected）。
        signal = await asyncio.to_thread(
            self.store.get_signal, signal_id,
            owner_scope=owner_scope, owner_id=owner_id)
        if signal is None:
            raise AdviceStateError(f"信号 {signal_id} 不存在（或不属于当前归属）")
        if signal.conflict_status != "conflict":
            raise AdviceStateError(
                f"信号 {signal_id} 状态为 {signal.conflict_status}，非 conflict")

        if accept:
            req = StrategySignalCreate(
                strategy_id=signal.strategy_id, symbol=signal.symbol,
                market=signal.market, side=signal.side, qty=signal.qty,
                price_ref=signal.price_ref, stop_loss=signal.stop_loss,
                reason=signal.reason, is_paper=signal.is_paper)
            advice = await self._signal_to_advice(
                signal_id, req, owner_scope=owner_scope, owner_id=owner_id)
            ok = await asyncio.to_thread(
                self.store.update_signal, signal_id,
                conflict_status="converted", advice_id=advice.id,
                owner_scope=owner_scope, owner_id=owner_id)
            if not ok:
                raise AdviceStateError(f"更新信号 {signal_id} 失败（不属于当前归属）")
            # 对方若仍是 conflict 状态则标记 rejected；已 converted 的不动
            if signal.conflict_with:
                other = await asyncio.to_thread(
                    self.store.get_signal, signal.conflict_with,
                    owner_scope=owner_scope, owner_id=owner_id)
                if other and other.conflict_status == "conflict":
                    await asyncio.to_thread(
                        self.store.update_signal, signal.conflict_with,
                        conflict_status="rejected",
                        owner_scope=owner_scope, owner_id=owner_id)
        else:
            ok = await asyncio.to_thread(
                self.store.update_signal, signal_id,
                conflict_status="rejected",
                owner_scope=owner_scope, owner_id=owner_id)
            if not ok:
                raise AdviceStateError(f"更新信号 {signal_id} 失败（不属于当前归属）")
            # 对方若是 conflict 状态则转为 converted；已 converted 的不动
            if signal.conflict_with:
                other = await asyncio.to_thread(
                    self.store.get_signal, signal.conflict_with,
                    owner_scope=owner_scope, owner_id=owner_id)
                if other and other.conflict_status == "conflict":
                    req = StrategySignalCreate(
                        strategy_id=other.strategy_id, symbol=other.symbol,
                        market=other.market, side=other.side, qty=other.qty,
                        price_ref=other.price_ref, stop_loss=other.stop_loss,
                        reason=other.reason, is_paper=other.is_paper)
                    advice = await self._signal_to_advice(
                        other.id, req, owner_scope=owner_scope, owner_id=owner_id)
                    await asyncio.to_thread(
                        self.store.update_signal, other.id,
                        conflict_status="converted", advice_id=advice.id,
                        owner_scope=owner_scope, owner_id=owner_id)

        updated = await asyncio.to_thread(
            self.store.get_signal, signal_id,
            owner_scope=owner_scope, owner_id=owner_id)
        assert updated is not None
        return updated
