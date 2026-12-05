"""建议台账 / 复盘 / 确认 / 信号 / 告警 / 记忆 / 信任路由（P2 拆分：从 ``api/app.py`` 抽出）。

抽离原则：只搬路由，不改行为——归属过滤、PIN+nonce 确认、告警折叠、
回执"结果不明"语义、信任等级字段等与原实现逐一对应。
"""
from __future__ import annotations

from datetime import date as _date
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ...core import (
    AdviceCreate,
    AdviceDecide,
    AdviceRevise,
    AdviceStateError,
    AlertCreate,
    MemoryCreate,
    MemoryUpdate,
    Rule,
    StrategySignalCreate,
    build_daily_review,
    build_weekly_review,
    explain_alert,
)
from ...fees import FeeProfile
from ...local.receipt import build_receipt
from ...relay.hub import TraderOffline, TraderTimeout
from ..context import OwnerContext, get_owner_context

if TYPE_CHECKING:
    from ...core import AdviceService

router = APIRouter()


# --- 延迟导入避免 api.app ↔ api.routers 循环 --------------------------------

def _state(request: Request, key: str) -> Any:
    from ..app import _state as impl

    return impl(request.app, key)


def _require_confirm(request: Request, nonce: str | None, pin: str | None) -> None:
    from ..app import _require_confirm as impl

    impl(request.app, nonce, pin)


async def _read_client(request: Request, channel: str | None) -> Any:
    from ..app import _read_client as impl

    return await impl(request.app, channel)


class ConfirmPinSet(BaseModel):
    pin: str = ""


