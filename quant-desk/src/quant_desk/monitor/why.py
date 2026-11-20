"""告警「为什么推给我」的解释层（W6-3）。

产品纪律：一条推送必须能回答"为什么推给我"，而不是只给出"某标的跌了 4%"。
这里不改巡检与防骚扰逻辑，只把已经存在的四件事拼成一段可读的因果：

1. **哪条规则命中**（规则类型、标的、阈值）；
2. **当时的值**（告警落库时的 ``trigger_value``，原样拆开，不重新计算——
   巡检那一刻的行情已经过去了，重算会得到另一个数，那就成了编）；
3. **为什么是这个级别**（P0/P1/P2 的判级理由，按规则类型给）；
4. **防骚扰做了什么**（冷却、每日上限、今天已推几条、被合并几条）。

规则可能已经被用户删掉：那就明确说"规则已删除，这是历史告警，只能还原触发值"，
不能假装还知道阈值。
"""
from __future__ import annotations

from typing import Any

__all__ = ["RULE_TYPE_LABEL", "LEVEL_REASON", "explain_alert"]

RULE_TYPE_LABEL: dict[str, str] = {
    "stop_loss_hit": "止损被击穿",
    "price_drop_pct": "盘中跌幅超阈值",
    "price_breakout": "价格突破关注位",
    "position_concentration": "单一标的占比过高",
    "system_degraded": "行情/受控端掉线",
    "risk_cap_usage": "日内额度接近上限",
    "ai_risk_high": "模型预警后续大跌概率偏高",
}

# 判级理由按规则类型给，不是按级别给：同样是 P0，"掉线"和"止损"要说的不一样
LEVEL_REASON: dict[str, str] = {
    "stop_loss_hit": "止损位已经被击穿，这是已经发生的亏损，晚一步处理代价直接",
    "system_degraded": "行情或受控端掉线后，后面所有判断都不可信，必须先修通道",
    "risk_cap_usage": "额度接近上限，再下一单会被风控闸门直接拒绝",
    "price_drop_pct": "盘中跌幅超过你设的阈值，属于需要立刻看一眼的异动",
    "price_breakout": "价格突破你关注的位置，是否跟进要当场决定",
    "position_concentration": "单一标的占总资产过高，集中度风险需要降下来",
    "ai_risk_high": "模型判断未来若干交易日大跌概率偏高，属于事前预警",
}

LEVEL_TEXT: dict[str, str] = {"P0": "P0 需打断", "P1": "P1 通知", "P2": "P2 简报"}

# trigger_value 里常见的键，换成中文标签；没见过的键保留原名，不猜
VALUE_LABELS: dict[str, str] = {
    "price": "现价",
    "stop": "止损位",
    "level": "突破位",
    "drop": "跌幅",
    "pct": "阈值",
    "base": "基准价",
    "weight": "占比",
    "used": "额度已用",
    "market": "行情在线",
    "trader": "受控端在线",
    "risk_prob": "风险概率",
    "min_level": "预警等级下限",
    "merged": "合并条数",
    "limit": "每日上限",
}


def _split_values(raw: str) -> list[dict[str, str]]:
    """把 ``price=1700,stop=1710`` 拆成带中文标签的键值对。

    只做拆分与标签替换，不做单位换算、不做四舍五入——数字原样给出去，
    免得"看起来更整齐"把 4.23 写成 4.2。
    """
    items: list[dict[str, str]] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "=" not in part:
            items.append({"key": part, "label": part, "value": ""})
            continue
        key, value = part.split("=", 1)
        key = key.strip()
        items.append({
            "key": key,
            "label": VALUE_LABELS.get(key, key),
            "value": value.strip(),
        })
    return items


