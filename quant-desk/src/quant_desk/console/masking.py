"""审计脱敏（REQ-AGT-35）：日志/审计不得落凭证与完整账户号原文。"""
from __future__ import annotations

import re
from typing import Any

__all__ = ["SENSITIVE_KEYS", "mask_value", "mask_args", "mask_text"]

SENSITIVE_KEYS: frozenset[str] = frozenset({
    "token", "access_token", "refresh_token", "password", "passwd", "secret",
    "api_key", "apikey", "authorization", "pin", "account_no", "account_number",
    "card_no", "credential", "private_key",
})

_BEARER_RE = re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+")
_LONG_DIGITS_RE = re.compile(r"\b\d{8,}\b")

_MASKED = "***"


def mask_value(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    if value.isdigit() and len(value) >= 6:
        return value[:2] + "*" * (len(value) - 4) + value[-2:]
    return _MASKED


def mask_args(args: Any) -> Any:
    """递归脱敏参数字典/列表。"""
    if isinstance(args, dict):
        out: dict[str, Any] = {}
        for key, value in args.items():
            if str(key).lower() in SENSITIVE_KEYS:
                out[key] = _MASKED
            else:
                out[key] = mask_args(value)
        return out
    if isinstance(args, list):
        return [mask_args(item) for item in args]
    return args


def mask_text(text: str) -> str:
    """对自由文本中的令牌与长数字串脱敏。"""
    if not text:
        return ""
    masked = _BEARER_RE.sub("Bearer ***", text)
    return _LONG_DIGITS_RE.sub(lambda m: m.group(0)[:2] + "*" * (len(m.group(0)) - 4)
                               + m.group(0)[-2:], masked)
