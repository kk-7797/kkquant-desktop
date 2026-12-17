"""相位 0 · 导出数据能力矩阵盘点（Phase 1 provider 契约的输入）。

从真实定义 quant_desk.data.catalog.CAPABILITIES 与 registry.PROVIDERS 导出，
不手写、不臆测。输出结构化 JSON，供 Phase 1 设计"哪些能力需要多源契约"时引用。

用法（在 quant-desk 目录）：
    .venv/Scripts/python.exe scripts/export_capability_matrix.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from quant_desk.data.catalog import CAPABILITIES  # noqa: E402
from quant_desk.data.registry import PROVIDERS  # noqa: E402


def _sources(cap_id: str, field: str) -> list[str]:
    return [p.id for p in PROVIDERS if cap_id in getattr(p, field)]


def build_matrix() -> dict:
    rows = []
    for cap in CAPABILITIES:
        actual = _sources(cap.id, "capabilities")
        planned = _sources(cap.id, "planned")
        if not actual and not planned:
            tier = "gap"            # 无来源：显式缺口
        elif len(actual) >= 2:
            tier = "multi_source"   # 已可切源
        elif actual:
            tier = "single_source"  # 单点依赖：Phase 1 契约重点
        else:
            tier = "planned_only"
        rows.append({
            "id": cap.id,
            "label": cap.label,
            "phase": cap.phase,
            "frequency": cap.frequency,
            "adjust_supported": list(cap.adjust_supported),
            "actual_sources": actual,
            "planned_sources": planned,
            "tier": tier,
        })
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["tier"]] = counts.get(row["tier"], 0) + 1
    return {
        "total": len(rows),
        "tier_counts": counts,
        "rows": rows,
        "phase1_focus": [r["id"] for r in rows if r["tier"] == "single_source"],
    }


def main() -> None:
    data = build_matrix()
    out = ROOT / "scripts" / "baselines" / "capability_matrix.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"能力总数: {data['total']}")
    print(f"分层统计: {data['tier_counts']}")
    print(f"Phase 1 单点依赖能力({len(data['phase1_focus'])}): {', '.join(data['phase1_focus'])}")
    print(f"written: {out}")


if __name__ == "__main__":
    main()
