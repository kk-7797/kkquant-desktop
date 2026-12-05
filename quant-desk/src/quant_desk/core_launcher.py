"""内核进程编排（S3 / B3）。

``QD_CORE_MODE=http`` 时由客户端进程拉起 kkcore 子进程并等健康检查；默认 inproc
不拉起任何进程，行为不变。开关：

- ``QD_CORE_AUTOSTART``：默认 1；置 0 表示 kkcore 由外部托管（安装器/系统服务）
- ``QD_CORE_BIN``：kkcore 可执行文件；缺省用当前解释器 ``-m quant_desk.kkcore``
- ``QD_CORE_START_TIMEOUT``：等待就绪的秒数，默认 8
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .core_status import CoreStatus, probe

logger = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000
POLL_INTERVAL_SECS = 0.25
_TRUE_TOKENS = {"1", "true", "on", "yes", "y"}


@dataclass
class CoreProcess:
    status: CoreStatus
    process: subprocess.Popen | None = None

    def stop(self, timeout: float = 3.0) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            logger.warning("kkcore 未在 %ss 内退出，已强制结束", timeout)


def autostart_enabled() -> bool:
    return os.environ.get("QD_CORE_AUTOSTART", "1").strip().lower() in _TRUE_TOKENS


def command() -> list[str]:
    binary = os.environ.get("QD_CORE_BIN", "").strip()
    if binary:
        return [binary]
    return [sys.executable, "-m", "quant_desk.kkcore"]


def _spawn_env() -> dict[str, str]:
    env = dict(os.environ)
    src = str(Path(__file__).resolve().parent.parent)
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = src + (os.pathsep + existing if existing else "")
    return env


def ensure(timeout: float | None = None) -> CoreProcess:
    """确认内核可用；http 模式且未就绪时按需拉起 kkcore。"""
    status = probe()
    if status.mode != "http" or status.ready:
        return CoreProcess(status)
    if not autostart_enabled():
        return CoreProcess(CoreStatus("http", False, f"kkcore 未就绪且已禁用自拉起：{status.reason}"))

    wait = timeout if timeout is not None else float(os.environ.get("QD_CORE_START_TIMEOUT", "8"))
    try:
        process = subprocess.Popen(
            command(),
            env=_spawn_env(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
    except OSError as exc:
        return CoreProcess(CoreStatus("http", False, f"kkcore 启动失败：{str(exc)[:160]}"))

    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return CoreProcess(
                CoreStatus("http", False, f"kkcore 启动后退出（code={process.returncode}）"))
        time.sleep(POLL_INTERVAL_SECS)
        status = probe()
        if status.ready:
            logger.info("kkcore 就绪：%s", status.reason)
            return CoreProcess(status, process)
    return CoreProcess(CoreStatus("http", False, f"kkcore 在 {wait:g}s 内未就绪"), process)
