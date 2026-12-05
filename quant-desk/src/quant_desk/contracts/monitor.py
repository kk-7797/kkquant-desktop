"""监控与告警契约（S3 / B3）：规则模型与巡检快照。

规则评估与防骚扰逻辑仍在私有 ``monitor`` 模块；客户端只负责采集快照并构造规则。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field

__all__ = [
    "Rule", "MarketSnapshot", "QuoteData", "AlertTrigger", "RULE_TYPES",
]

RULE_TYPES = (
    "stop_loss_hit", "price_drop_pct", "price_breakout",
    "position_concentration", "system_degraded", "risk_cap_usage",
    # AI 大跌风险预警：由巡检引擎把 AIEngine 的风险分注入 snapshot.ai_risks，
    # 命中等级阈值即告警。与 price_drop_pct 的区别——那条是「已经跌了」，
    # 这条是「模型认为接下来 H 日内大跌的概率偏高」，属事前预警。
    "ai_risk_high",
)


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
