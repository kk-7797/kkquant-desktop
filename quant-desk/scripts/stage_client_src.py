"""把 public 源码暂存为客户端资源（S3 / B3）。

目标目录：``src-tauri/resources/client/quant-desk``，只含 boundary.toml 里的 public
模块与顶层公开模块（``core.py`` / ``config.py`` 等）。tauri 从这里打包客户端，
kkcore 的私有实现走独立可执行文件（``scripts/build_core.py``）。

用法：
    python scripts/stage_client_src.py
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

from check_boundary import load_lists

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
SRC = ROOT / "src" / "quant_desk"
BOUNDARY = ROOT / "boundary.toml"
TARGET_BASE = REPO / "src-tauri" / "resources" / "client" / "quant-desk"
TARGET = TARGET_BASE / "src" / "quant_desk"
EXTRA_FILES = ("pyproject.toml", "README.md")
KEEP_FILES = {".gitkeep"}
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".pytest_cache")


def _clear_target() -> None:
    """清空上次暂存的内容，保留 git 占位文件。"""
    TARGET.mkdir(parents=True, exist_ok=True)
    for entry in TARGET.iterdir():
        if entry.name in KEEP_FILES:
            continue
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()


def main() -> int:
    public, private = load_lists(BOUNDARY)
    _clear_target()

    count = 0
    for item in SRC.iterdir():
        if item.name in {"__pycache__", ".pytest_cache"}:
            continue
        if item.is_dir():
            if item.name in public:
                shutil.copytree(item, TARGET / item.name, ignore=IGNORE)
                count += sum(1 for _ in (TARGET / item.name).rglob("*.py"))
            elif item.name not in private:
                print(f"[warn] 未分类目录已跳过: {item.name}", file=sys.stderr)
        elif item.suffix == ".py":
            shutil.copy2(item, TARGET / item.name)
            count += 1

    for name in EXTRA_FILES:
        source = ROOT / name
        if source.exists():
            shutil.copy2(source, TARGET_BASE / name)

    missing = [name for name in public if not (TARGET / name).is_dir()]
    leaked = [name for name in private if (TARGET / name).exists()]
    if missing:
        print(f"[fail] public 模块未暂存: {', '.join(missing)}", file=sys.stderr)
        return 1
    if leaked:
        print(f"[fail] private 模块混入暂存目录: {', '.join(leaked)}", file=sys.stderr)
        return 1

    print(f"[ok] 客户端源码已暂存：{TARGET_BASE}")
    print(f"     public {len(public)} 个模块，{count} 个 .py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
