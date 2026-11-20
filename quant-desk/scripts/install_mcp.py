"""把 QuantDesk MCP Server 注册到本机各 AI 客户端的 MCP 配置里（幂等）。

默认写入 mcporter 的本地配置 ``~/.mcporter/mcporter.json``——Octop 内置的
``mcporter`` 技能会自动发现它，从而让 Octop 的 Agent 直接调用本工程的工具。

检测到以下配置存在时也会一并注册（不覆盖已有服务器，只合并 quant-desk）：
  - Claude Desktop: %APPDATA%/Claude/claude_desktop_config.json
  - CodeBuddy:      ~/.codebuddy/mcp.json

用法::

    python scripts/install_mcp.py            # 注册
    python scripts/install_mcp.py --uninstall
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

SERVER_NAME = "quant-desk"


def _server_entry() -> dict:
    """stdio 形式的 MCP 服务器定义。

    用 ``sys.executable`` 而不是裸 ``python``：本机可能装了多个 Python，
    只有安装 quant-desk 的那个解释器才能导入 ``quant_desk``。
    """
    return {
        "command": sys.executable,
        "args": ["-m", "quant_desk.mcp_server"],
        "env": {"QD_API_BASE": os.environ.get("QD_API_BASE", "http://127.0.0.1:18788")},
    }


def _targets() -> list[Path]:
    home = Path.home()
    paths = [home / ".mcporter" / "mcporter.json"]
    appdata = os.environ.get("APPDATA")
    if appdata:
        paths.append(Path(appdata) / "Claude" / "claude_desktop_config.json")
    paths.append(home / ".codebuddy" / "mcp.json")
    return paths


def _write(path: Path, entry: dict, remove: bool) -> bool:
    """合并写入。返回是否实际改动。"""
    data: dict = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            print(f"  跳过 {path}（无法解析为 JSON：{exc}）")
            return False
    servers = data.setdefault("mcpServers", {})
    if remove:
        if SERVER_NAME not in servers:
            return False
        del servers[SERVER_NAME]
    else:
        if servers.get(SERVER_NAME) == entry:
            return False
        servers[SERVER_NAME] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--uninstall", action="store_true", help="移除注册")
    args = ap.parse_args()

    entry = _server_entry()
    changed = 0
    for path in _targets():
        exists = path.exists()
        # 只写已存在的客户端配置 + mcporter（mcporter 总是写，Octop 靠它发现）
        if not exists and path.name != "mcporter.json":
            print(f"  未安装，跳过：{path}")
            continue
        try:
            if _write(path, entry, args.uninstall):
                print(f"  {'移除' if args.uninstall else '注册'} -> {path}")
                changed += 1
        except OSError as exc:
            print(f"  写入失败 {path}：{exc}")

    if args.uninstall:
        print(f"完成，移除 {changed} 处。")
        return 0
    print(f"完成，注册 {changed} 处。之后在 Octop 中可用 mcporter 发现：")
    print("    mcporter list quant-desk --schema")
    print("\n注意：MCP Server 只是转发层，仍需先启动后端：")
    print("    python -m uvicorn quant_desk.api.app:app --port 18788")
    return 0


if __name__ == "__main__":
    sys.exit(main())
