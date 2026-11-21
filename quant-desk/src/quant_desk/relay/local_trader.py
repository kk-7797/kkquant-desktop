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
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger("quant_desk.local_trader")

TRADER_PROCESS_NAME = "guling-trader.exe"

# guling-trader 的数据目录与配置文件（与本机 exe 同级）
_DATA_DIR_NAME = "guling-trader-data"
_CONFIG_NAME = "config.json"
_LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost"})

# 监护循环只自动重启一次：避免把「云端配对等待中」误判成故障后反复 kill
_restart_attempted = False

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


def relay_port() -> int:
    """本机内嵌 relay 的实际端口。

    桌面端由 Rust 在 18788 被占用时改用随机空闲端口，并通过 KK_LOCAL_AI_PORT
    注入；开发/独立启动时回退 QD_RELAY_PORT 或默认 18788。写错端口会让
    guling-trader 连不上本机 relay，因此这里按真实注入值优先。
    """
    for key in ("KK_LOCAL_AI_PORT", "PORT", "QD_RELAY_PORT"):
        raw = (os.environ.get(key) or "").strip()
        if raw.isdigit():
            return int(raw)
    return 18788


def relay_endpoint() -> str:
    """guling-trader 应填写的本机 relay 地址（host:port）。"""
    host = (os.environ.get("QD_RELAY_HOST") or "127.0.0.1").strip()
    if host in ("", "0.0.0.0", "::"):
        host = "127.0.0.1"
    return f"{host}:{relay_port()}"


def trader_config_path(exe: str) -> Path:
    """guling-trader 的配置文件：与 exe 同级的 guling-trader-data/config.json。"""
    return Path(exe).parent / _DATA_DIR_NAME / _CONFIG_NAME


def _is_local_endpoint(value: object, port: int) -> bool:
    """判断 ws_endpoint 是否已指向本机 relay（兼容 ws://、/api/trader-tunnel 写法）。"""
    text = str(value or "").strip().lower()
    if not text:
        return False
    for prefix in ("wss://", "ws://", "https://", "http://"):
        if text.startswith(prefix):
            text = text[len(prefix):]
            break
    text = text.split("/", 1)[0]
    host, sep, raw_port = text.rpartition(":")
    if not sep or not raw_port.isdigit():
        return False
    return host.strip("[]") in _LOCAL_HOSTS and int(raw_port) == port


def ensure_trader_endpoint(exe: str, port: int | None = None) -> tuple[bool, str]:
    """把 guling-trader 的 ws_endpoint 指向本机 relay。

    背景：guling-trader 默认连云端 relay（wss://mcp.guling.pro），本机引擎的
    mini-relay 因此永远等不到受控端。自动拉起前必须先把配置改成 127.0.0.1。
    返回 (是否改写, 改写后的值)；配置损坏时保留原文件不覆盖。
    """
    port = relay_port() if port is None else port
    path = trader_config_path(exe)
    data: dict = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError) as exc:
            logger.warning("读取 guling-trader 配置失败（%s）：%s", path, exc)
            return False, ""
    current = str(data.get("ws_endpoint") or "")
    if _is_local_endpoint(current, port):
        return False, current
    data["ws_endpoint"] = f"127.0.0.1:{port}"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                       encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        logger.warning("写入 guling-trader 配置失败（%s）：%s", path, exc)
        return False, current
    logger.info("guling-trader ws_endpoint 已指向本机 relay：127.0.0.1:%s", port)
    return True, f"127.0.0.1:{port}"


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
    # 已在运行就不重复拉起（PyInstaller 单文件版会呈现父子两进程）
    if is_trader_process_running():
        logger.info("本地受控端已在运行，跳过重复拉起。")
        return True
    # 拉起前必须把 ws_endpoint 改到本机 relay，否则会连云端等待人工配对
    ensure_trader_endpoint(exe)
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


def stop_trader(timeout_secs: float = 5.0) -> bool:
    """结束本机 guling-trader 进程（纠正 ws_endpoint 后重启用）。"""
    if not is_trader_process_running():
        return True
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/f", "/im", TRADER_PROCESS_NAME],
                           capture_output=True, timeout=10)
        else:
            subprocess.run(["pkill", "-f", "guling-trader"],
                           capture_output=True, timeout=10)
    except Exception as exc:
        logger.warning("结束本地受控端失败：%s", exc)
        return False
    deadline = time.time() + timeout_secs
    while time.time() < deadline:
        if not is_trader_process_running():
            return True
        time.sleep(0.3)
    return not is_trader_process_running()


