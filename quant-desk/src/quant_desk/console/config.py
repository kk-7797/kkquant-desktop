"""控制面安全配置与启动校验（REQ-AGT-02）。

缺省 ``127.0.0.1``（回环）；若非回环却未配置访问令牌，启动必须被拒绝并给出
具体配置项。控制面数据（目录/审计）默认落在 ``~/.quant-desk/agent_console/``。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["LOOPBACK_HOSTS", "ConsoleSecurityError", "ConsoleConfig"]

LOOPBACK_HOSTS: frozenset[str] = frozenset({
    "127.0.0.1", "::1", "localhost", "0:0:0:0:0:0:0:1",
})


class ConsoleSecurityError(RuntimeError):
    """控制面启动安全校验失败。"""


def _env(key: str, default: str) -> str:
    return os.environ.get(key, default).strip() or default


def _default_dir() -> Path:
    return Path(_env("QD_AGENT_CONSOLE_DIR", str(Path.home() / ".quant-desk" / "agent_console")))


@dataclass
class ConsoleConfig:
    host: str = field(default_factory=lambda: _env("QD_AGENT_CONSOLE_HOST", "127.0.0.1"))
    port: int = 18789
    token: str = field(default_factory=lambda: _env("QD_AGENT_CONSOLE_TOKEN", ""))
    allowed_origins: tuple[str, ...] = field(default_factory=tuple)
    base_dir: Path = field(default_factory=_default_dir)
    require_token_for_non_loopback: bool = True

    @classmethod
    def from_env(cls) -> ConsoleConfig:
        origins = tuple(
            s.strip() for s in _env("QD_AGENT_CONSOLE_ORIGINS", "").split(",") if s.strip()
        )
        return cls(allowed_origins=origins)

    @property
    def is_loopback(self) -> bool:
        return self.host in LOOPBACK_HOSTS

    @property
    def catalog_path(self) -> Path:
        return self.base_dir / "catalog.json"

    @property
    def audit_db_path(self) -> Path:
        return self.base_dir / "audit.sqlite3"

    def validate(self) -> None:
        """启动前安全校验；不满足条件即抛错，附带具体配置项。"""
        if self.is_loopback:
            return
        if self.require_token_for_non_loopback and not self.token:
            raise ConsoleSecurityError(
                "控制面绑定非回环地址但未配置访问令牌，拒绝启动。"
                "请设置 QD_AGENT_CONSOLE_TOKEN，或改回 QD_AGENT_CONSOLE_HOST=127.0.0.1。"
            )
        if not self.allowed_origins:
            raise ConsoleSecurityError(
                "控制面绑定非回环地址但未配置来源白名单，拒绝启动。"
                "请设置 QD_AGENT_CONSOLE_ORIGINS（逗号分隔），或改回 127.0.0.1。"
            )
