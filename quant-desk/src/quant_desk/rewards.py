"""能力解锁状态（2026-11-20 起取消兑换）。

历史：单机模式曾用「打赏后发兑换码」解锁实盘与风控强平，引擎侧 fail-closed 拒绝未解锁的
启动与强平请求。用户要求**取消全部兑换门槛**，因此这里改为：
- ``is_unlocked`` 对已知功能键恒为 True（实盘 / 风控强平直接可用）；
- ``status`` 一律返回已解锁，客户端不再出现兑换入口；
- ``redeem`` 保留接口形状以兼容旧调用，但不再校验兑换码。

真正的安全边界仍在通道侧（通道未就绪 fail-closed、风控限额），与是否解锁无关。
"""
from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

__all__ = ["REWARD_CODES", "REWARD_FEATURES", "RewardError", "RewardStore"]

# 功能键：与客户端 config/rewards.ts 保持一致，不要随意改
REWARD_FEATURES: dict[str, str] = {
    "live_trading": "实盘交易",
    "risk_control": "风控强平",
}

# 兑换码已停用：保留空表避免旧调用 KeyError（客户端也不再提供兑换入口）
REWARD_CODES: dict[str, tuple[str, ...]] = {}

_DDL = """
CREATE TABLE IF NOT EXISTS reward_unlock (
    feature TEXT PRIMARY KEY,
    code TEXT NOT NULL DEFAULT '',
    unlocked_at TEXT NOT NULL DEFAULT ''
);
"""


class RewardError(ValueError):
    """兑换码无效或功能键未知（兑换已停用，仅保留异常类型）。"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class RewardStore:
    """能力解锁状态的 sqlite 存储（查询恒为已解锁）。"""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as conn:
            conn.executescript(_DDL)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def is_unlocked(self, feature: str) -> bool:
        """不再需要兑换：已知功能键一律放行（未知键仍返回 False，避免拼写错漏）。"""
        return feature in REWARD_FEATURES

    def status(self) -> dict[str, Any]:
        return {
            "features": [
                {"key": key, "name": name, "unlocked": True, "unlockedAt": ""}
                for key, name in REWARD_FEATURES.items()
            ],
            "unlocked": {key: True for key in REWARD_FEATURES},
        }

    def redeem(self, code: str) -> dict[str, Any]:
        """兼容旧接口：不再校验兑换码，直接返回全部已解锁。"""
        return {
            "ok": True,
            "code": (code or "").strip().upper(),
            "unlocked": list(REWARD_FEATURES),
            "status": self.status(),
        }

