"""指令级幂等键与结果不可知处理（REQ-AGT-13）。"""

from __future__ import annotations

from .manager import IdempotencyManager, IdempotencyRecord

__all__ = ["IdempotencyManager", "IdempotencyRecord"]
