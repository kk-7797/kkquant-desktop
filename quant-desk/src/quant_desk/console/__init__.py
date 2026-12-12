"""Agent 控制面（Console）：自然语言/语音操作量化系统的装配单元。

本包在 ``quant-desk`` 进程内以独立 ``APIRouter`` 挂载，**不改动**既有下单/行情链路
（REQ-AGT-01）。缺省仅回环；非回环启动必须提供访问令牌（REQ-AGT-02）。

模块：
- ``config`` 控制面安全配置与启动校验；
- ``auth``/``scope`` 身份解析与最小 scope 校验；
- ``audit``/``masking`` 审计 13 要素与脱敏；
- ``app`` FastAPI 路由装配（``install_console``）。
"""

from __future__ import annotations

from .auth import Identity, IdentityResolver, ScopeRequired, TokenRequired
from .config import ConsoleConfig, ConsoleSecurityError
from .scope import parse_scopes, scope_covers

__all__ = [
    "ConsoleConfig",
    "ConsoleSecurityError",
    "Identity",
    "IdentityResolver",
    "ScopeRequired",
    "TokenRequired",
    "parse_scopes",
    "scope_covers",
]
