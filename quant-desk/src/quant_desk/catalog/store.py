"""目录版本化存储、发布与一键回退（REQ-AGT-09）。

存储为本地 JSON 文件（``~/.quant-desk/agent_console/catalog.json`` 默认），
结构为版本数组；每次发布/回退都追加一条新版本，永不原地篡改历史。

发布规则：新增写能力 / 风险上调 / scope 扩大 / 写 schema 变更必须携带审批单号，
未审批不生效；回退视为治理动作，自动记录 ``approval_id=rollback:<version>``。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .models import CapabilityEntry
from .versioning import Change, diff_entries, requires_approval

__all__ = ["ApprovalRequired", "CatalogVersion", "CatalogStore"]


class ApprovalRequired(PermissionError):
    """目录变更需要审批单号但未提供。"""


@dataclass
class CatalogVersion:
    version: int
    entries: list[dict[str, Any]] = field(default_factory=list)
    approval_id: str | None = None
    note: str = ""
    created_at: str = ""
    changes: list[dict[str, Any]] = field(default_factory=list)

    def capability_entries(self) -> list[CapabilityEntry]:
        return [CapabilityEntry.from_dict(e) for e in self.entries]

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "entries": self.entries,
            "approval_id": self.approval_id,
            "note": self.note,
            "created_at": self.created_at,
            "changes": self.changes,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CatalogVersion:
        return cls(**{k: data[k] for k in data if k in cls.__dataclass_fields__})


class CatalogStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    # ------------------------------------------------------------------
    # 读写
    # ------------------------------------------------------------------
    def _load(self) -> list[CatalogVersion]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return [CatalogVersion.from_dict(v) for v in raw]

    def _save(self, versions: list[CatalogVersion]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [v.to_dict() for v in versions]
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def history(self) -> list[CatalogVersion]:
        return self._load()

    def current(self) -> CatalogVersion | None:
        versions = self._load()
        return versions[-1] if versions else None

    # ------------------------------------------------------------------
    # 发布 / 回退
    # ------------------------------------------------------------------
    def publish(self, entries: list[CapabilityEntry], approval_id: str | None = None,
                note: str = "") -> CatalogVersion:
        versions = self._load()
        old = versions[-1].capability_entries() if versions else []
        changes = diff_entries(old, entries)
        if requires_approval(changes) and not approval_id:
            blocking = [c.capability_id for c in changes if c.requires_approval]
            raise ApprovalRequired(f"目录变更需审批单号，涉及：{blocking}")
        return self._append(versions, entries, approval_id, note, changes)

    def rollback(self, target_version: int, note: str = "") -> CatalogVersion:
        versions = self._load()
        target = next((v for v in versions if v.version == target_version), None)
        if target is None:
            raise FileNotFoundError(f"目录版本不存在：{target_version}")
        entries = target.capability_entries()
        old = versions[-1].capability_entries() if versions else []
        changes = diff_entries(old, entries)
        return self._append(versions, entries, f"rollback:{target_version}", note, changes)

    def _append(self, versions: list[CatalogVersion], entries: list[CapabilityEntry],
                approval_id: str | None, note: str, changes: list[Change]) -> CatalogVersion:
        next_no = (versions[-1].version + 1) if versions else 1
        record = CatalogVersion(
            version=next_no,
            entries=[e.to_dict() for e in entries],
            approval_id=approval_id,
            note=note,
            created_at=datetime.now(UTC).isoformat(),
            changes=[{"kind": c.kind, "capability_id": c.capability_id,
                      "requires_approval": c.requires_approval, "detail": c.detail}
                     for c in changes],
        )
        versions.append(record)
        self._save(versions)
        return record
