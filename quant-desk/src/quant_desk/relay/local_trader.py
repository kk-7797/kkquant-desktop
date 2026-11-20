"""本地 guling-trader 自动监测与拉起。

架构说明
--------
quant-desk 内嵌的 mini-relay 是 **WebSocket 服务端** （``/api/trader-tunnel``），
guling-trader 是 **客户端**，启动后主动拨入 ``ws://127.0.0.1:<port>/api/trader-tunnel``
并自动配对（``resume`` + 持久化 ``agent_token``）。因此「quant-desk 连接本地受控端」
在本架构下等价于：**确保本机有一个 guling-trader 进程在运行**，它会自己拨回来。

本模块在 quant-desk 启动时：
1. **监测**：探测本机是否已运行 ``guling-trader.exe``（按进程名）。
2. **连接（拉起）**：若未运行且配置了 exe 路径，则自动拉起（最小化到托盘），
   随后 trader 自行连回 relay 并自动配对。
3. **后台监护**：周期性检查，进程掉了在退避后自动重新拉起（防爆拉）。

全部行为可用环境变量开关 / 路径覆盖，默认对本地开发友好。
"""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger("quant_desk.local_trader")

TRADER_PROCESS_NAME = "guling-trader.exe"

# --- 配置（环境变量，零 schema 改动） ----------------------------------------
AUTO_LAUNCH = os.environ.get("QD_AUTO_LAUNCH_TRADER", "1") not in (
    "0", "false", "no", "")
CHECK_SECS = int(os.environ.get("QD_LOCAL_TRADER_CHECK_SECS", "30"))
MAX_BACKOFF_SECS = int(os.environ.get("QD_LOCAL_TRADER_MAX_BACKOFF", "300"))


@dataclass
class LocalTraderStatus:
    exe_path: Optional[str] = None
    process_running: Optional[bool] = None
    connected: bool = False
    auto_launch: bool = AUTO_LAUNCH
    last_action: str = "init"
    consecutive_failures: int = 0


_STATUS = LocalTraderStatus()


def get_status() -> LocalTraderStatus:
    return _STATUS


def _auto_discover_exe() -> Optional[str]:
    """定位本地 guling-trader.exe：环境变量 > 默认 Downloads 路径 > 扫描 Downloads。"""
    candidates = [
        os.environ.get("QD_TRADER_EXE_PATH"),
        r"C:\Users\Administrator\Downloads\guling-trader.exe",
    ]
    for c in candidates:
        if c and Path(c).exists():
            return c
    dl = Path.home() / "Downloads"
    if dl.exists():
        matches = sorted(dl.glob("guling-trader*.exe"), reverse=True)
        if matches:
            return str(matches[0])
    return None


def is_trader_process_running() -> bool:
    """探测本机是否有 guling-trader 进程在跑（跨平台尽力而为）。"""
    if sys.platform == "win32":
        # 中文 Windows 下 tasklist 输出为 GBK，必须显式指定编码，否则解码抛异常
        try:
            proc = subprocess.run(
                ["tasklist", "/fi", f"imagename eq {TRADER_PROCESS_NAME}"],
                capture_output=True, timeout=10, encoding="gbk", errors="ignore",
            )
            return TRADER_PROCESS_NAME.lower() in (proc.stdout or "").lower()
        except Exception as exc:  # pragma: no cover
            logger.warning("tasklist 探测本地受控端失败：%s", exc)
            return False
    try:
        proc = subprocess.run(
            ["pgrep", "-f", "guling-trader"], capture_output=True, timeout=10,
            encoding="utf-8", errors="ignore",
        )
        return bool((proc.stdout or "").strip())
    except Exception:
        return False


def _child_env() -> dict:
    """构造受控端子进程环境：继承当前环境，并让本地回环地址绕过系统代理，
    避免 127.0.0.1/localhost 的 WS 被代理拦截（此前踩过此坑）。"""
    env = dict(os.environ)
    no_proxy = env.get("NO_PROXY", env.get("no_proxy", ""))
    add = "127.0.0.1,localhost"
    if add not in no_proxy:
        no_proxy = f"{no_proxy},{add}" if no_proxy else add
        no_proxy = no_proxy.strip(",")
    env["NO_PROXY"] = no_proxy
    env["no_proxy"] = no_proxy
    return env


