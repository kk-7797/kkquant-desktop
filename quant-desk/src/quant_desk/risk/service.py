"""风险纯计算的内核句柄（S3 / B4）：持仓归一、行情贴合、三指标、平仓规则。

客户端只负责 I/O：持仓原文与行情快照以 dict 送进来，内核还原本地结构再算。
这里不碰库、不碰网络，同一份入参重复调用结果一致，http 与 inproc 因此同结果。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from .exit_rules import ExitRule, evaluate_rule, merge_rules
from .overview import PositionRow, apply_quotes, build_risk_overview, normalize_positions

__all__ = ["RiskService", "row_from_dict"]


def _rule_from_dict(rule: dict[str, Any]) -> ExitRule:
    """规则 dict → ``ExitRule``。

    不走 ``ExitRule.from_dict``：那条路会拒绝未知规则名并抛错，而判定本身
    对未知规则应返回「未命中」，两者语义不同。
    """
    return ExitRule(
        type=str(rule.get("type") or "").upper(),
        enabled=bool(rule.get("enabled", True)),
        params=dict(rule.get("params") or {}),
        priority=int(rule.get("priority", 50)),
        scope=str(rule.get("scope") or "POSITION"),
    )


def row_from_dict(item: dict[str, Any]) -> PositionRow:
    return PositionRow(
        symbol=str(item.get("symbol") or ""),
        qty=float(item.get("qty") or 0.0),
        avg_cost=item.get("avg_cost"),
        price=item.get("price"),
        prev_close=item.get("prev_close"),
        market_value=item.get("market_value"),
    )


def _parse_now(value: Any) -> datetime | None:
    """跨界时 ``now`` 是 ISO 字符串（JSON 没有 datetime），本地是 datetime。"""
    if value is None or isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


class RiskService:
    """无状态句柄：方法都是纯函数，等待只是为了与代理接口形态一致。"""

    async def positions(self, payload: Any) -> list[PositionRow]:
        """把任意形状的持仓返回归一化成行列表（供客户端取 symbol 拉行情）。"""
        return normalize_positions(payload)

    async def overview(
        self,
        positions: list[dict[str, Any]],
        quotes: list[dict[str, Any]] | None = None,
        *,
        source: str,
        quotes_online: bool,
        quotes_error: str | None = None,
        risk_summary: dict[str, Any] | None = None,
        extras: dict[str, Any] | None = None,
        now: str | None = None,
    ) -> dict[str, Any]:
        """贴行情并算三项指标。``now`` 只影响 ``as_of``，便于测试固定时间。"""
        rows = [
            row_from_dict(item) if isinstance(item, dict) else item
            for item in (positions or [])
        ]
        apply_quotes(rows, quotes or [])
        return build_risk_overview(
            rows,
            source=source,
            quotes_online=quotes_online,
            quotes_error=quotes_error,
            risk_summary=risk_summary,
            now=_parse_now(now),
            extras=extras,
        )

    async def evaluate_rule(
        self,
        rule: dict[str, Any],
        *,
        avg_cost: float,
        last_price: float,
        qty: int,
        highest_price: float = 0.0,
        holding_minutes: float | None = None,
        now: str | None = None,
    ) -> str:
        """平仓规则判定：命中返回中文原因，未命中返回空串。"""
        return evaluate_rule(
            _rule_from_dict(rule),
            avg_cost=avg_cost,
            last_price=last_price,
            qty=int(qty),
            highest_price=highest_price,
            holding_minutes=holding_minutes,
            now=_parse_now(now),
        )

    async def merge_rules(
        self, raw: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]:
        """用户配置合并到默认规则上：缺项补默认、未知项忽略、按 priority 排序。"""
        return [rule.to_dict() for rule in merge_rules(raw)]

    async def decide(
        self,
        rows: list[dict[str, Any]],
        rules: list[dict[str, Any]],
        *,
        now: str | None = None,
    ) -> list[dict[str, Any]]:
        """批量判定：每个持仓返回首个命中的规则与原因（未命中 reason 为空串）。

        每个持仓只取首个命中，和客户端原来「命中即 break」的口径一致；
        规则的优先级排序由 ``merge_rules`` 保证。
        """
        parsed = [_rule_from_dict(rule) for rule in rules or []]
        ts = _parse_now(now)
        verdicts: list[dict[str, Any]] = []
        for row in rows or []:
            reason = ""
            hit_rule = ""
            for rule in parsed:
                reason = evaluate_rule(
                    rule,
                    avg_cost=float(row.get("avg_cost") or 0.0),
                    last_price=float(row.get("last_price") or 0.0),
                    qty=int(row.get("qty") or 0),
                    highest_price=float(row.get("highest_price") or 0.0),
                    holding_minutes=row.get("holding_minutes"),
                    now=ts,
                )
                if reason:
                    hit_rule = rule.type
                    break
            verdicts.append({
                "symbol": str(row.get("symbol") or ""),
                "rule": hit_rule,
                "reason": reason,
            })
        return verdicts
