"""本地 FQGate 主程序的「一键启动」（只在用户点按钮时拉起）。

与 ``local_trader.py`` 的分工
-----------------------------
- guling-trader 是内嵌 mini-relay 的**客户端**：它不跑就没人拨回 relay，下单链路
  直接断，所以引擎启动期 ``ensure`` + ``monitor_loop`` 自动拉起并监护重拉；
- FQGate 是外部行情/交易网关，进程起来之后还要**人工登录同花顺账号**才出数据。
  代它自动启动只会造出「进程在、行情不在」的假成功，所以这里**不随引擎启动**、
  **也不做监护重拉**：用户点一次，起一次；掉了由用户再点一次。

安全边界
--------
只认名字形如 ``FQGate*.exe`` 的本机可执行文件，来源依次是：
环境变量 ``QD_FQGATE_EXE_PATH`` → ``QD_FQGATE_SEARCH_DIRS``（``;`` 分隔的候选目录）
→ 注册表卸载项 ``DisplayName`` 含 FQGate 的 ``InstallLocation`` / ``DisplayIcon``
→ 常见目录（Downloads / Desktop / Program Files / LocalAppData\\Programs）。
找不到就返回"未找到"，不猜、不下载、不安装。
"""
from __future__ import annotations

import logging
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger("quant_desk.local_fqgate")

FQGATE_PROCESS_NAME = "FQGate.exe"
_EXE_GLOB = "FQGate*.exe"
# 候选目录最多下钻两层（FQGate\FQGate.exe、工具\FQGate-x.y\FQGate.exe 这类布局）
_MAX_DEPTH = 2


@dataclass
class LocalFqgateStatus:
    exe_path: Optional[str] = None
    process_running: Optional[bool] = None
    last_action: str = "init"
    last_error: Optional[str] = None


_STATUS = LocalFqgateStatus()


def get_status() -> LocalFqgateStatus:
    return _STATUS


def _env_search_dirs() -> list[Path]:
    raw = os.environ.get("QD_FQGATE_SEARCH_DIRS", "")
    return [Path(p.strip()) for p in raw.split(";") if p.strip()]


def _default_search_dirs() -> list[Path]:
    home = Path.home()
    dirs = [
        home / "Downloads",
        home / "Desktop",
        Path("D:/工具"),  # 常见的人工安装位置（不存在时 scan 直接跳过）
        Path("E:/工具"),
    ]
    for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        value = os.environ.get(var)
        if value:
            base = Path(value)
            dirs.append(base)
            dirs.append(base / "Programs")
    return dirs


def _scan_dir(root: Path) -> Optional[str]:
    """在一个目录里按 0~2 层下钻找 FQGate*.exe，按路径排序保证结果稳定。"""
    if not root.is_dir():
        return None
    patterns = ["FQGate*.exe", "*/FQGate*.exe", "*/*/FQGate*.exe"]
    for pattern in patterns[:_MAX_DEPTH]:
        try:
            for hit in sorted(root.glob(pattern), reverse=True):
                if hit.is_file() and hit.suffix.lower() == ".exe":
                    return str(hit)
        except OSError:
            continue
    return None


def _from_registry() -> Optional[str]:
    """读卸载项找回安装位置：FQGate 是独立安装的第三方程序，路径不固定。"""
    if sys.platform != "win32":
        return None
    try:
        import winreg  # noqa: PLC0415 - 仅 Windows 分支需要
    except Exception:  # pragma: no cover - 非 Windows
        return None
    locations = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for root, sub_path in locations:
        try:
            parent = winreg.OpenKey(root, sub_path)
        except OSError:
            continue
        with parent:
            index = 0
            while True:
                try:
                    name = winreg.EnumKey(parent, index)
                except OSError:
                    break
                index += 1
                try:
                    sub = winreg.OpenKey(parent, name)
                except OSError:
                    continue
                with sub:
                    display_name = ""
                    values: dict[str, str] = {}
                    for field in ("DisplayName", "InstallLocation", "DisplayIcon"):
                        try:
                            values[field] = str(winreg.QueryValueEx(sub, field)[0] or "")
                        except OSError:
                            continue
                    display_name = values.get("DisplayName", "")
                if "fqgate" not in display_name.lower():
                    continue
                for field in ("InstallLocation", "DisplayIcon"):
                    raw = values.get(field, "").strip().strip('"')
                    if not raw:
                        continue
                    candidate = Path(raw.split(",")[0].strip())
                    if candidate.is_dir():
                        candidate = candidate / FQGATE_PROCESS_NAME
                    if candidate.is_file() and candidate.suffix.lower() == ".exe":
                        return str(candidate)
    return None


def discover_exe() -> Optional[str]:
    """定位本机 FQGate.exe：显式配置优先，其次注册表，最后扫常见目录。"""
    explicit = os.environ.get("QD_FQGATE_EXE_PATH", "").strip()
    if explicit:
        path = Path(explicit.strip('"'))
        return str(path) if path.is_file() else None

    for root in _env_search_dirs() + _default_search_dirs():
        hit = _scan_dir(root)
        if hit:
            return hit

    return _from_registry()


def is_fqgate_process_running() -> bool:
    """探测本机 FQGate 进程（跨平台尽力而为；中文 Windows 的 tasklist 输出是 GBK）。"""
    if sys.platform == "win32":
        try:
            proc = subprocess.run(
                ["tasklist", "/fi", f"imagename eq {FQGATE_PROCESS_NAME}"],
                capture_output=True, timeout=10, encoding="gbk", errors="ignore",
            )
            return FQGATE_PROCESS_NAME.lower() in (proc.stdout or "").lower()
        except Exception as exc:  # pragma: no cover
            logger.warning("tasklist 探测 FQGate 进程失败：%s", exc)
            return False
    try:
        proc = subprocess.run(
            ["pgrep", "-f", "FQGate"], capture_output=True, timeout=10,
            encoding="utf-8", errors="ignore",
        )
        return bool((proc.stdout or "").strip())
    except Exception:  # pragma: no cover
        return False


def _child_env() -> dict:
    """FQGate 也会连本机回环（17281）；让 127.0.0.1/localhost 绕开系统代理。"""
    env = dict(os.environ)
    no_proxy = env.get("NO_PROXY", env.get("no_proxy", ""))
    add = "127.0.0.1,localhost"
    if add not in no_proxy:
        no_proxy = f"{no_proxy},{add}" if no_proxy else add
        no_proxy = no_proxy.strip(",")
    env["NO_PROXY"] = no_proxy
    env["no_proxy"] = no_proxy
    return env


def launch_fqgate(exe: str) -> bool:
    """拉起 FQGate 主程序（脱离父进程、**正常显示窗口**，用户要自己登录）。"""
    if not Path(exe).is_file():
        logger.warning("FQGate exe 不存在，无法拉起：%s", exe)
        return False
    try:
        cwd = str(Path(exe).parent)
        env = _child_env()
        if sys.platform == "win32":
            # 不设 SW_MINIMIZE：用户得在窗口里登录同花顺，藏起来反而要多一步找托盘
            subprocess.Popen(
                [exe],
                cwd=cwd,
                env=env,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                | subprocess.DETACHED_PROCESS,
                close_fds=True,
            )
        else:
            subprocess.Popen(
                [exe], start_new_session=True, cwd=cwd, env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        logger.info("已拉起 FQGate：%s（cwd=%s）", exe, cwd)
        return True
    except Exception as exc:
        logger.warning("拉起 FQGate 失败：%s", exc)
        return False
