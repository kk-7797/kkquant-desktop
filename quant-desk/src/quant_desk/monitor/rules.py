"""监控规则模型与评估引擎（方案 4.1）。

6 种规则类型，按产品方案 4.1.1 定义。评估是纯逻辑——给定 MarketSnapshot，
每条规则返回 AlertTrigger 或 None。防骚扰（冷却 + 每日上限）在 RuleEngine 层。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

__all__ = [
    "Rule", "MarketSnapshot", "QuoteData", "AlertTrigger",
    "RuleEngine", "RULE_TYPES", "snapshot_from_dict",
]

RULE_TYPES = (
    "stop_loss_hit", "price_drop_pct", "price_breakout",
    "position_concentration", "system_degraded", "risk_cap_usage",
    # AI 大跌风险预警：由巡检引擎把 AIEngine 的风险分注入 snapshot.ai_risks，
    # 命中等级阈值即告警。与 price_drop_pct 的区别——那条是「已经跌了」，
    # 这条是「模型认为接下来 H 日内大跌的概率偏高」，属事前预警。
    "ai_risk_high",
)

# 引擎刚启动的这段时间里，网关/受控端探测结果会从"未探测"翻成"离线"，
# 这是启动噪声不是掉线事件，edge_only 规则在此窗口内不发告警。
SYSTEM_WARMUP_SECS = 120.0


class Rule(BaseModel):
    """监控规则。"""
    id: str = Field(..., description="规则 id，如 rule-0001")
    type: str = Field(..., description=f"规则类型，可选：{RULE_TYPES}")
    target: str = Field("", description="标的代码（system_degraded 可空）")
    params: dict[str, Any] = Field(default_factory=dict)
    cooldown_secs: int = Field(1800, description="冷却期秒数")
    daily_limit: int = Field(3, description="每标的每日触发上限")
    level: str = Field("P1", description="告警级别 P0/P1/P2")
    channels: list[str] = Field(default_factory=lambda: ["desk"])
    enabled: bool = True


@dataclass
class QuoteData:
    """单个标的的行情快照。"""
    symbol: str
    price: float
    prev_close: float = 0.0
    window_high: float = 0.0


@dataclass
class MarketSnapshot:
    """一次巡检采集的全部数据，供规则评估使用。"""
    quotes: dict[str, QuoteData] = field(default_factory=dict)
    total_asset: float = 0.0
    position_values: dict[str, float] = field(default_factory=dict)
    risk_used_pct: float = 0.0
    market_online: bool = True
    trader_online: bool = True
    # 是否「期望受控端在线」：单机模式下用户从不配置实盘执行端，受控端离线是
    # 常态而不是故障，不能按 P0「通道掉线」告警（否则每天固定刷几条 P0 噪音）。
    # 只要配置过实盘账户 / 有本地交易端 exe / 当前有会话，才算期望在线。
    trader_expected: bool = True
    # 建议的止损位（symbol -> stop_loss price），由巡检引擎从 advice 台账填充
    stop_losses: dict[str, float] = field(default_factory=dict)
    # AI 大跌风险分（symbol -> {prob, level, label, horizon, thr}），
    # 由巡检引擎调 AIEngine.predict 填充；未启用风险模型时为空字典
    ai_risks: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass
class AlertTrigger:
    """规则触发结果。"""
    rule_id: str
    symbol: str
    level: str
    message: str
    trigger_value: str = ""
    channels: list[str] = field(default_factory=list)


def snapshot_from_dict(data: dict[str, Any] | MarketSnapshot | None) -> MarketSnapshot:
    """把跨进程传回来的快照还原成 dataclass。

    句柄 RPC 里 ``quotes`` 是 ``{symbol: {...}}`` 的普通字典，而规则评估读的是
    ``q.price``——不还原成 ``QuoteData`` 就会在 ``_evaluate_one`` 里炸成 AttributeError。
    """
    if not data:
        return MarketSnapshot()
    payload = dict(data) if isinstance(data, dict) else dict(vars(data))
    if "quotes" in payload:
        payload["quotes"] = {
            str(symbol): (quote if isinstance(quote, QuoteData) else QuoteData(**quote))
            for symbol, quote in (payload["quotes"] or {}).items()
        }
    return MarketSnapshot(**payload)


def _evaluate_one(rule: Rule, snap: MarketSnapshot) -> AlertTrigger | None:
    """评估单条规则（不含防骚扰）。"""
    rtype = rule.type
    p = rule.params

    if rtype == "stop_loss_hit":
        symbol = rule.target
        stop = snap.stop_losses.get(symbol)
        q = snap.quotes.get(symbol)
        if stop is None or q is None:
            return None
        if q.price <= stop:
            return AlertTrigger(
                rule.id, symbol, rule.level,
                f"{symbol} 触及止损位 {stop}（现价 {q.price}）",
                trigger_value=f"price={q.price},stop={stop}",
                channels=rule.channels)

    if rtype == "price_drop_pct":
        symbol = rule.target
        q = snap.quotes.get(symbol)
        if q is None:
            return None
        pct = p.get("pct", 3.0)
        window = p.get("window", "intraday")
        base = q.window_high if window == "intraday" and q.window_high else q.prev_close
        if base <= 0:
            return None
        drop = (base - q.price) / base * 100
        if drop >= pct:
            return AlertTrigger(
                rule.id, symbol, rule.level,
                f"{symbol} 跌幅 {drop:.1f}% 超过阈值 {pct}%（基准 {base}）",
                trigger_value=f"drop={drop:.2f}%,pct={pct}%",
                channels=rule.channels)

    if rtype == "price_breakout":
        symbol = rule.target
        q = snap.quotes.get(symbol)
        if q is None:
            return None
        level = p.get("level", 0)
        if level > 0 and q.price >= level:
            return AlertTrigger(
                rule.id, symbol, rule.level,
                f"{symbol} 突破 {level}（现价 {q.price}）",
                trigger_value=f"price={q.price},level={level}",
                channels=rule.channels)

    if rtype == "position_concentration":
        symbol = rule.target
        pct = p.get("pct", 30.0)
        value = snap.position_values.get(symbol, 0)
        if snap.total_asset > 0 and value / snap.total_asset * 100 >= pct:
            return AlertTrigger(
                rule.id, symbol, rule.level,
                f"{symbol} 占总资产 {value / snap.total_asset * 100:.1f}% 超过 {pct}%",
                trigger_value=f"weight={value / snap.total_asset * 100:.2f}%",
                channels=rule.channels)

    trader_down = snap.trader_expected and not snap.trader_online
    if rtype == "system_degraded" and (not snap.market_online or trader_down):
        parts = []
        if not snap.market_online:
            parts.append("行情网关")
        if trader_down:
            parts.append("受控端")
        return AlertTrigger(
                rule.id, "", "P0",
                f"{'/'.join(parts)} 离线",
                trigger_value=f"market={snap.market_online},trader={snap.trader_online}",
                channels=rule.channels)

    if rtype == "ai_risk_high":
        symbol = rule.target
        info = snap.ai_risks.get(symbol)
        if not info:
            return None
        from ..ai.risk_advice import alert_level, risk_alert_message  # 延迟导入，避免包级循环
        min_level = int(p.get("min_level", 4))
        lv = int(info.get("level", 0))
        if lv < min_level:
            return None
        prob = float(info.get("prob", 0.0))
        label = str(info.get("label", ""))
        horizon = int(info.get("horizon", 10))
        thr = float(info.get("thr", 0.05))
        # 规则自带 level 优先（P0/P1/P2），但用风险的 alert_level 兜底以保证一致性
        lvl = rule.level if rule.level in ("P0", "P1", "P2") else (alert_level(lv, min_level) or "P1")
        return AlertTrigger(
            rule.id, symbol, lvl,
            risk_alert_message(symbol, prob, lv, label, horizon=horizon, thr=thr),
            trigger_value=f"risk_prob={prob:.4f},level={lv},min_level={min_level}",
            channels=rule.channels)

    if rtype == "risk_cap_usage":
        pct = p.get("pct", 80.0)
        if snap.risk_used_pct >= pct:
            return AlertTrigger(
                rule.id, "", "P0",
                f"日内额度使用 {snap.risk_used_pct:.1f}% 超过 {pct}%",
                trigger_value=f"used={snap.risk_used_pct:.2f}%",
                channels=rule.channels)

    return None


_SYSTEM_LABELS = {"market": "行情网关", "trader": "受控端"}


def _system_flags(snap: MarketSnapshot) -> dict[str, bool]:
    """各通道当前是否异常：``{"market": 行情不可用, "trader": 期望在线却离线}``。

    按维度保存，而不是拼成一个状态串：行情网关恢复/重启不该把「受控端离线」
    重新武装成一次新事件。2026-11-24 13:24 那条 P0 就是这么来的——FQGate 起来
    后状态串从 ``degraded:market+trader`` 变成 ``degraded:trader``，边沿判定
    误以为"又掉线了一次"，而受控端其实从头到尾没上线。
    """
    return {
        "market": not snap.market_online,
        "trader": bool(snap.trader_expected and not snap.trader_online),
    }


def _degraded_message(keys: list[str]) -> str:
    """只讲这次真的变坏的通道，不把历史离线项一起带进文案。"""
    return "/".join(_SYSTEM_LABELS.get(k, k) for k in keys) + " 离线"


class RuleEngine:
    """规则引擎：管理规则 + 防骚扰（冷却 + 每日上限 + 超限合并汇总）。

    防骚扰三层的含义必须分清：
    - **冷却**：同一条规则在冷却期内不重复推送（挡住 30s 巡检的重复命中）；
    - **每日上限**：同规则同标的每天最多 N 条，避免一个持续状态刷屏；
    - **合并汇总**：当天被上限挡下来的同类事件不再逐条积压，而是补一条
      「今日已超上限，后续合并」的汇总，让用户知道"还有更多，只是没逐条推"——
      默默吞掉和刷屏一样坏。
    """

    def __init__(self) -> None:
        self.rules: dict[str, Rule] = {}
        self._last_trigger: dict[str, float] = {}      # key -> ts
        self._daily_count: dict[str, tuple[str, int]] = {}  # key -> (date, count)
        # key -> (date, 被上限挡下的条数)
        self._suppressed: dict[str, tuple[str, int]] = {}
        # 已发过汇总的 key（当天）
        self._digest_sent: set[str] = set()
        # 系统健康状态（rule_id -> {"market": 异常?, "trader": 异常?}），
        # 用于 edge_only 规则按维度做边沿判定
        self._last_system_state: dict[str, dict[str, bool]] = {}
        # 引擎启动时刻：开机几十秒内网关探测结果会从"未探测"翻成"离线"，
        # 那不是掉线，是还没连上；窗口内不把 degraded 当事件发出去。
        self._started_at = time.monotonic()

    def add(self, rule: Rule) -> None:
        self.rules[rule.id] = rule

    def remove(self, rule_id: str) -> None:
        self.rules.pop(rule_id, None)

    def get_all(self) -> list[Rule]:
        return list(self.rules.values())

    def evaluate(self, snap: MarketSnapshot,
                 types: tuple[str, ...] | None = None) -> list[AlertTrigger]:
        """评估启用的规则，应用防骚扰后返回触发的告警。

        ``types`` 只评估指定规则类型（非交易时段只跑 system_degraded 用），
        但**仍然走同一套冷却与上限**——曾经的 `_check_system_health` 绕过
        防骚扰，结果通道掉线一晚写了几百条重复告警。
        """
        now = time.time()
        today = time.strftime("%Y-%m-%d")
        triggers: list[AlertTrigger] = []
        for rule in self.rules.values():
            if not rule.enabled:
                continue
            if types is not None and rule.type not in types:
                continue
            # edge_only（默认的通道掉线规则）：只在「正常 → 异常」的那一次告警。
            # 开机就离线、或一直离线，都由状态条常驻展示，不再每 10 分钟写一条 P0；
            # 否则没装 FQGate 的机器每次启动都堆一条，告警中心很快变垃圾桶。
            newly_down: list[str] = []
            if rule.type == "system_degraded" and rule.params.get("edge_only"):
                flags = _system_flags(snap)
                prev = self._last_system_state.get(rule.id)
                self._last_system_state[rule.id] = flags
                # 启动宽限：探测结果从"未探测"翻成"离线"是启动噪声，不是掉线事件
                warming = time.monotonic() - self._started_at < SYSTEM_WARMUP_SECS
                if prev is None or warming:
                    continue
                # 只对「刚刚变坏」的维度告警：恢复不报（状态条常驻展示），
                # 一个维度恢复也不该把另一个仍在坏的维度重新报一遍
                newly_down = [k for k, down in flags.items()
                              if down and not prev.get(k, False)]
                if not newly_down:
                    continue
            raw = _evaluate_one(rule, snap)
            if raw is None:
                continue
            if newly_down:
                # 文案只描述这次真正发生变化的通道
                raw.message = _degraded_message(newly_down)
            key = f"{rule.id}:{raw.symbol}"
            # 冷却期：直接跳过，不计入"被上限挡下"
            last = self._last_trigger.get(key)
            if last is not None and now - last < rule.cooldown_secs:
                continue
            entry = self._daily_count.get(key)
            if entry and entry[0] == today and entry[1] >= rule.daily_limit:
                # 超限：累计并（当天首次）补一条合并汇总
                sup = self._suppressed.get(key)
                count = sup[1] + 1 if sup and sup[0] == today else 1
                self._suppressed[key] = (today, count)
                if key not in self._digest_sent:
                    self._digest_sent.add(key)
                    triggers.append(self._digest(rule, raw, count))
                continue
            triggers.append(raw)
            self._last_trigger[key] = now
            count = entry[1] + 1 if entry and entry[0] == today else 1
            self._daily_count[key] = (today, count)
        return triggers

    @staticmethod
    def _digest(rule: Rule, raw: AlertTrigger, suppressed: int) -> AlertTrigger:
        target = raw.symbol or "全局"
        return AlertTrigger(
            rule_id=rule.id,
            symbol=raw.symbol,
            level=rule.level,
            message=(f"{target} 同类告警今日已超过 {rule.daily_limit} 条，"
                     f"后续 {suppressed} 条已合并，不再逐条推送"),
            trigger_value=f"merged={suppressed},limit={rule.daily_limit}",
            channels=list(raw.channels))

    def stats(self, rule_id: str, symbol: str = "",
              *, now: float | None = None) -> dict[str, Any]:
        """某条规则在某标的上的防骚扰计数（W6-3「为什么推给我」用）。

        只读快照，不改任何计数。跨日计数在这里不主动清理——调用方看到
        ``as_of`` 不是今天时，应当知道"今天还没推过"，而不是拿昨天的数当今天。
        """
        key = f"{rule_id}:{symbol or ''}"
        today = time.strftime("%Y-%m-%d")
        last = self._last_trigger.get(key)
        entry = self._daily_count.get(key)
        pushed = entry[1] if entry and entry[0] == today else 0
        sup = self._suppressed.get(key)
        suppressed = sup[1] if sup and sup[0] == today else 0
        now = time.time() if now is None else now
        rule = self.rules.get(rule_id)
        remaining = 0
        if rule is not None and last is not None:
            remaining = max(0, int(round(rule.cooldown_secs - (now - last))))
        return {
            "key": key,
            "as_of": today,
            "pushed_today": pushed,
            "suppressed_today": suppressed,
            "last_trigger_ts": last,
            "cooldown_remaining_secs": remaining,
        }

    def reset_daily(self) -> None:
        """跨日清理每日计数（由巡检引擎在开盘前调）。"""
        self._daily_count.clear()
        self._suppressed.clear()
        self._digest_sent.clear()