def launch_trader(exe: str) -> bool:
    """拉起 guling-trader（脱离父进程、最小化、回环地址绕过代理）。成功返回 True。"""
    if not Path(exe).exists():
        logger.warning("本地受控端 exe 不存在，无法拉起：%s", exe)
        return False
    try:
        cwd = str(Path(exe).parent)
        env = _child_env()
        if sys.platform == "win32":
            si = subprocess.STARTUPINFO()
            si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            si.wShowWindow = 6  # SW_MINIMIZE
            subprocess.Popen(
                [exe],
                startupinfo=si,
                cwd=cwd,
                env=env,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                | subprocess.DETACHED_PROCESS,
                close_fds=True,
            )
        else:
            subprocess.Popen(
                [exe],
                start_new_session=True,
                cwd=cwd,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        logger.info("已拉起本地受控端：%s（cwd=%s, NO_PROXY 已含 127.0.0.1/localhost）", exe, cwd)
        return True
    except Exception as exc:
        logger.warning("拉起本地受控端失败：%s", exc)
        return False


async def ensure_local_trader(hub) -> None:
    """启动期一次性确保：监测 + （按需）拉起。"""
    exe = _auto_discover_exe()
    _STATUS.exe_path = exe
    _STATUS.auto_launch = AUTO_LAUNCH
    if exe is None:
        _STATUS.process_running = None
        _STATUS.last_action = "exe 未找到（可设 QD_TRADER_EXE_PATH）"
        logger.info("未找到本地 guling-trader.exe，跳过自动拉起；"
                    "如需自动连接请设置 QD_TRADER_EXE_PATH。")
        return
    running = is_trader_process_running()
    _STATUS.process_running = running
    if running:
        _STATUS.last_action = "已在运行，将自动连回 relay"
        logger.info("本机 guling-trader 已在运行，启动后将自动连回 relay。")
        return
    if not AUTO_LAUNCH:
        _STATUS.last_action = "未运行，但自动拉起已关闭(QD_AUTO_LAUNCH_TRADER=0)"
        logger.info("本机 guling-trader 未运行，自动拉起已关闭。")
        return
    ok = await asyncio.to_thread(launch_trader, exe)
    if ok:
        _STATUS.last_action = "已自动拉起，等待其连回 relay"
        _STATUS.consecutive_failures = 0
    else:
        _STATUS.last_action = "自动拉起失败"
        _STATUS.consecutive_failures += 1


async def monitor_loop(hub) -> None:
    """后台监护：本地受控端掉了就按指数退避重新拉起（防爆拉）。"""
    while True:
        try:
            await asyncio.sleep(CHECK_SECS)
            if not (AUTO_LAUNCH and _STATUS.exe_path):
                continue
            running = is_trader_process_running()
            _STATUS.process_running = running
            _STATUS.connected = bool(getattr(hub, "online", False))
            if running:
                _STATUS.consecutive_failures = 0
                _STATUS.last_action = "运行中"
                continue
            # 进程不在了 → 累计失败次数并退避后重拉（防爆拉）
            _STATUS.consecutive_failures += 1
            if _STATUS.consecutive_failures > 1:
                backoff = min(
                    CHECK_SECS * (2 ** (_STATUS.consecutive_failures - 2)),
                    MAX_BACKOFF_SECS,
                )
                logger.info("本地受控端未运行，%.0fs 后退避重拉（连续第 %d 次）",
                            backoff, _STATUS.consecutive_failures)
                await asyncio.sleep(backoff)
            ok = await asyncio.to_thread(launch_trader, _STATUS.exe_path)
            _STATUS.last_action = "监护重拉" + ("成功" if ok else "失败")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover
            logger.warning("本地受控端监护异常：%s", exc)
