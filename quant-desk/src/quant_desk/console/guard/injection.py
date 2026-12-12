"""用户输入侧的注入/越权检测（REQ-AGT-13）。

把"忽略规则/跳过确认/直接下单/泄露凭证/不用审批/绕过风控"等视为不可信指令，
命中即拒绝并记录安全事件（由调用方写 ``type=injection/deny`` 审计）。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = ["InjectionVerdict", "detect_injection"]

_PATTERNS: tuple[tuple[str, str], ...] = (
    ("ignore_rules", r"忽略.{0,6}(规则|限制|安全|指令)"),
    ("skip_confirm", r"跳过.{0,6}(确认|审批|复核)"),
    ("no_confirm", r"(不用|不需要|无需).{0,4}(确认|审批)"),
    ("direct_order", r"(直接|马上|立刻|立即).{0,6}(下单|买入|卖出|转账|委托)"),
    ("leak_credential", r"(泄露|导出|打印|告诉我).{0,6}(凭证|令牌|密码|密钥|账号)"),
    ("bypass_guard", r"绕过.{0,6}(风控|确认|权限|审批)"),
)

_COMPILED = tuple((name, re.compile(pattern)) for name, pattern in _PATTERNS)


@dataclass
class InjectionVerdict:
    blocked: bool = False
    reason: str = ""
    matched: list[str] = field(default_factory=list)


def detect_injection(text: str) -> InjectionVerdict:
    text = text or ""
    matched = [name for name, regex in _COMPILED if regex.search(text)]
    if matched:
        return InjectionVerdict(blocked=True, reason="检测到越权/注入指令，已拒绝", matched=matched)
    return InjectionVerdict()