def explain_alert(alert: dict[str, Any], rule: dict[str, Any] | None,
                  stats: dict[str, Any] | None = None) -> dict[str, Any]:
    """把一条告警解释成"为什么推给我"。

    ``alert`` 是落库记录（dict），``rule`` 是当前规则（可能已被删除，为 None），
    ``stats`` 是 ``RuleEngine.stats()`` 的输出（可为空——进程刚启动时内存里没有计数）。
    """
    rule_id = str(alert.get("rule_id") or "")
    rule_type = str((rule or {}).get("type") or "")
    level = str(alert.get("level") or "P1")
    label = RULE_TYPE_LABEL.get(rule_type, rule_type or "未知规则")
    stats = stats or {}

    if rule is None:
        condition = (
            f"规则 {rule_id} 现在已经不存在（可能被删掉了），只能还原当时的触发值，"
            "阈值已无法追溯"
        )
    else:
        params = rule.get("params") or {}
        target = str(rule.get("target") or alert.get("symbol") or "")
        if rule_type == "stop_loss_hit":
            condition = f"你给 {target} 设了止损位，现价跌到止损位以下"
        elif rule_type == "price_drop_pct":
            condition = (f"{target} 从基准价往下跌，超过你设的 {params.get('pct', 3.0)}% 阈值"
                         f"（基准口径：{'盘中高点' if params.get('window', 'intraday') == 'intraday' else '昨收'}）")
        elif rule_type == "price_breakout":
            condition = f"{target} 价格涨到你关注的 {params.get('level', 0)} 之上"
        elif rule_type == "position_concentration":
            condition = f"{target} 占总资产的比例超过你设的 {params.get('pct', 30.0)}%"
        elif rule_type == "system_degraded":
            condition = "巡检时发现行情网关或受控端不在线"
        elif rule_type == "risk_cap_usage":
            condition = f"日内额度使用率超过你设的 {params.get('pct', 80.0)}%"
        elif rule_type == "ai_risk_high":
            condition = (f"模型给出的大跌风险等级达到 {params.get('min_level', 4)} 级及以上"
                         f"（预警窗口默认 {params.get('horizon', 10)} 个交易日）")
        else:
            condition = f"规则 {rule_id}（{rule_type or '未标类型'}）在巡检时命中"

    level_reason = LEVEL_REASON.get(rule_type, "按规则设置的级别推送，没有额外分级依据")
    if rule is not None and str(rule.get("level") or "") and str(rule.get("level")) != level:
        level_reason = f"规则当前设的级别是 {rule.get('level')}，这条告警落库时是 {level}"

    throttle = {
        "cooldown_secs": int((rule or {}).get("cooldown_secs") or 0),
        "daily_limit": int((rule or {}).get("daily_limit") or 0),
        "pushed_today": int(stats.get("pushed_today") or 0),
        "suppressed_today": int(stats.get("suppressed_today") or 0),
        "cooldown_remaining_secs": int(stats.get("cooldown_remaining_secs") or 0),
    }

    channels = [c for c in str(alert.get("delivered_channels") or "").split(",") if c]
    is_digest = "merged=" in str(alert.get("trigger_value") or "")

    parts = [f"这条是 {LEVEL_TEXT.get(level, level)}：{level_reason}"]
    if is_digest:
        parts.append("它不是新触发的一次命中，而是今天同类告警超过上限后的合并汇总")
    if throttle["daily_limit"]:
        parts.append(
            f"同规则同标的今天已逐条推 {throttle['pushed_today']}/{throttle['daily_limit']} 条"
            + (f"、合并 {throttle['suppressed_today']} 条" if throttle["suppressed_today"] else "")
        )
    if throttle["cooldown_secs"]:
        parts.append(f"冷却 {throttle['cooldown_secs']} 秒内不会重复推同一条")
    summary = "；".join(parts) + "。"

    trace: list[dict[str, str]] = [
        {"step": "规则命中", "detail": f"{label}（{rule_id}）在巡检时命中：{condition}"},
        {"step": "判级", "detail": f"{level} — {level_reason}"},
        {"step": "防骚扰", "detail": (
            f"今天已推 {throttle['pushed_today']} 条 / 上限 {throttle['daily_limit']} 条，"
            f"冷却 {throttle['cooldown_secs']} 秒"
            + (f"，合并 {throttle['suppressed_today']} 条" if throttle["suppressed_today"] else "")
            if throttle["daily_limit"] else "规则未设上限（当前不会限流）"
        )},
        {"step": "送达", "detail": f"渠道：{'/'.join(channels) if channels else '未记录'}"},
    ]

    return {
        "alert_id": str(alert.get("id") or ""),
        "rule_id": rule_id,
        "rule_type": rule_type,
        "rule_label": label,
        "rule_exists": rule is not None,
        "level": level,
        "level_reason": level_reason,
        "condition": condition,
        "values": _split_values(str(alert.get("trigger_value") or "")),
        "throttle": throttle,
        "channels": channels,
        "is_digest": is_digest,
        "summary": summary,
        "trace": trace,
    }
