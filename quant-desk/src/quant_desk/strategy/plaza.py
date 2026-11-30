"""策略广场（方案 4.5.3）。

共享策略代码，不共享收益信号：
- 官方模板：内置策略（双均线/RSI/布林带/MACD）
- 社区策略：用户公开发布的策略
- 导入即复制：导入广场策略到"我的策略"，与原作者解耦
- 禁止收益排行与一键跟单
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

__all__ = ["PlazaService", "PlazaStrategy"]


class PlazaStrategy:
    """广场策略条目。"""

    def __init__(self, id: str, name: str, description: str, code: str,
                 author: str, tags: list[str], source: str,
                 created_at: str, downloads: int = 0,
                 explanation: str = "",
                 data_requirements: dict[str, Any] | None = None):
        self.id = id
        self.name = name
        self.description = description
        self.code = code
        self.author = author
        self.tags = tags
        self.source = source            # official / community
        self.created_at = created_at
        self.downloads = downloads
        self.explanation = explanation
        self.data_requirements = data_requirements

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "name": self.name, "description": self.description,
            "code": self.code, "author": self.author, "tags": self.tags,
            "source": self.source, "created_at": self.created_at,
            "downloads": self.downloads, "explanation": self.explanation,
            "dataRequirements": self.data_requirements,
        }


_SCHEMA = """
CREATE TABLE IF NOT EXISTS plaza_strategy (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    description   TEXT,
    code          TEXT NOT NULL,
    author        TEXT NOT NULL,
    tags_json     TEXT,
    source        TEXT NOT NULL,
    explanation   TEXT,
    data_requirements_json TEXT,
    downloads     INTEGER DEFAULT 0,
    created_at    TEXT NOT NULL
);
"""


def _load_manifest(value: Any) -> dict[str, Any] | None:
    if not value:
        return None
    try:
        parsed = json.loads(str(value))
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


class PlazaService:
    """策略广场服务。

    官方策略从 templates 生成，社区策略存 sqlite。
    不存收益数据，不做排名。
    """

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        # 老库只建过无 data_requirements_json 的表：补列，不改已有行
        cols = {str(r[1]) for r in
                self._conn.execute("PRAGMA table_info(plaza_strategy)")}
        if "data_requirements_json" not in cols:
            self._conn.execute(
                "ALTER TABLE plaza_strategy ADD COLUMN data_requirements_json TEXT")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def list(self, *, source: str | None = None,
             tag: str | None = None) -> list[PlazaStrategy]:
        """列出广场策略。不返回收益排名。"""
        from ..strategy.templates import TEMPLATES

        items: list[PlazaStrategy] = []

        # 官方策略：从模板生成
        if source in (None, "official"):
            for name, meta in TEMPLATES.items():
                code, expl = _generate_template_code(name)
                items.append(PlazaStrategy(
                    id=f"official-{name}", name=meta.label,
                    description=meta.description, code=code,
                    author="official", tags=list(meta.params.keys()),
                    source="official",
                    created_at="2026-01-01T00:00:00",
                    explanation=expl))

        # 社区策略
        if source in (None, "community"):
            sql = "SELECT * FROM plaza_strategy WHERE 1=1"
            params: list[Any] = []
            rows = self._conn.execute(
                sql + " ORDER BY created_at DESC", params).fetchall()
            for r in rows:
                ps = PlazaStrategy(
                    id=r["id"], name=r["name"],
                    description=r["description"] or "", code=r["code"],
                    author=r["author"],
                    tags=json.loads(r["tags_json"] or "[]"),
                    source=r["source"], explanation=r["explanation"] or "",
                    created_at=r["created_at"], downloads=r["downloads"],
                    data_requirements=_load_manifest(
                        r["data_requirements_json"]))
                if tag and tag not in ps.tags:
                    continue
                items.append(ps)

        return items

    def get(self, plaza_id: str) -> PlazaStrategy | None:
        if plaza_id.startswith("official-"):
            name = plaza_id[len("official-"):]
            from ..strategy.templates import TEMPLATES
            if name in TEMPLATES:
                meta = TEMPLATES[name]
                code, expl = _generate_template_code(name)
                return PlazaStrategy(
                    id=plaza_id, name=meta.label,
                    description=meta.description, code=code,
                    author="official", tags=list(meta.params.keys()),
                    source="official", created_at="2026-01-01T00:00:00",
                    explanation=expl)
            return None

        row = self._conn.execute(
            "SELECT * FROM plaza_strategy WHERE id=?", (plaza_id,)).fetchone()
        if row is None:
            return None
        return PlazaStrategy(
            id=row["id"], name=row["name"],
            description=row["description"] or "", code=row["code"],
            author=row["author"], tags=json.loads(row["tags_json"] or "[]"),
            source=row["source"], explanation=row["explanation"] or "",
            created_at=row["created_at"], downloads=row["downloads"],
            data_requirements=_load_manifest(row["data_requirements_json"]))

    def publish(self, name: str, description: str, code: str,
                author: str, tags: list[str], explanation: str,
                data_requirements: dict[str, Any] | None = None) -> PlazaStrategy:
        """用户发布策略到广场；数据契约随代码一起存档。"""
        pid = f"plaza-{uuid.uuid4().hex[:12]}"
        now = datetime.now().isoformat(timespec="seconds")
        self._conn.execute(
            "INSERT INTO plaza_strategy "
            "(id,name,description,code,author,tags_json,source,explanation,"
            "data_requirements_json,downloads,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,0,?)",
            (pid, name, description, code, author,
             json.dumps(tags, ensure_ascii=False), "community",
             explanation,
             json.dumps(data_requirements, ensure_ascii=False)
             if data_requirements else None,
             now))
        self._conn.commit()
        return self.get(pid)  # type: ignore[return-value]

    def increment_download(self, plaza_id: str) -> None:
        """下载量 +1。"""
        if not plaza_id.startswith("official-"):
            self._conn.execute(
                "UPDATE plaza_strategy SET downloads=downloads+1 WHERE id=?",
                (plaza_id,))
            self._conn.commit()


def _generate_template_code(name: str) -> tuple[str, str]:
    from ..strategy.templates import generate_from_template
    return generate_from_template(name)
