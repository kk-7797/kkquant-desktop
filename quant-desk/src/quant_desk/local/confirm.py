"""确认动作的二次校验：PIN + 一次性 nonce（W2-3）。

为什么放在服务端，而不是"前端弹个框"：

1. 下单 / 改量是不可逆动作，一次点击即生效等于没有授权边界；
2. nonce 必须由服务端签发、服务端消费——前端自己生成的 nonce 等于没有校验；
3. **先消费 nonce，再验 PIN**：PIN 输错也把这次凭据作废，避免同一个 60 秒窗口内被穷举。

PIN 只存 PBKDF2 派生值 + 随机盐，不存明文；文件权限交给运行账号（本机单用户）。
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

NONCE_TTL_SECS = 60
PIN_LENGTH = 6
MAX_FAILED_ATTEMPTS = 5
LOCK_SECS = 60
PBKDF2_ITERATIONS = 120_000

_PIN_RE = re.compile(rf"^\d{{{PIN_LENGTH}}}$")


@dataclass
class ConfirmError(Exception):
    """带原因码的校验失败：前端按 code 给出不同提示，不靠猜 message。"""

    code: str
    message: str
    status: int = 409

    def __str__(self) -> str:  # pragma: no cover - 仅用于日志可读
        return f"{self.code}: {self.message}"

    def to_detail(self) -> dict[str, str]:
        return {"code": self.code, "message": self.message}


class ConfirmGuard:
    """PIN 校验 + 一次性 nonce 签发。

    ``clock`` 可注入，测试里用假时钟验证 60 秒过期，不用真的 sleep。
    """

    def __init__(
        self,
        data_dir: Path,
        *,
        ttl_secs: int = NONCE_TTL_SECS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.ttl_secs = ttl_secs
        self._clock = clock
        self._path = self.data_dir / "confirm.json"
        # nonce -> (过期时刻, 是否已消费)
        self._nonces: dict[str, tuple[float, bool]] = {}
        self._record = self._load()

    # --- 持久化 ---------------------------------------------------------

    def _load(self) -> dict[str, Any]:
        if not self._path.exists():
            return {}
        try:
            return json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # 读坏就当没设置：宁可让用户重设 PIN，也不能拿半截文件放行
            return {}

    def _save(self, record: dict[str, Any]) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self._path)
        self._record = record

    # --- PIN ------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        locked_until = float(self._record.get("locked_until") or 0)
        return {
            "pin_set": bool(self._record.get("pin_hash")),
            "updated_at": self._record.get("updated_at"),
            "failed_attempts": int(self._record.get("failed_attempts") or 0),
            "locked": locked_until > self._clock(),
            "lock_remaining_secs": max(0, int(locked_until - self._clock()))
            if locked_until > self._clock()
            else 0,
            "nonce_ttl_secs": self.ttl_secs,
        }

    def set_pin(self, pin: str) -> dict[str, Any]:
        """设置或重置 PIN。设置本身不校验旧 PIN：本机单用户 + 已要求本地 token。"""
        if not _PIN_RE.match(pin or ""):
            raise ConfirmError(
                "pin_format", f"PIN 必须是 {PIN_LENGTH} 位数字", status=422
            )
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac(
            "sha256", pin.encode("utf-8"), salt, PBKDF2_ITERATIONS
        )
        self._save(
            {
                "pin_hash": digest.hex(),
                "salt": salt.hex(),
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "failed_attempts": 0,
                "locked_until": 0,
            }
        )
        return self.state()

    def verify_pin(self, pin: str | None) -> None:
        if not self._record.get("pin_hash"):
            raise ConfirmError(
                "pin_not_set", "尚未设置确认 PIN，请先设置", status=409
            )
        locked_until = float(self._record.get("locked_until") or 0)
        if locked_until > self._clock():
            raise ConfirmError(
                "pin_locked",
                f"PIN 连续错误过多，请 {int(locked_until - self._clock())} 秒后再试",
                status=429,
            )
        salt = bytes.fromhex(self._record.get("salt") or "")
        expected = bytes.fromhex(self._record["pin_hash"])
        actual = hashlib.pbkdf2_hmac(
            "sha256", (pin or "").encode("utf-8"), salt, PBKDF2_ITERATIONS
        )
        if not hmac.compare_digest(actual, expected):
            failures = int(self._record.get("failed_attempts") or 0) + 1
            record = dict(self._record)
            record["failed_attempts"] = failures
            if failures >= MAX_FAILED_ATTEMPTS:
                record["locked_until"] = self._clock() + LOCK_SECS
            self._save(record)
            remaining = max(0, MAX_FAILED_ATTEMPTS - failures)
            raise ConfirmError(
                "pin_wrong",
                f"PIN 不正确，还可尝试 {remaining} 次" if remaining else "PIN 连续错误过多，已临时锁定",
                status=403,
            )
        # 成功即清零失败计数，避免"用对一次仍然锁着"
        if self._record.get("failed_attempts") or self._record.get("locked_until"):
            record = dict(self._record)
            record["failed_attempts"] = 0
            record["locked_until"] = 0
            self._save(record)

    # --- nonce ----------------------------------------------------------

    def issue_nonce(self) -> dict[str, Any]:
        self._prune()
        nonce = secrets.token_urlsafe(24)
        self._nonces[nonce] = (self._clock() + self.ttl_secs, False)
        return {"nonce": nonce, "expires_in": self.ttl_secs}

    # 过期条目多留 5 分钟：这样才能把"超时"和"从没签发过"分开报给用户
    _REAP_GRACE_SECS = 300

    def _prune(self) -> None:
        now = self._clock()
        for key in [
            k for k, (exp, _) in self._nonces.items() if exp <= now - self._REAP_GRACE_SECS
        ]:
            del self._nonces[key]

    def consume_nonce(self, nonce: str | None) -> None:
        if not nonce:
            raise ConfirmError("nonce_missing", "缺少一次性校验凭据，请重新确认", status=400)
        entry = self._nonces.get(nonce)
        if entry is None:
            raise ConfirmError(
                "nonce_unknown", "校验凭据无效，请重新发起确认", status=409
            )
        expires_at, consumed = entry
        if consumed:
            raise ConfirmError(
                "nonce_reused", "该确认凭据已使用过，不能重复提交", status=409
            )
        if expires_at <= self._clock():
            raise ConfirmError(
                "nonce_expired", "确认凭据已超时（60 秒），请重新确认", status=409
            )
        self._nonces[nonce] = (expires_at, True)

    def verify(self, nonce: str | None, pin: str | None) -> None:
        """一次确认 = 消费 nonce + 校验 PIN，顺序不可颠倒。"""
        self.consume_nonce(nonce)
        self.verify_pin(pin)
