"""Skill 工具收集厂商/开源/最新技术方案（REQ-AGT-24）。

来源类型必须区分 ``vendor / open_source / article``；候选一律标注
"仅参考、未执行、接入需审批"，不得表述为"最佳实践"。
"""
from __future__ import annotations

from dataclasses import dataclass

from ..monitor.recommend import RecommendationError, RecommendService, SkillCandidate

__all__ = ["SOURCE_TYPES", "SkillSource", "SkillCollector"]

SOURCE_TYPES = ("vendor", "open_source", "article")


@dataclass
class SkillSource:
    source_type: str
    title: str
    summary: str
    maturity: str = "unknown"
    license: str = "unknown"
    integration_cost: str = "unknown"
    fit: str = "unknown"
    url: str = ""


class SkillCollector:
    def __init__(self, sources: list[SkillSource] | None = None) -> None:
        self._sources = list(sources or [])

    def add(self, source: SkillSource) -> None:
        self._validate(source)
        self._sources.append(source)

    @staticmethod
    def _validate(source: SkillSource) -> None:
        if source.source_type not in SOURCE_TYPES:
            raise RecommendationError(f"未知来源类型：{source.source_type}")
        if "最佳实践" in source.title or "最佳实践" in source.fit:
            raise RecommendationError("不得把单一来源表述为最佳实践")

    def collect(self, source_type: str | None = None) -> list[SkillSource]:
        for source in self._sources:
            self._validate(source)
        if source_type:
            return [s for s in self._sources if s.source_type == source_type]
        return list(self._sources)

    def to_candidates(self) -> list[dict]:
        service = RecommendService()
        result: list[dict] = []
        for source in self.collect():
            candidate = SkillCandidate(
                name=source.title,
                source_type=source.source_type,
                maturity=source.maturity,
                license=source.license,
                integration_cost=source.integration_cost,
                fit=source.fit,
                url=source.url,
            )
            data = service.candidate_dict(candidate)
            data["note"] = "仅参考、未执行、接入需审批"
            result.append(data)
        return result
