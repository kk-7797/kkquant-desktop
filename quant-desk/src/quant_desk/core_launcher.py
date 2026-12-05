"""内核进程编排（S3 / B3）。

``QD_CORE_MODE=http`` 时由客户端进程拉起 kkcore 子进程并等健康检查；默认 inproc
不拉起任何进程，行为不变。开关：

- ``QD_CORE_AUTOSTART``：默认 1；置 0 表示 kkcore 由外部托管（安装器/系统服务）
- ``QD_CORE_BIN``：kkcore 可执行文件；缺省用当前解释器 ``-m quant_desk.kkcore``
- ``QD_CORE_PKG``：内核发行包描述文件；二进制缺失时据此后台下载（首次启动）
- ``QD_CORE_START_TIMEOUT``：等待就绪的秒数，默认 8
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from .core_package import install, installed_version, load_descriptor
from .core_status import CoreStatus, probe

logger = logging.getLogger(__name__)

CREATE_NO_WINDOW = 0x08000000
POLL_INTERVAL_SECS = 0.25
_TRUE_TOKENS = {"1", "true", "on", "yes", "y"}
# 下载完成后拉起内核要额外留时间：解压刚结束、杀软还在扫，8s 往往不够
INSTALL_START_TIMEOUT = 30.0


@dataclass
class CoreProcess:
    status: CoreStatus
    process: subprocess.Popen | None = None
    installing: bool = False

    def stop(self, timeout: float = 3.0) -> None:
        if self.process is None or self.process.poll() is not None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.process.kill()
            logger.warning("kkcore 未在 %ss 内退出，已强制结束", timeout)


_install_holder: CoreProcess | None = None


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


def _spawn() -> subprocess.Popen:
    return subprocess.Popen(
        command(),
        env=_spawn_env(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW if os.name == "nt" else 0,
    )


def _wait_ready(process: subprocess.Popen, wait: float, status: CoreStatus) -> CoreProcess:
    """轮询健康检查直到就绪/退出/超时；status 原地更新，调用方共享同一对象。"""
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if process.poll() is not None:
            status.ready = False
            status.reason = f"kkcore 启动后退出（code={process.returncode}）"
            return CoreProcess(status, process)
        time.sleep(POLL_INTERVAL_SECS)
        probed = probe()
        if probed.ready:
            logger.info("kkcore 就绪：%s", probed.reason)
            status.ready = True
            status.reason = probed.reason
            return CoreProcess(status, process)
    status.ready = False
    status.reason = f"kkcore 在 {wait:g}s 内未就绪"
    return CoreProcess(status, process)


def _install(package, binary: Path, wait: float) -> CoreProcess:
    """首次启动：后台下载内核包，完成后顺手拉起并回报状态。"""
    global _install_holder
    if _install_holder is not None and _install_holder.installing:
        return _install_holder

    holder = CoreProcess(
        status=CoreStatus("http", False, f"内核首次安装：准备下载 {package.version}…"),
        installing=True,
    )
    _install_holder = holder

    def _progress(percent: int | None, note: str) -> None:
        suffix = f"（{percent}%）" if percent is not None else ""
        holder.status.reason = f"内核首次安装：{note}{suffix}"

    def _worker() -> None:
        try:
            install(package, binary, progress=_progress)
        except Exception as exc:  # noqa: BLE001 - 下载失败只降级，不能拖垮引擎
            logger.warning("内核下载失败：%s", exc)
            holder.status.reason = f"内核下载失败：{str(exc)[:160]}"
            holder.installing = False
            return
        holder.status.reason = "内核安装完成，正在启动…"
        try:
            process = _spawn()
        except OSError as exc:
            holder.status.reason = f"kkcore 启动失败：{str(exc)[:160]}"
            holder.installing = False
            return
        holder.process = process
        _wait_ready(process, max(wait, INSTALL_START_TIMEOUT), holder.status)
        holder.installing = False

    threading.Thread(target=_worker, name="kkcore-install", daemon=True).start()
    return holder


def ensure(timeout: float | None = None) -> CoreProcess:
    """确认内核可用；http 模式且未就绪时按需拉起 kkcore（必要时先下载）。"""
    status = probe()
    if status.mode != "http" or status.ready:
        return CoreProcess(status)
    if not autostart_enabled():
        return CoreProcess(CoreStatus("http", False, f"kkcore 未就绪且已禁用自拉起：{status.reason}"))

    wait = timeout if timeout is not None else float(os.environ.get("QD_CORE_START_TIMEOUT", "8"))
    binary = os.environ.get("QD_CORE_BIN", "").strip()
    if binary:
        exe = Path(binary)
        package = load_descriptor()
        # 缺失（首次启动）或版本落后（客户端升级带新内核）时走下载
        stale = (
            package is not None
            and package.version
            and exe.exists()
            and installed_version(exe) not in (None, package.version)
        )
        if package is not None and (not exe.exists() or stale):
            return _install(package, exe, wait)

    try:
        process = _spawn()
    except OSError as exc:
        return CoreProcess(CoreStatus("http", False, f"kkcore 启动失败：{str(exc)[:160]}"))
    return _wait_ready(process, wait, status)
