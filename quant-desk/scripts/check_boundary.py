"""校验内核私有化边界（S3）。

规则：
1. `src/quant_desk` 下每个模块目录必须且只能归入 public / private 之一；
2. 前端（Vue/TS）不得直接引用 private 模块的内部路径；
3. public 模块不得 import private 模块（否则客户端剥离后直接 ImportError）。

用法：
    python scripts/check_boundary.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src" / "quant_desk"
FRONTEND = ROOT.parent / "src"
BOUNDARY = ROOT / "boundary.toml"
FRONTEND_SUFFIXES = {".ts", ".vue", ".js", ".mjs"}
IGNORED_DIRS = {"__pycache__"}
# 已收敛到 core.py 门面的私有模块：api 不得再直接 import
FACADE_MODULES = (
    "advice",
    "agent",
    "ai",
    "backtest",
    "memory",
    "monitor",
    "risk",
    "runner",
    "strategy",
    "training",
    "trust",
)


def load_lists(path: Path) -> tuple[list[str], list[str]]:
    text = path.read_text(encoding="utf-8")
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        return _parse_lists_fallback(text)
    data = tomllib.loads(text)
    return list(data.get("public", [])), list(data.get("private", []))


def _parse_lists_fallback(text: str) -> tuple[list[str], list[str]]:
    result: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        if stripped.startswith("public"):
            current = "public"
            result[current] = []
        elif stripped.startswith("private"):
            current = "private"
            result[current] = []
        elif stripped == "]":
            current = None
        elif current and stripped.startswith('"'):
            result[current].append(stripped.strip('",'))
    return result.get("public", []), result.get("private", [])


def module_dirs() -> set[str]:
    return {
        entry.name
        for entry in SRC.iterdir()
        if entry.is_dir() and entry.name not in IGNORED_DIRS
    }


def frontend_violations(private: list[str]) -> list[str]:
    if not FRONTEND.exists():
        return []
    pattern = re.compile(r"quant_desk\.(?:" + "|".join(re.escape(name) for name in private) + r")\.")
    hits: list[str] = []
    for file in FRONTEND.rglob("*"):
        if file.suffix not in FRONTEND_SUFFIXES or not file.is_file():
            continue
        if "node_modules" in file.parts:
            continue
        for number, line in enumerate(file.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{file.relative_to(ROOT.parent)}:{number}")
    return hits


def facade_violations() -> list[str]:
    api_dir = SRC / "api"
    # 深度不固定：api/app.py 用 `from ..x`，api/routers/*.py 用 `from ...x`
    pattern = re.compile(
        r"from \.{2,}(?:" + "|".join(re.escape(name) for name in FACADE_MODULES) + r")\b"
    )
    hits: list[str] = []
    for file in api_dir.rglob("*.py"):
        for number, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{file.relative_to(ROOT)}:{number}")
    return hits


def public_import_violations(public: list[str], private: list[str]) -> list[str]:
    """public 模块只能依赖 public：这是「客户端产物只含 public」的静态前提。"""
    names = "|".join(re.escape(name) for name in private)
    relative = re.compile(r"^\s*from\s+(\.+)(?:" + names + r")\b")
    absolute = re.compile(r"\bfrom\s+quant_desk\.(?:" + names + r")\b")
    hits: list[str] = []
    for module in public:
        if module == "api":  # 由 facade_violations 单独检查，避免重复报
            continue
        directory = SRC / module
        if not directory.is_dir():
            continue
        for file in directory.rglob("*.py"):
            # 相对导入按所在包解析：`data/gate.py` 的 `from .catalog` 是
            # quant_desk.data.catalog（public），不是顶层私有模块 catalog；
            # 只有点数爬出 public 包、回到 quant_desk 顶层时才构成越界。
            package_parts = file.relative_to(SRC).parent.parts
            for number, line in enumerate(
                file.read_text(encoding="utf-8").splitlines(), 1
            ):
                match = relative.match(line)
                if match:
                    climb = len(match.group(1)) - 1
                    if len(package_parts) - climb == 0:
                        hits.append(f"{file.relative_to(ROOT)}:{number}")
                elif absolute.search(line):
                    hits.append(f"{file.relative_to(ROOT)}:{number}")
    return hits


def main() -> int:
    public, private = load_lists(BOUNDARY)
    actual = module_dirs()
    declared = set(public) | set(private)

    problems: list[str] = []
    for name in sorted(actual - declared):
        problems.append(f"未分类模块: {name}")
    for name in sorted(declared - actual):
        problems.append(f"清单中不存在: {name}")
    for name in sorted(set(public) & set(private)):
        problems.append(f"同时归属 public 与 private: {name}")

    for hit in frontend_violations(private):
        problems.append(f"前端直接引用私有模块: {hit}")

    for hit in facade_violations():
        problems.append(f"api 绕过门面直接引用私有模块: {hit}")

    for hit in public_import_violations(public, private):
        problems.append(f"public 模块引用私有模块: {hit}")

    if problems:
        print("[fail] 边界校验未通过：", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        return 1

    print(f"[ok] 边界完整：public {len(public)} 个，private {len(private)} 个，前端无越界引用")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
