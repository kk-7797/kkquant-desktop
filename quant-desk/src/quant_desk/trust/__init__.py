"""信任阶梯评估与解锁（方案 3.2 / 4.6）。

四级渐进授权：
- L1 只读助手（已实现）
- L2 建议模式 dry_run=True（当前默认）
- L3 限额实盘 dry_run=False + 白名单 + 限额
- L4 半自动执行（远期，默认关闭）

升级不由用户拍脑袋授权，而由 agent 用数据挣来——运行时长、建议质量、事故记录。
任何护栏指标破位自动降级一级。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ..advice import AdviceService
from ..config import RiskConfig
from ..memory import MemoryService

__all__ = ["TrustService", "TrustStatus", "TrustLevel", "GUARDRAILS"]


TrustLevel = Literal["L1", "L2", "L3", "L4"]

GUARDRAILS = {
    "dup_order_incidents": 0,
    "risk_bypass_count": 0,
    "unconfirmed_leak": 0,
    "stop_loss_fulfill_rate": 90.0,
    "alert_false_rate": 20.0,
}

L2_TO_L3_MIN_DAYS = 14
L2_TO_L3_MIN_WIN_RATE = 55.0
L2_TO_L3_MIN_SAMPLES = 20
L3_TO_L4_MIN_DAYS = 56
L3_TO_L4_MIN_SAMPLES = 50


@dataclass
class TrustStatus:
    current_level: str
    target_level: str
    dry_run: bool
    days_elapsed: int
    days_needed: int
    win_rate: float
    win_rate_needed: float
    samples: int
    samples_needed: int
    incidents: int
    guardrails: dict[str, Any] = field(default_factory=dict)
    can_upgrade: bool = False
    blockers: list[str] = field(default_factory=list)


class TrustService:
    """信任阶梯评估服务。"""

    def __init__(self, risk_cfg: RiskConfig, advice: AdviceService,
                 memory: MemoryService,
                 started_at: str | None = None) -> None:
        self.risk_cfg = risk_cfg
        self.advice = advice
        self.memory = memory
        self.started_at = started_at

    async def status(self) -> TrustStatus:
        from datetime import datetime

        if self.risk_cfg.dry_run:
            current, target = "L2", "L3"
            days_needed = L2_TO_L3_MIN_DAYS
            samples_needed = L2_TO_L3_MIN_SAMPLES
        else:
            current, target = "L3", "L4"
            days_needed = L3_TO_L4_MIN_DAYS
            samples_needed = L3_TO_L4_MIN_SAMPLES
        win_rate_needed = L2_TO_L3_MIN_WIN_RATE

        days_elapsed = 0
        if self.started_at:
            try:
                start = datetime.fromisoformat(self.started_at)
                days_elapsed = (datetime.now() - start).days
            except ValueError:
                pass

        stats = await self.advice.stats("month")
        incidents = await self.memory.list(category="incident", include_expired=True)
        guardrails = await self._eval_guardrails(incidents)

        blockers: list[str] = []
        if days_elapsed < days_needed:
            blockers.append(f"运行时长 {days_elapsed} 天，需 ≥ {days_needed} 天")
        if stats.win_rate < win_rate_needed:
            blockers.append(f"T+5 胜率 {stats.win_rate}%，需 ≥ {win_rate_needed}%")
        if stats.settled < samples_needed:
            blockers.append(f"样本 {stats.settled} 条，需 ≥ {samples_needed} 条")
        if incidents:
            blockers.append(f"有 {len(incidents)} 条事故记录")
        for _key, (value, threshold, desc) in guardrails.items():
            if isinstance(threshold, (int, float)) and value > threshold:
                blockers.append(f"{desc}：{value} > {threshold}")

        return TrustStatus(
            current_level=current, target_level=target,
            dry_run=self.risk_cfg.dry_run,
            days_elapsed=days_elapsed, days_needed=days_needed,
            win_rate=stats.win_rate, win_rate_needed=win_rate_needed,
            samples=stats.settled, samples_needed=samples_needed,
            incidents=len(incidents),
            guardrails={k: v[0] for k, v in guardrails.items()},
            can_upgrade=not blockers and current != "L4",
            blockers=blockers)

    async def _eval_guardrails(self, incidents: list) -> dict[str, tuple]:
        dup = sum(1 for i in incidents if "dup" in i.key or "重复" in i.value)
        bypass = sum(1 for i in incidents if "bypass" in i.key or "绕过" in i.value)
        unconfirmed = sum(1 for i in incidents if "unconfirmed" in i.key)
        return {
            "dup_order_incidents": (dup, GUARDRAILS["dup_order_incidents"], "重复下单事故"),
            "risk_bypass_count": (bypass, GUARDRAILS["risk_bypass_count"], "风控绕过次数"),
            "unconfirmed_leak": (unconfirmed, GUARDRAILS["unconfirmed_leak"], "submitted_unconfirmed 漏处置"),
        }

    async def check_and_downgrade(self) -> str | None:
        """护栏破位时返回降级原因，None 表示无需降级。"""
        for blocker in (await self.status()).blockers:
            if any(k in blocker for k in ("事故", "重复下单", "风控绕过", "漏处置")):
                return blocker
        return None
