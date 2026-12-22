"""人工接管与紧急处置（方案 4.7）。

紧急操作不过风控闸门——平仓、撤单、收紧风控是减少风险敞口。
每个操作有审计记录 + 30 秒冷却期（防慌乱反复操作）。
"""
from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

logger = logging.getLogger(__name__)

__all__ = [
    "EmergencyService", "EmergencyAction", "EmergencyCooldownError",
    "COOLDOWN_SECS", "PRICE_SOURCE_IOC", "PRICE_SOURCE_LAST",
]

COOLDOWN_SECS = 30

# 全平取价口径：
#   IOC  —— 市价类「五档即成即撤」+ 空价，只有 relay/guling 支持（原行为）
#   LAST —— 用最新价转限价单，fqgate 通道只能走这条（插件交易不接受空价/非限价）
PRICE_SOURCE_IOC = "ioc"
PRICE_SOURCE_LAST = "last"

# 行情归一化后「最新价」可能出现的键（不同行情源字段名不一致）
_LAST_PRICE_KEYS = ("last", "price", "close", "最新价", "现价", "收盘价")

# 委托号可能的字段名：relay/guling 用 entrust_no / 合同编号，FQGate 插件用 contractNumber 一类。
# 这里只做**字段名兼容**，不等同于猜内容——取不到就如实报 no_entrust_rows，绝不编一个委托号去撤单。
_ENTRUST_NO_KEYS = (
    "entrust_no", "entrustNo", "entrust_id", "合同编号",
    "contractNumber", "contract_number", "contractNo", "contract_no",
)


def _pick(row: Any, keys: tuple[str, ...]) -> str:
    """按候选键取第一个非空字符串值。"""
    if not isinstance(row, dict):
        return ""
    for key in keys:
        value = row.get(key)
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


class EmergencyAction:
    all_stop = "all_stop"
    all_close = "all_close"
    emergency_cancel = "emergency_cancel"
    tighten_risk = "tighten_risk"


class EmergencyCooldownError(RuntimeError):
    """紧急操作处于冷却期内。携带剩余秒数，供 API 层映射为 429。"""

    def __init__(self, remaining: int) -> None:
        self.remaining = remaining
        super().__init__(f"紧急操作冷却中，还需 {remaining} 秒")