# --- 建议台账（方案 4.2）---------------------------------------------------

    # --- 建议台账（方案 4.2）-----------------------------------------------

    @router.post("/api/advice")
    async def advice_create(request: Request, req: AdviceCreate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """创建建议（MCP / Agent / Web 调用）。落库后返回完整记录。"""
        advice = await _state(request, "advice").create(
            req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return advice.model_dump()

    @router.get("/api/advice")
    async def advice_list(request: Request, date: str | None = None,
                          status: str | None = None,
                          symbol: str | None = None,
                          reject_reason: str | None = None,
                          with_outcome: bool = False,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """建议列表。可按 date / status / symbol / reject_reason 过滤。

        ``with_outcome=true`` 时每条带 ``outcome``（台账的 T+5 结算列）；
        没有结算的条目 ``outcome`` 为 null——前端必须显示"待结算"，不能显示空/0。
        """
        service: AdviceService = _state(request, "advice")
        items = await service.list(
            date=date, status=status, symbol=symbol, reject_reason=reject_reason,
            owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        payload = [a.model_dump() for a in items]
        if with_outcome and payload:
            outcomes = await service.outcomes_for([a.id for a in items])
            for row in payload:
                found = outcomes.get(row["id"])
                row["outcome"] = found.model_dump() if found else None
        return {"count": len(items), "items": payload}

    @router.get("/api/advice/stats")
    async def advice_stats(request: Request, period: str = "week",
                           owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """周/月统计：胜率、采纳率、结算数。"""
        if period not in ("week", "month"):
            raise HTTPException(400, "period 必须是 week 或 month")
        stats = await _state(request, "advice").stats(
            period, owner_scope=owner.owner_scope,
            owner_id=owner.owner_id)  # type: ignore[arg-type]
        return stats.model_dump()

    # --- 盘后复盘 / 周报（W3-3）------------------------------------------------

    async def _review_data(service: AdviceService, owner: OwnerContext, *,
                           date: str | None, date_from: str | None,
                           date_to: str | None) -> tuple[list[Any], dict[str, Any] | None, list[str]]:
        """取建议与结算。结算读取失败不抛错——卡片要显式说明"对错无法判定"。"""
        try:
            advices = await service.list(
                date=date, date_from=date_from, date_to=date_to,
                owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        except Exception as exc:  # noqa: BLE001 - 复盘不能因为一次读库失败就返回空卡
            raise HTTPException(503, {
                "code": "review_failed",
                "message": f"复盘数据读取失败：{exc}",
            }) from exc
        try:
            outcomes = await service.outcomes_for([a.id for a in advices]) if advices else {}
        except Exception as exc:  # noqa: BLE001
            return advices, None, [f"结算结果读取失败：{exc}"]
        return advices, outcomes, []

    @router.get("/api/review/daily")
    async def review_daily(request: Request, date: str | None = None,
                           owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """当日复盘卡。

        注意：本机目前是**按需计算**，没有 15:10 定时任务。响应里的 ``schedule``
        明说这一点——不能让界面暗示"系统会自动生成"。
        """
        day = date or _date.today().isoformat()
        service: AdviceService = _state(request, "advice")
        advices, outcomes, errors = await _review_data(
            service, owner, date=day, date_from=None, date_to=None)
        payload = build_daily_review(
            date=day, advices=advices, outcomes=outcomes,
            generated_at=datetime.now().isoformat(timespec="seconds"),
            errors=errors)
        payload["schedule"] = {"at": "15:10", "mode": "on_demand",
                               "note": "本机按需计算，尚未接入定时任务"}
        return payload

    @router.get("/api/review/week")
    async def review_week(request: Request, date: str | None = None,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """周报「说过 vs 做过」。默认取包含 ``date``（缺省今天）的那一周。"""
        day = _date.fromisoformat(date) if date else _date.today()
        monday = day - timedelta(days=day.weekday())
        sunday = monday + timedelta(days=6)
        service: AdviceService = _state(request, "advice")
        advices, outcomes, errors = await _review_data(
            service, owner, date=None,
            date_from=monday.isoformat(), date_to=sunday.isoformat())
        return build_weekly_review(
            date_from=monday.isoformat(), date_to=sunday.isoformat(),
            advices=advices, outcomes=outcomes,
            generated_at=datetime.now().isoformat(timespec="seconds"),
            errors=errors)

    @router.get("/api/advice/{advice_id}")
    async def advice_detail(request: Request, advice_id: str) -> dict[str, Any]:
        """建议详情 + 证据链 + 结算结果（若有）。"""
        service: AdviceService = _state(request, "advice")
        advice = await service.get(advice_id)
        if advice is None:
            raise HTTPException(404, f"建议* {advice_id} 不存在")
        outcome = await service.get_outcome(advice_id)
        return {"advice": advice.model_dump(),
                "outcome": outcome.model_dump() if outcome else None}

    # --- 回执卡（W2-4）--------------------------------------------------------

    @router.get("/api/advice/{advice_id}/receipt")
    async def advice_receipt(request: Request, advice_id: str, channel: str | None = None) -> dict[str, Any]:
        """回执：委托号 / 状态 / 成交 / 持仓变化 / 复核结果。

        券商回执拿不到时归 ``submitted_unconfirmed``，只允许"查询委托"——
        不能把"没消息"当成"没成交"，更不允许换新单号重发。

        ``channel`` 决定去哪条通道查委托与持仓：不传则用回执快照里记录的下单通道
        （老快照没有该字段时按 guling），只有确认快照记错时才需要显式覆盖。
        """
        service: AdviceService = _state(request, "advice")
        advice = await service.get(advice_id)
        if advice is None:
            raise HTTPException(404, f"建议 {advice_id} 不存在")
        placement = None
        try:
            placement = _state(request, "receipts").get(advice_id)
        except Exception as exc:  # noqa: BLE001 - 快照读坏按"没有快照"处理
            logger.warning("回执快照读取失败（%s）：%s", advice_id, exc)
        outcome = await service.get_outcome(advice_id)
        code_channel = (channel or (placement or {}).get("channel")
                        or "fqgate").strip().lower()

        broker_payload: Any = None
        broker_error: str | None = None
        unconfirmed = False
        coid = (placement or {}).get("client_order_id") or advice.order_client_id
        if coid:
            try:
                result = (await _read_client(request, code_channel).query_order(
                    client_order_id=coid)).as_dict()
                unconfirmed = bool(result.get("unconfirmed"))
                if result.get("ok"):
                    broker_payload = result.get("data")
                elif unconfirmed:
                    broker_error = None
                else:
                    broker_error = str(result.get("message") or result.get("code") or "未知错误")
            except (TraderOffline, TraderTimeout) as exc:
                broker_error = f"本机交易通道不可用：{exc}"
            except Exception as exc:  # noqa: BLE001 - 查询失败归"结果不明"
                broker_error = f"查询委托失败：{exc}"

        position_now: Any = None
        if not broker_error:
            try:
                position_now = (await _read_client(request, code_channel).position()).data
            except Exception:  # noqa: BLE001 - 仓位查不到只影响"变化"那一栏
                position_now = None

        receipt = build_receipt(
            advice=advice, placement=placement, broker_payload=broker_payload,
            broker_error=broker_error, unconfirmed=unconfirmed,
            position_now=position_now,
            outcome=outcome.model_dump() if outcome else None)
        if isinstance(receipt, dict):
            receipt["channel"] = code_channel
        return receipt

    # --- 确认校验（W2-3）：PIN + 一次性 nonce ---------------------------------

    @router.get("/api/confirm/state")
    async def confirm_state(request: Request, ) -> dict[str, Any]:
        """确认校验状态：是否已设 PIN、是否处于锁定期、nonce 有效期。"""
        return _state(request, "confirm").state()

    @router.post("/api/confirm/pin")
    async def confirm_set_pin(request: Request, req: ConfirmPinSet) -> dict[str, Any]:
        """设置 / 重置确认 PIN（6 位数字，只存派生值）。"""
        try:
            return _state(request, "confirm").set_pin(req.pin)
        except ConfirmError as exc:
            raise HTTPException(status_code=exc.status, detail=exc.to_detail()) from exc

    @router.post("/api/confirm/nonce")
    async def confirm_nonce(request: Request, ) -> dict[str, Any]:
        """签发一次性 nonce：60 秒有效、只能用一次，且 PIN 验证前先消费。"""
        return _state(request, "confirm").issue_nonce()

    @router.post("/api/advice/{advice_id}/decide")
    async def advice_decide(request: Request, advice_id: str, req: AdviceDecide,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """用户决策：accept / reject。只能从 proposed 转移。

        accept 要过 PIN + 一次性 nonce（W2-3）：这是会让钱动的那一步；
        reject 不需要——拒绝不承担风险，强加校验只会让人放弃写原因。

        决策要带归属过滤：同一台机器多账号共库，不能让 A 按 id 去改 B 的建议。
        """
        if req.decision == "accept":
            _require_confirm(request, req.nonce, req.pin)
        try:
            advice = await _state(request, "advice").decide(
                advice_id, req, owner_scope=owner.owner_scope,
                owner_id=owner.owner_id)
        except AdviceStateError as exc:
            raise HTTPException(409, str(exc)) from exc
        return advice.model_dump()

    @router.post("/api/advice/{advice_id}/revise")
    async def advice_revise(request: Request, advice_id: str, req: AdviceRevise,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """改量：原建议记 rejected（qty_adjusted），按新数量产出一条新建议。

        台账保留 Agent 原建议，复盘时才能分清"Agent 错了"还是"用户改量后才亏"。
        改量同样要过 PIN + nonce：它等价于"按我说的这个数量去下单"。
        """
        _require_confirm(request, req.nonce, req.pin)
        try:
            advice = await _state(request, "advice").revise(
                advice_id, req, owner_scope=owner.owner_scope,
                owner_id=owner.owner_id)
        except AdviceStateError as exc:
            raise HTTPException(409, str(exc)) from exc
        return advice.model_dump()

    @router.post("/api/advice/expire")
    async def advice_expire(request: Request, owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """手动触发过期清理：proposed 超过 T+1 收盘 → expired。"""
        n = await _state(request, "advice").expire_stale(
            owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        return {"expired": n}

    # --- 策略信号 → 建议闭环（方案 4.5.7）----------------------------------

    @router.post("/api/signals")
    async def signal_create(request: Request, req: StrategySignalCreate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """策略产生信号：自动冲突检测 → 无冲突转建议 → 冲突交用户裁决。"""
        signal = await _state(request, "advice").create_signal(
            req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        _state(request, "hub").publish({
            "type": "strategy_signal",
            "signal_id": signal.id,
            "strategy_id": signal.strategy_id,
            "symbol": signal.symbol,
            "side": signal.side,
            "qty": signal.qty,
            "conflict_status": signal.conflict_status,
            "advice_id": signal.advice_id,
        })
        return signal.model_dump()

    @router.get("/api/signals")
    async def signal_list(request: Request, strategy_id: str | None = None,
                          symbol: str | None = None,
                          conflict_status: str | None = None,
                          is_paper: bool | None = None,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        items = await _state(request, "advice").list_signals(
            strategy_id=strategy_id, symbol=symbol,
            conflict_status=conflict_status, is_paper=is_paper,
            owner_scope=owner.owner_scope, owner_id=owner.owner_id)
        accounts = _state(request, "accounts")
        out: list[dict[str, Any]] = []
        for sig in items:
            data = sig.model_dump()
            account = accounts.get(sig.account_slot) if sig.account_slot else None
            if not data.get("account_name") and account is not None:
                data["account_name"] = account.name or f"账户 {account.slot}"
            # 历史信号只有 price_ref：executed 的把参考价当成交价补上；未成交的
            # 仍保留"参考价"语义，金额只作预估。
            price = data.get("fill_price")
            if price is None and data.get("conflict_status") == "executed":
                price = data.get("price_ref")
                data["fill_price"] = price
            if data.get("amount") is None and price and sig.qty:
                data["amount"] = round(float(price) * int(sig.qty), 2)
            profile = FeeProfile(**data["fee_profile"]) if data.get("fee_profile") else (
                account.fee_profile() if account is not None else FeeProfile())
            data["fee_profile"] = profile.to_dict()
            if data.get("total_fee") is None and data.get("amount"):
                fee = profile.compute(float(data["amount"]), sig.side)
                data.update(fee.to_dict())
                data["fee_source"] = "estimated"
            elif data.get("total_fee") is not None and not data.get("fee_source"):
                data["fee_source"] = "paper" if sig.is_paper else "estimated"
            out.append(data)
        return {"count": len(out), "items": out}

    @router.post("/api/signals/{signal_id}/resolve")
    async def signal_resolve(request: Request, signal_id: str, body: dict[str, Any],
                              owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """用户裁决冲突信号。body: {"accept": true/false}。"""
        accept = bool(body.get("accept", False))
        try:
            signal = await _state(request, "advice").resolve_conflict(
                signal_id, accept, owner_scope=owner.owner_scope,
                owner_id=owner.owner_id)
        except AdviceStateError as exc:
            raise HTTPException(409, str(exc)) from exc
        _state(request, "hub").publish({
            "type": "strategy_signal",
            "signal_id": signal.id,
            "strategy_id": signal.strategy_id,
            "symbol": signal.symbol,
            "side": signal.side,
            "conflict_status": signal.conflict_status,
            "advice_id": signal.advice_id,
            "resolved": accept,
        })
        return signal.model_dump()

    # --- 告警记录 -----------------------------------------------------------

    @router.get("/api/alerts")
    async def alerts_list(request: Request, date: str | None = None,
                          level: str | None = None,
                          acked: bool | None = None,
                          dedup: bool = False) -> dict[str, Any]:
        """告警列表。

        ``dedup=true`` 时把同一规则（``rule_id + symbol + level``）的重复触发折叠成
        **一个事件**：保留最近一条 + ``repeat_count``（累计次数）+ ``first_triggered_at``
        （最早触发时间）。同一条「行情网关/受控端 离线」每次探测都写一条记录，
        原始条数会无限膨胀，界面把这种重复当"17 个故障"是错的。
        """
        items = await _state(request, "advice").list_alerts(
            date=date, level=level, acked=acked)
        if not dedup:
            return {"count": len(items), "items": [a.model_dump() for a in items]}

        groups: dict[tuple[str, str | None, str], dict[str, Any]] = {}
        for a in items:
            key = (a.rule_id, a.symbol, a.level)
            row = groups.get(key)
            if row is None:
                payload = a.model_dump()
                payload["repeat_count"] = 1
                payload["first_triggered_at"] = a.triggered_at
                payload["latest_triggered_at"] = a.triggered_at
                # 折叠事件的确认态：组内只要还有一条未确认，整组就仍是未确认，
                # 不能因为最新一条被确认，就把同规则的历史未确认记录一并“洗白”。
                payload["_any_unacked"] = a.ack_at is None
                payload["_latest_ack_at"] = a.ack_at
                groups[key] = payload
                continue
            row["repeat_count"] += 1
            if a.ack_at is None:
                row["_any_unacked"] = True
            ts = str(a.triggered_at or "")
            if ts and ts > str(row["latest_triggered_at"] or ""):
                # 更新到最近一次触发的那条（id / trigger_value 以最新为准）
                row["id"] = a.id
                row["trigger_value"] = a.trigger_value
                row["message"] = a.message
                row["latest_triggered_at"] = a.triggered_at
                row["_latest_ack_at"] = a.ack_at
            if ts and ts < str(row["first_triggered_at"] or ""):
                row["first_triggered_at"] = a.triggered_at

        for row in groups.values():
            # 全部已确认才回显最新那条的确认时间；否则保持未确认（ack_at=None）
            row["ack_at"] = None if row.pop("_any_unacked") else row.pop("_latest_ack_at")

        folded = sorted(groups.values(),
                        key=lambda r: str(r.get("latest_triggered_at") or ""),
                        reverse=True)
        return {"count": len(folded), "items": folded,
                "raw_count": len(items)}

    @router.post("/api/alerts")
    async def alerts_create(request: Request, req: AlertCreate) -> dict[str, Any]:
        """创建告警记录（供告警引擎调用）。"""
        alert = await _state(request, "advice").create_alert(req)
        return alert.model_dump()

    @router.post("/api/alerts/ack-group")
    async def alerts_ack_group(request: Request, body: dict[str, Any]) -> dict[str, Any]:
        """按折叠组确认：同 rule_id + 标的 + 级别的未确认告警一起归档。

        前端确认的是"一个事件"（dedup 折叠行），后端也必须把整组写成已确认；
        只 ack 最新一条会让组里残留的历史行把同一个事件重新查出来。
        """
        rule_id = str(body.get("rule_id") or "")
        if not rule_id:
            raise HTTPException(400, "缺少 rule_id")
        n = await _state(request, "advice").ack_alerts_group(
            rule_id=rule_id, symbol=body.get("symbol") or None,
            level=body.get("level") or None)
        return {"acked": n}

    @router.post("/api/alerts/ack-all")
    async def alerts_ack_all(request: Request, before: str | None = None) -> dict[str, Any]:
        """批量确认（一次性归档）历史告警。

        不删除记录，只写 ack_at：历史仍可回看，未确认计数归零。``before``
        可只归档该时间点之前的，默认全部。
        """
        n = await _state(request, "advice").ack_all_alerts(before=before)
        return {"acked": n}

    @router.post("/api/alerts/{alert_id}/ack")
    async def alerts_ack(request: Request, alert_id: str) -> dict[str, Any]:
        ok = await _state(request, "advice").ack_alert(alert_id)
        if not ok:
            raise HTTPException(404, f"告警 {alert_id} 不存在")
        return {"acked": True}

    @router.get("/api/alerts/{alert_id}/why")
    async def alerts_why(request: Request, alert_id: str) -> dict[str, Any]:
        """「为什么推给我」（W6-3）：规则 + 当时的值 + 判级理由 + 防骚扰计数。

        规则可能已被删：此时仍返回解释，但明确标 ``rule_exists=false``，
        并说明阈值无法追溯——不能拿"现在没有这条规则"当成"当时没有阈值"。
        """
        advice = _state(request, "advice")
        alert = await advice.get_alert(alert_id)
        if alert is None:
            raise HTTPException(404, f"告警 {alert_id} 不存在")
        monitor = _state(request, "monitor")
        rule = monitor.get_rule(alert.rule_id)
        stats = monitor.stats(alert.rule_id, alert.symbol or "")
        return explain_alert(alert.model_dump(), rule.model_dump() if rule else None, stats)

    # --- 监控规则 CRUD（方案 4.1 / 5.1）-------------------------------------

    @router.get("/api/alerts/rules")
    async def alert_rules_list(request: Request, ) -> dict[str, Any]:
        rules = _state(request, "monitor").list_rules()
        return {"count": len(rules), "rules": [r.model_dump() for r in rules]}

    @router.post("/api/alerts/rules")
    async def alert_rules_set(request: Request, rule: Rule) -> dict[str, Any]:
        """添加或更新监控规则（按 id 覆盖）。"""
        return _state(request, "monitor").add_rule(rule).model_dump()

    @router.delete("/api/alerts/rules/{rule_id}")
    async def alert_rules_delete(request: Request, rule_id: str) -> dict[str, Any]:
        _state(request, "monitor").remove_rule(rule_id)
        return {"deleted": rule_id}

    # --- 记忆可视化（方案 4.4）---------------------------------------------

    @router.get("/api/memory")
    async def memory_list(request: Request, category: str | None = None,
                          include_expired: bool = False,
                          all_owners: bool = False,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        """记忆列表。``all_owners=true``：不分空间——记忆是本机单用户资产，
        Agent 经 MCP 写入的记忆没有归属头，界面按空间过滤会一条都看不到。"""
        items = await _state(request, "memory").list(
            category=category, include_expired=include_expired,
            owner_scope=owner.owner_scope, all_owners=all_owners)
        return {"count": len(items), "items": [m.model_dump() for m in items]}

    @router.post("/api/memory")
    async def memory_create(request: Request, req: MemoryCreate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        mem = await _state(request, "memory").create(req, owner_scope=owner.owner_scope)
        return mem.model_dump()

    @router.get("/api/memory/{memory_id}")
    async def memory_detail(request: Request, memory_id: str) -> dict[str, Any]:
        mem = await _state(request, "memory").get(memory_id)
        if mem is None:
            raise HTTPException(404, f"记忆 {memory_id} 不存在")
        return mem.model_dump()

    @router.put("/api/memory/{memory_id}")
    async def memory_update(request: Request, memory_id: str, req: MemoryUpdate,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        mem = await _state(request, "memory").update(
            memory_id, req, owner_scope=owner.owner_scope)
        if mem is None:
            raise HTTPException(404, f"记忆 {memory_id} 不存在")
        return mem.model_dump()

    @router.delete("/api/memory/{memory_id}")
    async def memory_delete(request: Request, memory_id: str, all_owners: bool = False,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
        try:
            ok = await _state(request, "memory").delete(
                memory_id, owner_scope=owner.owner_scope, all_owners=all_owners)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not ok:
            raise HTTPException(404, f"记忆 {memory_id} 不存在")
        return {"deleted": memory_id}

    # --- 信任阶梯（方案 3.2 / 4.6）-----------------------------------------

    @router.get("/api/trust")
    async def trust_status(request: Request, ) -> dict[str, Any]:
        """当前信任等级、进度、护栏D护栏指标、升级阻碍。"""
        status = await _state(request, "trust").status()
        return {
            "current_level": status.current_level,
            "target_level": status.target_level,
            "dry_run": status.dry_run,
            "days_elapsed": status.days_elapsed,
            "days_needed": status.days_needed,
            "win_rate": status.win_rate,
            "win_rate_needed": status.win_rate_needed,
            "samples": status.samples,
            "samples_needed": status.samples_needed,
            "incidents": status.incidents,
            "guardrails": status.guardrails,
            "can_upgrade": status.can_upgrade,
            "blockers": status.blockers,
        }
