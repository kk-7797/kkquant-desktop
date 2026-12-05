"""监控引擎面（S3 / B4）：规则台账 + 巡检评估归内核，采集与推送归客户端。

监控不是叶子服务——入参是行情快照、事件流，出参是推给前端的告警。拆分方式：

- **规则与评估**（规则文件、防骚扰冷却/每日上限、告警落 alert 表）跟着建议台账
  走，由持有库的一侧（http 模式即 kkcore）负责；
- **采集与推送**（行情/受控端健康探测、AI 风险分、WebSocket 事件）留在客户端，
  客户端每轮把快照交进来、把返回的告警推出去，内核不反连客户端。
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from ..advice import AdviceService
from .defaults import ensure_default_rules, sync_stop_loss_rules
from .engine import MonitorEngine
from .rules import AlertTrigger, MarketSnapshot, Rule, RuleEngine, snapshot_from_dict

logger = logging.getLogger(__name__)

__all__ = ["MonitorService", "load_rules", "save_rules", "rules_file"]


def rules_file(data_dir: Path) -> Path:
    """规则持久化文件：``<data_dir>/monitor_rules.json``。"""
    return Path(data_dir) / "monitor_rules.json"


def load_rules(engine: RuleEngine, path: Path) -> None:
    p = Path(path)
    if not p.exists():
        return
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        for item in data.get("rules", []):
            engine.add(Rule(**item))
    except Exception as exc:
        logger.warning("监控规则加载失败：%s", exc)


def save_rules(engine: RuleEngine, path: Path) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"rules": [r.model_dump() for r in engine.get_all()]}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


class MonitorService:
    """句柄 ``monitor``：规则 CRUD、防骚扰计数、按快照评估并落告警。

    inproc 模式下它同时是巡检引擎本体（``start`` 起后台循环，采集/推送回调由
    api 注入，行为与拆分前完全一致）；http 模式下同一组接口由 kkcore 侧实例提供，
    客户端的句柄代理只负责采集、风险分与推送。
    """

    def __init__(self, advice: AdviceService, rules_path: Path) -> None:
        self.rules = RuleEngine()
        self._rules_path = Path(rules_path)
        load_rules(self.rules, self._rules_path)
        self._engine = MonitorEngine(self.rules, advice)
        # W4-2：通道掉线 / 额度耗尽两条 P0 开箱即用，写进规则文件供用户查看与改阈值
        if ensure_default_rules(self.rules):
            save_rules(self.rules, self._rules_path)

    # --- 客户端接线（采集 / 风险分 / 推送都在客户端）-------------------------

    def set_collector(self, collector: Any) -> None:
        self._engine.set_collector(collector)

    def set_risk_provider(self, provider: Any) -> None:
        self._engine.set_risk_provider(provider)

    def set_event_pusher(self, pusher: Any) -> None:
        self._engine.event_pusher = pusher

    async def start(self) -> None:
        await self._engine.start()

    async def stop(self) -> None:
        await self._engine.stop()

    async def tick(self) -> list[AlertTrigger]:
        """一轮完整巡检（采集 → 评估 → 写库 → 推送）。"""
        return await self._engine.tick()

    # --- 句柄契约：规则台账 ---------------------------------------------------

    def list_rules(self) -> list[Rule]:
        return self.rules.get_all()

    def get_rule(self, rule_id: str) -> Rule | None:
        return self.rules.rules.get(rule_id)

    def add_rule(self, rule: Rule) -> Rule:
        """添加或更新规则（按 id 覆盖），并立即落盘。"""
        self.rules.add(rule)
        save_rules(self.rules, self._rules_path)
        return rule

    def remove_rule(self, rule_id: str) -> None:
        self.rules.remove(rule_id)
        save_rules(self.rules, self._rules_path)

    def stats(self, rule_id: str, symbol: str = "") -> dict[str, Any]:
        return self.rules.stats(rule_id, symbol)

    def reset_daily(self) -> None:
        self.rules.reset_daily()

    def sync_stop_loss(self, stop_losses: dict[str, float]) -> list[Rule]:
        """按持仓止损位补齐/停用 ``rule-stop-`` 规则；有变化才落盘。"""
        changed = sync_stop_loss_rules(self.rules, dict(stop_losses or {}))
        if changed:
            save_rules(self.rules, self._rules_path)
        return changed

    # --- 句柄契约：评估 -------------------------------------------------------

    async def evaluate(self, snapshot: dict[str, Any] | MarketSnapshot,
                       types: tuple[str, ...] | None = None) -> list[dict[str, Any]]:
        """评估客户端采集好的快照（含 AI 风险分），落库并返回推送载荷。"""
        snap = snapshot_from_dict(snapshot)
        return await self._engine.evaluate_and_persist(
            snap, types=tuple(types) if types else None)

    def close(self) -> None:
        """无独占资源：库连接归 advice，规则文件每次写完即释放。"""
