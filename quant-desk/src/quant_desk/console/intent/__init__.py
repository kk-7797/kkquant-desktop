"""意图识别子包：确定性实体解析 + 候选能力 Top-N（REQ-AGT-10）。"""

from __future__ import annotations

from .entities import Entities, extract_entities
from .router import Candidate, IntentResult, IntentRouter

__all__ = ["Entities", "extract_entities", "Candidate", "IntentResult", "IntentRouter"]
