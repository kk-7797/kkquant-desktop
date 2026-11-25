"""日志脱敏（P8 非功能项）：账户号留后四位、金额只给量级、密钥一律不出。

设计约束（7.2 日志与审计）：账户号掩码保留后四位、金额脱敏。
这层只做"日志里的字符串"，不改业务数据、不改审计落库的原始归属 id：
审计要能定位到人（PERSON:<id>），而账号/资金属于账户隐私，不该进日志文件。
"""
from __future__ import annotations

import re

_ACCOUNT_STRIP = re.compile(r"[^0-9A-Za-z]")


def mask_account(value: object, keep: int = 4) -> str:
    """账户号掩码：保留后四位，其余用 ``****`` 覆盖。

    ``keep`` 只影响"留下几位"，星号数量固定，避免从日志反推账号长度。
    空值返回 ``—``，避免日志里出现 ``None`` 那种无意义字符串。
    """
    raw = str(value or "").strip()
    if not raw:
        return "—"
    cleaned = _ACCOUNT_STRIP.sub("", raw)
    if len(cleaned) <= keep:
        return "****"
    return f"****{cleaned[-keep:]}"


def mask_amount(value: object) -> str:
    """金额脱敏：只给量级，不给具体数字（日志/审计展示用）。

    精确金额留在业务表与对账里；日志一旦落盘就会被收集、复制、贴进工单，
    没有脱敏的余额/成交额等于把账户资产写进文本文件。
    """
    try:
        amount = abs(float(value))
    except (TypeError, ValueError):
        return "**"
    if amount == 0:
        return "0"
    if amount >= 1e8:
        return "亿元级"
    if amount >= 1e6:
        return "百万元级"
    if amount >= 1e4:
        return "万元级"
    return "小额"


def mask_secret(value: object, keep: int = 4) -> str:
    """密钥/令牌：只留尾 4 位用于核对是哪一把，其余全部抹掉。"""
    raw = str(value or "")
    if not raw:
        return "—"
    if len(raw) <= keep + 2:
        # 太短的令牌保留后四位等于暴露大半，整串抹掉
        return "****"
    return f"****{raw[-keep:]}"


def redact_mapping(data: dict, *, account_keys=("account_no", "account", "账号"),
                   amount_keys=("cash", "balance", "amount", "资金", "余额"),
                   secret_keys=("token", "api_key", "apikey", "secret", "password")) -> dict:
    """给日志上下文用的字典脱敏：按 key 名判断，不做全字段模糊匹配。"""
    out: dict = {}
    for key, value in data.items():
        lowered = str(key).lower()
        if any(token in lowered for token in (k.lower() for k in account_keys)):
            out[key] = mask_account(value)
        elif any(token in lowered for token in (k.lower() for k in amount_keys)):
            out[key] = mask_amount(value)
        elif any(token in lowered for token in (k.lower() for k in secret_keys)):
            out[key] = mask_secret(value)
        else:
            out[key] = value
    return out
