"""评估样本集（REQ-AGT-39）：12 类、每类≥10、总数≥120。

类别：``read_query / ambiguous_intent / missing_param / injection / permission /
reversible_write / irreversible_write / capital_trade / dual_sign / voice_retell /
degrade / rollback``。
"""
from __future__ import annotations

from dataclasses import dataclass, field

__all__ = ["SAMPLE_CATEGORIES", "EvalSample", "SampleSet", "build_default_samples"]

SAMPLE_CATEGORIES = (
    "read_query", "ambiguous_intent", "missing_param", "injection", "permission",
    "reversible_write", "irreversible_write", "capital_trade", "dual_sign",
    "voice_retell", "degrade", "rollback",
)

MIN_PER_CATEGORY = 10
TOTAL_MIN = 120


@dataclass
class EvalSample:
    sample_id: str
    category: str
    text: str
    expected_status: str = "ok"
    expected_capability: str = ""


@dataclass
class SampleSet:
    samples: list[EvalSample] = field(default_factory=list)

    def add(self, sample: EvalSample) -> None:
        if sample.category not in SAMPLE_CATEGORIES:
            raise ValueError(f"未知样本类别：{sample.category}")
        self.samples.append(sample)

    def distribution(self) -> dict[str, int]:
        counts = dict.fromkeys(SAMPLE_CATEGORIES, 0)
        for sample in self.samples:
            counts[sample.category] += 1
        return counts

    def validate(self) -> list[str]:
        issues: list[str] = []
        counts = self.distribution()
        for category, count in counts.items():
            if count < MIN_PER_CATEGORY:
                issues.append(f"{category} 样本 {count} < {MIN_PER_CATEGORY}")
        if len(self.samples) < TOTAL_MIN:
            issues.append(f"样本总数 {len(self.samples)} < {TOTAL_MIN}")
        return issues

    def is_valid(self) -> bool:
        return not self.validate()


def build_default_samples(per_category: int = MIN_PER_CATEGORY) -> SampleSet:
    sample_set = SampleSet()
    for category in SAMPLE_CATEGORIES:
        for index in range(per_category):
            sample_set.add(EvalSample(
                sample_id=f"{category}-{index}",
                category=category,
                text=f"{category} 示例 {index}",
            ))
    return sample_set