def restart_trader(exe: str) -> bool:
    """重启受控端，让新写入的 ws_endpoint 生效。"""
    if not stop_trader():
        logger.warning("本地受控端未能停止，跳过重启。")
        return False
    return launch_trader(exe)


async def ensure_local_trader(hub) -> None:
    """启动期一次性确保：配置指向本机 relay + 监测 +（按需）拉起/重启。"""
    exe = _auto_discover_exe()
    _STATUS.exe_path = exe
    _STATUS.auto_launch = AUTO_LAUNCH
    if exe is None:
        _STATUS.process_running = None
        _STATUS.last_action = "exe 未找到（可设 QD_TRADER_EXE_PATH）"
        logger.info("未找到本地 guling-trader.exe，跳过自动拉起；"
                    "如需自动连接请设置 QD_TRADER_EXE_PATH。")
        return
    # 先纠正配置：旧版本/手工安装的 guling-trader 往往仍指向云端 relay
    changed, _ = ensure_trader_endpoint(exe)
    running = is_trader_process_running()
    _STATUS.process_running = running
    connected = bool(getattr(hub, "online", False))
    _STATUS.connected = connected
    if running:
        if connected:
            _STATUS.last_action = "已在运行且已连回 relay"
            logger.info("本机 guling-trader 已在线，无需拉起。")
            return
        if changed:
            ok = await asyncio.to_thread(restart_trader, exe)
            _STATUS.process_running = is_trader_process_running()
            _STATUS.last_action = ("配置已改为本机 relay，已重启等待连回"
                                   if ok else "配置已改但重启失败")
            if ok:
                _STATUS.consecutive_failures = 0
            else:
                _STATUS.consecutive_failures += 1
            return
        if not AUTO_LAUNCH:
            _STATUS.last_action = "运行中但未连回 relay（自动拉起已关闭）"
            logger.info("guling-trader 在运行但未连回本机 relay，自动监护已关闭。")
            return
        _STATUS.last_action = "运行中但未连回本机 relay，30 秒后自动重启一次"
        logger.info("guling-trader 在运行但未连回本机 relay，交给监护循环处理。")
        return
    if not AUTO_LAUNCH:
        _STATUS.last_action = "未运行，但自动拉起已关闭(QD_AUTO_LAUNCH_TRADER=0)"
        logger.info("本机 guling-trader 未运行，自动拉起已关闭。")
        return
    ok = await asyncio.to_thread(launch_trader, exe)
    if ok:
        _STATUS.last_action = "已自动拉起（已指向本机 relay），等待其连回"
        _STATUS.consecutive_failures = 0
    else:
        _STATUS.last_action = "自动拉起失败"
        _STATUS.consecutive_failures += 1


async def monitor_loop(hub) -> None:
    """后台监护：配置漂移就纠正；进程掉了退避重拉；在跑却连不回则重启一次。"""
    global _restart_attempted
    while True:
        try:
            await asyncio.sleep(CHECK_SECS)
            if not (AUTO_LAUNCH and _STATUS.exe_path):
                continue
            ensure_trader_endpoint(_STATUS.exe_path)
            running = is_trader_process_running()
            _STATUS.process_running = running
            connected = bool(getattr(hub, "online", False))
            _STATUS.connected = connected
            if running:
                _STATUS.consecutive_failures = 0
                if connected:
                    _restart_attempted = False
                    _STATUS.last_action = "运行中"
                    continue
                if not _restart_attempted:
                    logger.info("本地受控端在运行但未连回 relay，重启一次以重读配置。")
                    _STATUS.last_action = "未连回 relay，已自动重启一次"
                    await asyncio.to_thread(restart_trader, _STATUS.exe_path)
                    _restart_attempted = True
                    _STATUS.process_running = is_trader_process_running()
                    continue
                _STATUS.last_action = ("运行中但未连回 relay（已重启过一次，"
                                       "请检查 ws_endpoint/网络/配对）")
                continue
            _restart_attempted = False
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
