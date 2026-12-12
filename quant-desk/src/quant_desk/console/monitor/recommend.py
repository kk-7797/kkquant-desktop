"""七字段优化建议（REQ-AGT-20、24）。

七字段：``evidence / impact / action / risk_level / rollbackability / confidence /
data_gap``。约束：
- evidence 至少 1 条，或显式声明 ``data_gap``（数据不足）；
- ``action`` 不得包含"自动执行"；
- 数据不足时 ``confidence`` 不得为 high；
- Skill 候选区分厂商/开源/技术文章，不得表述为"最佳实践"。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

__all__ = ["SOURCE_TYPES", "CONFIDENCE_LEVELS", "RecommendationError",
           "Recommendation", "SkillCandidate", "RecommendService"]

SOURCE_TYPES = ("vendor", "open_source", "article")
CONFIDENCE_LEVELS = ("low", "medium", "high")


class RecommendationError(ValueError):
    """建议不满足七字段约束。"""


@dataclass
class Recommendation:
    evidence: list[str]
    impact: str
    action: str
    risk_level: str
    rollbackability: str
    confidence: str
    data_gap: str = ""

    def validate(self) -> None:
        if not self.evidence and not self.data_gap:
            raise RecommendationError("缺少证据且未声明 data_gap")
        if "自动执行" in self.action:
            raise RecommendationError("建议动作不得包含自动执行")
        if self.confidence not in CONFIDENCE_LEVELS:
            raise RecommendationError(f"非法置信度：{self.confidence}")
        if self.data_gap and self.confidence == "high":
            raise RecommendationError("数据不足时置信度不得为 high")

    def to_dict(self) -> dict[str, Any]:
        return {
            "evidence": self.evidence,
            "impact": self.impact,
            "action": self.action,
            "risk_level": self.risk_level,
            "rollbackability": self.rollbackability,
            "confidence": self.confidence,
            "data_gap": self.data_gap,
        }


@dataclass
class SkillCandidate:
    name: str
    source_type: str
    maturity: str
    license: str
    integration_cost: str
    fit: str
    url: str = ""
    notes: list[str] = field(default_factory=list)

    def validate(self) -> None:
        if self.source_type not in SOURCE_TYPES:
            raise RecommendationError(f"未知来源类型：{self.source_type}")
        if "最佳实践" in self.name or "最佳实践" in self.fit:
            raise RecommendationError("不得把单一来源表述为最佳实践")


class RecommendService:
    def build(self, evidence: list[str], impact: str, action: str,
              risk_level: str, rollbackability: str, confidence: str,
              data_gap: str = "") -> Recommendation:
        item = Recommendation(evidence=evidence, impact=impact, action=action,
                              risk_level=risk_level, rollbackability=rollbackability,
                              confidence=confidence, data_gap=data_gap)
        item.validate()
        return item

    def candidate_dict(self, candidate: SkillCandidate) -> dict[str, Any]:
        candidate.validate()
        return {
            "name": candidate.name,
            "source_type": candidate.source_type,
            "maturity": candidate.maturity,
            "license": candidate.license,
            "integration_cost": candidate.integration_cost,
            "fit": candidate.fit,
            "url": candidate.url,
            "note": "仅参考、未执行",
        }
