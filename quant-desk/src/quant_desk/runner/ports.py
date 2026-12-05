"""运行引擎的 I/O 面（S3 / B4）：取数、下单、落账都从这里走。

``RunManager`` 保留运行实例的全部**状态与决策**（实例台账、tick 编排、策略实例、
风控闸门、信号去重）；本模块只做「取数 / 递交委托 / 记模拟盘成交」这类 I/O。

- inproc：``LocalRunPorts`` 直接调用本进程对象，行为与拆分前完全一致；
- http：kkcore 侧同一个 ``RunManager`` 通过桥接把动作交给客户端执行
  （见 ``core.py`` 的 ``_RemoteRunService``），内核不反连 api。

每个动作都只有「入参 → 数据」两层含义，解释与判定留在 ``RunManager``。
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any

from ..clients.market import MarketUnavailable

logger = logging.getLogger(__name__)

__all__ = ["LocalRunPorts", "brief_run", "collect_dicts", "fee_fields"]


def brief_run(run: Any) -> dict[str, Any]:
    """运行实例的最小上下文：跨进程只传归属与持仓字段。"""
    return {
        "id": str(getattr(run, "id", "") or ""),
        "mode": str(getattr(run, "mode", "") or ""),
        "channel": str(getattr(run, "channel", "") or ""),
        "owner_scope": str(getattr(run, "owner_scope", "") or "GUEST"),
        "owner_id": str(getattr(run, "owner_id", "") or ""),
        "account_slot": int(getattr(run, "account_slot", 0) or 0),
        "capital": float(getattr(run, "capital", 0.0) or 0.0),
        "symbols": list(getattr(run, "symbols", []) or []),
        "positions": dict(getattr(run, "positions", {}) or {}),
        "position_meta": dict(getattr(run, "position_meta", {}) or {}),
    }


def collect_dicts(node: Any):
    """递归收集响应里的字典行（各通道回报结构不统一）。"""
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from collect_dicts(value)
    elif isinstance(node, list):
        for value in node:
            yield from collect_dicts(value)


def fee_fields(result: dict[str, Any]) -> dict[str, Any]:
    """模拟盘成交结果里与费用相关的字段。"""
    return {key: result.get(key) for key in
            ("ok", "reason", "value", "commission", "stamp_duty",
             "transfer_fee", "total_fee")}


class LocalRunPorts:
    """本进程 I/O：把动作转给 ``RunManager`` 持有的对象。

    属性在调用时读取 ``manager``（测试会中途替换 ``manager.market``），
    不在这里缓存任何对象。
    """

    def __init__(self, manager: Any) -> None:
        self._mgr = manager

    async def call(self, op: str, payload: dict[str, Any] | None = None) -> Any:
        handler = getattr(self, f"_op_{op}", None)
        if handler is None:
            raise ValueError(f"未知的运行引擎 I/O 动作：{op}")
        return await handler(dict(payload or {}))

    @staticmethod
    def _ctx(payload: dict[str, Any]) -> Any:
        run = payload.get("run") or {}
        return SimpleNamespace(**run)

    def _paper(self, ctx: Any):
        return self._mgr._paper_for(ctx)

    # --- 行情 ---------------------------------------------------------------

    async def _op_klines(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            source, bars = await self._mgr.market.klines(
                payload["market"], payload["code"],
                count=int(payload.get("count") or 0),
                interval=str(payload.get("interval") or "day"))
        except MarketUnavailable as exc:
            # 跨进程后异常只能当数据回传：调用方按「行情不可用」落跳过原因
            return {"unavailable": True, "error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            return {"error": str(exc)}
        return {"source": source, "bars": list(bars or [])}

    async def _op_catalog(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        return list(await self._mgr.market.catalog_cn(
            max_items=int(payload.get("max_items") or 6000)) or [])

    async def _op_quotes(self, payload: dict[str, Any]) -> list[dict[str, Any]]:
        return list(await self._mgr.market.quote_snapshots(
            list(payload.get("symbols") or [])) or [])

    # --- 通道 ---------------------------------------------------------------

    async def _op_probe(self, payload: dict[str, Any]) -> dict[str, Any]:
        registry = self._mgr.registry
        entry = registry.get(payload["channel"]) if registry is not None else None
        if entry is None:
            return {"registered": False}
        try:
            result = await entry.probe()
        except Exception as exc:  # noqa: BLE001 - 探测异常按未就绪回传
            return {"registered": True, "error": str(exc)}
        return {
            "registered": True,
            "status": str(getattr(result, "status", "") or ""),
            "live_allowed": bool(getattr(result, "live_allowed", False)),
            "block_reason": str(getattr(result, "block_reason", "") or ""),
        }

    async def _op_summary(self, payload: dict[str, Any]) -> dict[str, Any]:
        client = self._mgr.fqgate_trade
        if client is None:
            return {"ok": False, "message": "fqgate 交易客户端未初始化"}
        result = await client.summary()
        return {
            "ok": bool(getattr(result, "ok", False)),
            "data": dict(result.data) if isinstance(getattr(result, "data", None), dict) else {},
            "message": str(getattr(result, "message", "") or ""),
        }

    async def _op_balance(self, payload: dict[str, Any]) -> dict[str, Any]:
        client = self._mgr.trader
        if client is None:
            return {"ok": False, "message": "受控端交易客户端未初始化"}
        result = await client.balance()
        return {
            "ok": bool(getattr(result, "ok", False)),
            "data": dict(result.data) if isinstance(getattr(result, "data", None), dict) else {},
            "message": str(getattr(result, "message", "") or ""),
        }

    async def _op_submit(self, payload: dict[str, Any]) -> dict[str, Any]:
        channel = str(payload["channel"])
        client = self._mgr.fqgate_trade if channel == "fqgate" else self._mgr.trader
        kwargs = dict(stock_no=payload["code"], amount=int(payload["qty"]),
                      price=round(float(payload["price"]), 2),
                      order_type="LIMIT",
                      client_order_id=str(payload.get("client_order_id") or ""))
        if payload["side"] == "buy":
            result = await client.buy(**kwargs)
        else:
            result = await client.sell(**kwargs)
        return {
            "ok": bool(getattr(result, "ok", False)),
            "error": str(getattr(result, "error", "") or ""),
            "message": str(getattr(result, "message", "") or ""),
            "entrustNo": _entrust_no(result),
        }

    async def _op_orders(self, payload: dict[str, Any]) -> dict[str, Any]:
        channel = str(payload["channel"])
        client = self._mgr.fqgate_trade if channel == "fqgate" else self._mgr.trader
        which = str(payload.get("kind") or "filled")
        result = (await client.orders_filled() if which == "filled"
                  else await client.orders_active())
        rows = list(collect_dicts(
            result.data if getattr(result, "ok", False) else None))
        return {"ok": bool(getattr(result, "ok", False)), "rows": rows}

    # --- 模拟盘 -------------------------------------------------------------

    async def _op_paper(self, payload: dict[str, Any]) -> dict[str, Any]:
        acct = self._paper(self._ctx(payload))
        return {
            "cash": float(acct.cash),
            "positions": {
                str(symbol): {
                    "qty": int(pos.qty),
                    "available_qty": int(pos.available_qty),
                    "avg_cost": float(pos.avg_cost or 0.0),
                    "highest_price": float(pos.highest_price or 0.0),
                    "opened_at": str(pos.opened_at or ""),
                }
                for symbol, pos in dict(acct.positions).items()
            },
        }

    async def _op_paper_buy(self, payload: dict[str, Any]) -> dict[str, Any]:
        ctx = self._ctx(payload)
        acct = self._paper(ctx)
        result = acct.buy(str(payload["symbol"]), int(payload["qty"]),
                          float(payload["price"]),
                          fee_profile=self._mgr._fee_profile_for(ctx))
        return fee_fields(result)

    async def _op_paper_sell(self, payload: dict[str, Any]) -> dict[str, Any]:
        ctx = self._ctx(payload)
        acct = self._paper(ctx)
        result = acct.sell(str(payload["symbol"]), int(payload["qty"]),
                           float(payload["price"]),
                           fee_profile=self._mgr._fee_profile_for(ctx))
        return fee_fields(result)

    async def _op_paper_total(self, payload: dict[str, Any]) -> float:
        acct = self._paper(self._ctx(payload))
        return float(acct.total_asset(dict(payload.get("prices") or {})))

    async def _op_fee_profile(self, payload: dict[str, Any]) -> dict[str, Any]:
        return dict(self._mgr._fee_profile_for(self._ctx(payload)).to_dict())

    async def _op_estimate_fee(self, payload: dict[str, Any]) -> dict[str, Any]:
        fee = self._mgr._fee_profile_for(self._ctx(payload)).compute(
            float(payload.get("amount") or 0.0), str(payload.get("side") or "buy"))
        return {"commission": fee.commission, "stamp_duty": fee.stamp_duty,
                "transfer_fee": fee.transfer_fee, "total": fee.total}

    async def _op_account(self, payload: dict[str, Any]) -> dict[str, Any]:
        account = self._mgr._account_for(self._ctx(payload))
        return {"name": str(getattr(account, "name", "") or "")}

    # --- 规则 ---------------------------------------------------------------

    async def _op_rule_config(self, payload: dict[str, Any]) -> dict[str, Any]:
        rules = self._mgr.trading_rules
        return {
            "present": rules is not None,
            "price_limit": bool(getattr(rules, "enable_price_limit", False)),
        }

    async def _op_rule_check(self, payload: dict[str, Any]) -> dict[str, Any]:
        rules = self._mgr.trading_rules
        if rules is None:
            return {"ok": True, "reason": ""}
        bar = payload.get("bar") or None
        if payload.get("side") == "buy":
            result = rules.can_buy(str(payload["code"]), float(payload["price"]),
                                   int(payload["qty"]), bar=bar)
        else:
            result = rules.can_sell(
                str(payload["code"]), float(payload["price"]),
                int(payload["qty"]),
                position={"available_qty": int(payload.get("available") or 0)},
                bar=bar)
        return {"ok": bool(result.ok), "reason": str(result.reason or "")}

    async def _op_risk_rules(self, payload: dict[str, Any]) -> dict[str, Any]:
        service = self._mgr.risk_control
        if service is None or not getattr(service, "enabled", False):
            return {"enabled": False, "rules": []}
        rows: list[dict[str, Any]] = []
        for rule in getattr(service, "rules", None) or []:
            if not getattr(rule, "enabled", True):
                continue
            rows.append({
                "type": str(getattr(rule, "type", "") or ""),
                "enabled": True,
                "params": dict(getattr(rule, "params", None) or {}),
                "priority": int(getattr(rule, "priority", 50) or 50),
                "scope": str(getattr(rule, "scope", "") or ""),
            })
        return {"enabled": True, "rules": rows}

    # --- 节拍 ---------------------------------------------------------------

    async def _op_sleep(self, payload: dict[str, Any]) -> None:
        await asyncio.sleep(float(payload.get("secs") or 0.0))


def _entrust_no(result: Any) -> str:
    """从通道响应里取委托编号（各网关字段名不统一）。"""
    for row in collect_dicts(getattr(result, "data", None)):
        for key in ("entrustNo", "entrust_no", "委托编号", "orderId",
                    "order_id", "entrustId"):
            value = row.get(key)
            if value:
                return str(value)
    return ""
