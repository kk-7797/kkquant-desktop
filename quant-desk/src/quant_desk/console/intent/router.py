"""意图路由与澄清（REQ-AGT-10）。

对能力目录做确定性关键词打分，产出"意图 + 目标能力 Top-N + 置信度"。
置信度不足或多义（同分跨子系统）时置 ``needs_clarification``，且不产生任何写操作。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ...catalog.models import CapabilityEntry

__all__ = ["Candidate", "IntentResult", "IntentRouter"]

_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_ALNUM_RE = re.compile(r"[a-zA-Z_]{2,}|\d{2,}")


def _ngrams(text: str) -> set[str]:
    """提取 2~4 字中文 n-gram 与英文/数字词，用于确定性命中。"""
    grams: set[str] = set()
    for run in _CJK_RUN_RE.findall(text or ""):
        for size in (2, 3, 4):
            for i in range(len(run) - size + 1):
                grams.add(run[i:i + size])
    for token in _ALNUM_RE.findall(text or ""):
        grams.add(token.lower())
    return grams


def _haystack(entry: CapabilityEntry) -> str:
    parts = [entry.semantic_name, entry.capability_id, entry.route, entry.source_system]
    return " ".join(parts).lower()


@dataclass
class Candidate:
    capability_id: str
    source_system: str
    semantic_name: str
    risk_level: str
    score: int
    confidence: float


@dataclass
class IntentResult:
    intents: list[str] = field(default_factory=list)
    candidates: list[Candidate] = field(default_factory=list)
    confidence: float = 0.0
    needs_clarification: bool = False
    clarify_question: str | None = None


class IntentRouter:
    def __init__(self, top_n: int = 3, min_confidence: float = 0.3) -> None:
        self.top_n = top_n
        self.min_confidence = min_confidence

    def route(self, text: str, entries: list[CapabilityEntry]) -> IntentResult:
        grams = _ngrams(text)
        scored: list[Candidate] = []
        for entry in entries:
            hay = _haystack(entry)
            score = sum(1 for gram in grams if gram in hay)
            if score > 0:
                confidence = min(1.0, score / 3)
                scored.append(Candidate(
                    capability_id=entry.capability_id,
                    source_system=entry.source_system,
                    semantic_name=entry.semantic_name,
                    risk_level=entry.risk_level,
                    score=score,
                    confidence=round(confidence, 3),
                ))
        scored.sort(key=lambda c: (c.score, c.confidence), reverse=True)
        top = scored[: self.top_n]

        if not top:
            return IntentResult(
                needs_clarification=True,
                clarify_question="没理解你的意思，请换个说法，或说明要查询/操作的具体对象。",
            )

        confidence = top[0].confidence
        # 多义：第一名与第二名同分但来自不同子系统，要求澄清。
        ambiguous = (len(top) >= 2 and top[0].score == top[1].score
                     and top[0].source_system != top[1].source_system)
        if confidence < self.min_confidence or ambiguous:
            names = "、".join(f"{c.semantic_name}({c.source_system})" for c in top)
            return IntentResult(
                intents=[c.capability_id for c in top],
                candidates=top,
                confidence=confidence,
                needs_clarification=True,
                clarify_question=f"你指的是下面哪一个？{names}。请补充更具体的说法。",
            )

        return IntentResult(
            intents=[c.capability_id for c in top],
            candidates=top,
            confidence=confidence,
            needs_clarification=False,
        )
