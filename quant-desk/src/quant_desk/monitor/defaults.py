"""三类 P0 规则接线（W4-2）。

计划要求「止损触及 / 通道掉线 / 额度耗尽」三类告警开箱即用，不依赖用户
先手工去 `/api/alerts/rules` 建规则。做法：

1. **系统级两条**（通道掉线、额度耗尽）在服务启动时确保存在，写进
   ``monitor_rules.json``，用户能在 `GET /api/alerts/rules` 里看见、能改阈值；
2. **止损触及**按标的生成——止损位来自建议台账（accepted/executed 的
   ``stop_loss``），每有新的持仓标的就补一条 ``rule-stop-<symbol>``，标的
   消失后对应规则停用（不删，保留 id 与历史告警的关联）。

默认级别都是 P0：这三类出问题，等用户下次打开软件再看已经晚了。
"""
from __future__ import annotations

from .rules import Rule, RuleEngine

__all__ = ["DEFAULT_RULES", "STOP_LOSS_PREFIX", "ensure_default_rules",
           "sync_stop_loss_rules"]

# 系统级两条：通道掉线、额度耗尽
DEFAULT_RULES = (
    Rule(
        id="rule-default-system-degraded",
        type="system_degraded",
        target="",
        params={"edge_only": True},
        # 掉线 30s 巡检一次，冷却 10 分钟：够快，又不至于刷屏
        cooldown_secs=600,
        daily_limit=3,
        level="P0",
        channels=["desk", "desktop"],
    ),
    Rule(
        id="rule-default-risk-cap-usage",
        type="risk_cap_usage",
        target="",
        params={"pct": 80.0},
        cooldown_secs=1800,
        daily_limit=3,
        level="P0",
        channels=["desk", "desktop"],
    ),
)

# 止损规则 id 前缀：`rule-stop-600519`
STOP_LOSS_PREFIX = "rule-stop-"


def ensure_default_rules(engine: RuleEngine) -> list[Rule]:
    """确保系统级 P0 规则存在；已存在则不动（用户可能改过阈值）。

    唯一例外：老的「通道掉线」规则补上 ``edge_only``（只在掉线那一次告警）。
    2026-11-21 起持久化规则默认边沿触发，但升级用户的历史 json 里没有这个
    key，必须迁移，否则「每次启动都堆一条 P0」的旧行为会继续。

    返回本次新增或迁移过的规则，便于调用方落盘与测试断言。
    """
    added: list[Rule] = []
    for rule in DEFAULT_RULES:
        current = engine.rules.get(rule.id)
        if current is not None:
            if (current.type == "system_degraded"
                    and "edge_only" not in (current.params or {})):
                current.params = {**(current.params or {}), "edge_only": True}
                added.append(current)
            continue
        # 深拷贝：DEFAULT_RULES 是模块级常量，直接把对象塞进引擎会让
        # 「用户改了阈值」变成「改了默认值」，后续进程/测试都跟着变
        copy = rule.model_copy(deep=True)
        engine.add(copy)
        added.append(copy)
    # 历史 json 里还可能有别的 system_degraded 规则（例如早期手建的
    # rule-test01）：它们没有 edge_only，会在每次巡检重复写告警。统一补上，
    # 一个事件只报一次。
    for _rule_id, rule in engine.rules.items():
        if (rule.type == "system_degraded"
                and "edge_only" not in (rule.params or {})):
            rule.params = {**(rule.params or {}), "edge_only": True}
            if rule not in added:
                added.append(rule)
    return added


def sync_stop_loss_rules(engine: RuleEngine,
                         stop_losses: dict[str, float]) -> list[Rule]:
    """按持仓标的补齐止损 P0 规则，并停用已无止损位的标的规则。

    只增改 ``rule-stop-`` 前缀的规则，用户自建的规则不受影响。
    返回新增或重新启用的规则。
    """
    changed: list[Rule] = []
    wanted = {f"{STOP_LOSS_PREFIX}{sym}": sym for sym in stop_losses}

    for rule_id, symbol in wanted.items():
        rule = engine.rules.get(rule_id)
        if rule is None:
            rule = Rule(
                id=rule_id,
                type="stop_loss_hit",
                target=symbol,
                params={},
                cooldown_secs=1800,
                daily_limit=3,
                level="P0",
                channels=["desk", "desktop"],
            )
            engine.add(rule)
            changed.append(rule)
        elif not rule.enabled:
            rule.enabled = True
            changed.append(rule)

    for rule_id, rule in engine.rules.items():
        if not rule_id.startswith(STOP_LOSS_PREFIX):
            continue
        if rule_id in wanted:
            continue
        if rule.enabled:
            rule.enabled = False
            changed.append(rule)

    return changed
