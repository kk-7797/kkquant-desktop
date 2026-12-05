"""用 PyInstaller 构建私有内核可执行文件（S3 / B3）。

产物：``src-tauri/resources/kkcore/kkcore.exe``（onedir，随安装包分发）。
客户端 side 的 ``core_launcher`` 通过 ``QD_CORE_BIN`` 指向它。

用法：
    python -m pip install -e ".[packaging]"
    python scripts/build_core.py [--no-clean]
"""

from __future__ import annotations

import argparse
import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
REPO = ROOT.parent
RESOURCES = REPO / "src-tauri" / "resources"
DIST = RESOURCES / "kkcore"
ENTRY = ROOT / "scripts" / "kkcore_entry.py"
EXCLUDES = (
    "torch",
    "torchvision",
    "matplotlib",
    "tkinter",
    "PyQt5",
    "PySide6",
    "IPython",
    "pyarrow",
)
# 缺这些模块内核就直接不可用，构建阶段必须报错而不是产出一个「看起来成功」的 exe
REQUIRED = ("uvicorn", "fastapi", "pydantic", "pandas", "backtrader")
# 缺了只降级单个能力（风险模型 / AI 推理），打印警告但允许构建
OPTIONAL = ("lightgbm", "onnxruntime")


def _check_dependencies() -> None:
    missing = [name for name in REQUIRED if importlib.util.find_spec(name) is None]
    if missing:
        raise SystemExit(
            "[fail] 构建环境缺少内核必需依赖: "
            + ", ".join(missing)
            + '\n       先执行 python -m pip install -e ".[backtest]"'
        )
    for name in OPTIONAL:
        if importlib.util.find_spec(name) is None:
            print(f"[warn] 缺少可选依赖 {name}：对应能力在内核里会降级", file=sys.stderr)


def _run_pyinstaller(args: list[str]) -> None:
    try:
        from PyInstaller.__main__ import run
    except ModuleNotFoundError:  # pragma: no cover - 构建环境缺失时给出可执行指引
        raise SystemExit(
            '缺少 PyInstaller：先执行 python -m pip install -e ".[packaging]"'
        ) from None
    run(args)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 kkcore 内核可执行文件")
    parser.add_argument("--no-clean", action="store_true", help="复用 PyInstaller 缓存")
    args = parser.parse_args(argv)

    if not ENTRY.exists():
        raise SystemExit(f"入口不存在：{ENTRY}")

    _check_dependencies()
    RESOURCES.mkdir(parents=True, exist_ok=True)
    build_args = [
        str(ENTRY),
        "--noconfirm",
        "--onedir",
        "--name",
        "kkcore",
        "--distpath",
        str(RESOURCES),
        "--workpath",
        str(ROOT / "build" / "pyinstaller"),
        "--specpath",
        str(ROOT / "build"),
        "--paths",
        str(SRC),
        "--collect-submodules",
        "uvicorn",
    ]
    if not args.no_clean:
        build_args.append("--clean")
    for module in EXCLUDES:
        build_args += ["--exclude-module", module]
    for module in ("lightgbm", "onnxruntime"):
        if importlib.util.find_spec(module):
            build_args += ["--collect-all", module]

    _run_pyinstaller(build_args)

    exe = DIST / ("kkcore.exe" if sys.platform == "win32" else "kkcore")
    if not exe.exists():
        raise SystemExit(f"[fail] 未生成内核可执行文件：{exe}")
    # PyInstaller --noconfirm 会清空输出目录；git 占位文件要补回来
    (DIST / ".gitkeep").write_text("", encoding="utf-8")
    (DIST / ".gitignore").write_text(
        "# 由 quant-desk/scripts/build_core.py 生成（S3 / B3），二进制不提交\n"
        "/kkcore.exe\n/kkcore\n/_internal/\n",
        encoding="utf-8",
    )
    size_mb = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file()) / (1024 * 1024)
    print(f"[ok] 内核产物：{exe}（目录 {size_mb:.1f} MB）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
