"""最小权限 scope 判定（REQ-AGT-04）。

四档 scope 由低到高：``read < reversible_write < irreversible_write < capital``；
高等级自动覆盖低等级。调用上游前必须先判定，越权一律 fail-closed。
"""
from __future__ import annotations

__all__ = ["SCOPES", "SCOPE_RANK", "normalize_scope", "parse_scopes", "scope_covers"]

SCOPES: tuple[str, ...] = ("read", "reversible_write", "irreversible_write", "capital")
SCOPE_RANK: dict[str, int] = {name: index for index, name in enumerate(SCOPES)}


def normalize_scope(value: str | None) -> str | None:
    text = (value or "").strip().lower()
    return text if text in SCOPE_RANK else None


def parse_scopes(raw: str | None) -> frozenset[str]:
    """把 ``"read,capital"`` 解析为合法 scope 集合（忽略非法项）。"""
    if not raw:
        return frozenset({"read"})
    out = {normalize_scope(part) for part in raw.split(",")}
    return frozenset(s for s in out if s)


def scope_covers(held: frozenset[str], required: str) -> bool:
    """``held`` 是否覆盖 ``required``（高等级覆盖低等级）。"""
    need = normalize_scope(required)
    if need is None:
        return False
    need_rank = SCOPE_RANK[need]
    return any(SCOPE_RANK.get(s, -1) >= need_rank for s in held)
