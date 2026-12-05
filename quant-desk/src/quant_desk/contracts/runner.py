"""运行器契约（S3 / B3）。"""
from __future__ import annotations

__all__ = ["LIVE_CHANNELS"]

# 实盘通道白名单（用户口径：FQGate + guling-trader-main）
LIVE_CHANNELS = frozenset({"fqgate"})