class EmergencyService:
    """紧急处置服务。操作有冷却期 + 审计日志。"""

    def __init__(self) -> None:
        self._last_action_time: float = 0.0
        self._audit_log: list[dict[str, Any]] = []

    def _check_cooldown(self) -> bool:
        if time.time() - self._last_action_time < COOLDOWN_SECS:
            remaining = int(COOLDOWN_SECS - (time.time() - self._last_action_time))
            raise EmergencyCooldownError(remaining)

    def _record(self, action: str, detail: str, result: dict[str, Any]) -> None:
        entry = {"action": action, "detail": detail, "result": result,
                 "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S")}
        self._audit_log.append(entry)
        self._last_action_time = time.time()
        logger.warning("紧急处置：%s %s → %s", action, detail, result)

    async def all_stop(self, strategy_service: Any) -> dict[str, Any]:
        """一键全停：停止所有策略产生新信号。"""
        self._check_cooldown()
        strategies = await strategy_service.list()
        stopped = 0
        for s in strategies:
            if s.status in ("live", "simulating", "verified"):
                try:
                    await strategy_service.transition_status(s.id, "stopped")
                    stopped += 1
                except Exception as exc:
                    logger.warning("停止策略 %s 失败：%s", s.id, exc)
        result = {"stopped": stopped, "total": len(strategies)}
        self._record(EmergencyAction.all_stop, f"{stopped}/{len(strategies)} 策略", result)
        return result

    async def all_close(self, trader: Any, *, channel: str = "guling",
                        price_source: str | None = None,
                        quote_last: Callable[[str], Awaitable[float | None]] | None = None,
                        ) -> dict[str, Any]:
        """一键全平：对所有持仓发卖出委托。不保证全部成交。

        ``channel`` / ``price_source`` 决定怎么发：
        - ``guling``（默认）：沿用原行为——``price=None`` + ``FIVE_LEVEL_IOC``；
        - ``fqgate``：插件交易只支持限价单，必须带价。取价口径 ``last`` 用最新价，
          取不到价的标的**不发单**并计入 ``no_price``，绝不凭猜的价格下单。
          数据源目前没有买一卖一/五档字段，所以「对手价」暂不可用（见方案 §12-3）。

        返回里 ``closed`` 只统计**通道明确接受**的委托；``ok=False`` 的回执不再被当成成功。
        """
        self._check_cooldown()
        code_channel = (channel or "guling").strip().lower()
        source = (price_source or "").strip().lower()
        if not source:
            source = PRICE_SOURCE_IOC if code_channel in ("guling", "relay") else PRICE_SOURCE_LAST
        if code_channel not in ("guling", "relay") and source == PRICE_SOURCE_IOC:
            self._record(EmergencyAction.all_close,
                         f"通道 {code_channel} 不支持 IOC 全平", {"error": "ioc_unsupported"})
            return {"error": "ioc_unsupported", "channel": code_channel,
                    "message": f"通道 {code_channel} 只支持限价单，IOC 全平不可用；"
                               f"请用 price_source=last 或切回 guling"}

        try:
            pos_result = await trader.position()
        except Exception as exc:
            result = {"error": str(exc), "channel": code_channel}
            self._record(EmergencyAction.all_close, "获取持仓失败", result)
            return result
        if not bool(getattr(pos_result, "ok", True)):
            # 查询失败 ≠ 没有持仓。当成"无事可做"会让人以为已经全平，必须显式报错。
            result = {"error": getattr(pos_result, "message", "") or "持仓查询失败",
                      "code": getattr(pos_result, "code", "") or "position_query_failed",
                      "channel": code_channel}
            self._record(EmergencyAction.all_close, "获取持仓失败", result)
            return result
        positions = pos_result.data if isinstance(pos_result.data, list) else []
        closed = 0
        failed = 0
        no_price: list[str] = []
        failures: list[dict[str, Any]] = []
        for pos in positions:
            qty = pos.get("available_qty") or pos.get("可用量") or 0
            symbol = pos.get("stock_no") or pos.get("代码") or ""
            if not (qty > 0 and symbol):
                continue
            price: Any = None
            order_type = "FIVE_LEVEL_IOC"
            if source == PRICE_SOURCE_LAST:
                order_type = "LIMIT"
                price = await quote_last(symbol) if quote_last is not None else None
                if price is None or float(price) <= 0:
                    no_price.append(symbol)
                    failed += 1
                    continue
            try:
                res = await trader.sell(symbol, int(qty), price=price, order_type=order_type)
            except Exception as exc:  # noqa: BLE001 - 单个标的失败不能中断全平
                failed += 1
                failures.append({"symbol": symbol, "error": str(exc)})
                continue
            ok = bool(getattr(res, "ok", True))
            code = getattr(res, "code", "") or ""
            if ok:
                closed += 1
            else:
                failed += 1
                failures.append({"symbol": symbol, "code": code,
                                 "message": getattr(res, "message", "")})
        result = {"closed": closed, "failed": failed, "total": len(positions),
                  "channel": code_channel, "price_source": source,
                  "no_price": no_price, "failures": failures}
        self._record(EmergencyAction.all_close,
                     f"平仓 {closed}/{len(positions)}（{code_channel}/{source}）", result)
        return result

    async def emergency_cancel(self, trader: Any, *, channel: str = "guling",
                               security_of: Callable[[dict[str, Any]], dict[str, str] | None] | None = None,
                               ) -> dict[str, Any]:
        """紧急撤单：撤销所有未成交委托。

        ``fqgate`` 通道撤单必须带 ``security{market,code}``（`fqgate_trade.py:519-543`）；
        从委托行推不出证券代码时**不猜**，计入 ``no_security`` 而不是发一个可能撤错票的请求。
        """
        self._check_cooldown()
        code_channel = (channel or "guling").strip().lower()
        try:
            orders_result = await trader.orders_active()
        except Exception as exc:
            result = {"error": str(exc), "channel": code_channel}
            self._record(EmergencyAction.emergency_cancel, "获取委托失败", result)
            return result
        if not bool(getattr(orders_result, "ok", True)):
            # 同上：查不到委托 ≠ 没有委托，静默返回 cancelled=0 会掩盖"没撤成"
            result = {"error": getattr(orders_result, "message", "") or "委托查询失败",
                      "code": getattr(orders_result, "code", "") or "orders_query_failed",
                      "channel": code_channel}
            self._record(EmergencyAction.emergency_cancel, "获取委托失败", result)
            return result
        orders = orders_result.data if isinstance(orders_result.data, list) else []
        cancelled = 0
        failed = 0
        no_security: list[str] = []
        no_entrust: list[int] = []
        failures: list[dict[str, Any]] = []
        # 委托行的字段名在各通道不同（relay 是 entrust_no/证券代码，插件可能是 contractNumber/stockCode）。
        # 一份都对不上时**不能静默跳过**：把行首字段名回传，让人看见是哪套 schema 对不上。
        row_keys: list[str] = sorted(orders[0].keys()) if orders and isinstance(orders[0], dict) else []
        for idx, order in enumerate(orders):
            entrust_no = _pick(order, _ENTRUST_NO_KEYS)
            if not entrust_no:
                no_entrust.append(idx)
                failed += 1
                continue
            kw: dict[str, Any] = {}
            if code_channel == "kktrade":
                security = security_of(order) if security_of is not None else None
                if not security:
                    no_security.append(str(entrust_no))
                    failed += 1
                    continue
                kw["security"] = security
            try:
                res = await trader.cancel(entrust_no, **kw)
            except Exception as exc:  # noqa: BLE001 - 单个撤单失败不能中断
                failed += 1
                failures.append({"entrust_no": entrust_no, "error": str(exc)})
                continue
            if bool(getattr(res, "ok", True)):
                cancelled += 1
            else:
                failed += 1
                failures.append({"entrust_no": entrust_no,
                                 "code": getattr(res, "code", "")})
        result = {"cancelled": cancelled, "failed": failed, "total": len(orders),
                  "channel": code_channel, "no_security": no_security,
                  "no_entrust_rows": no_entrust, "row_keys": row_keys,
                  "failures": failures}
        self._record(EmergencyAction.emergency_cancel,
                     f"撤单 {cancelled}/{len(orders)}（{code_channel}）", result)
        return result

    async def tighten_risk(self, risk_gate: Any) -> dict[str, Any]:
        """风控一键收紧：将单笔上限/日内额度降至 0，等效禁止新开仓。"""
        self._check_cooldown()
        risk_gate.cfg.max_order_value = 0
        risk_gate.cfg.daily_cap = 0
        result = {"max_order_value": 0, "daily_cap": 0}
        self._record(EmergencyAction.tighten_risk, "额度归零", result)
        return result

    def audit_log(self) -> list[dict[str, Any]]:
        return list(self._audit_log)
