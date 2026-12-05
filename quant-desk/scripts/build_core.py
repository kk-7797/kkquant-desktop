"""用 PyInstaller 构建私有内核发行包（S3 / B3）。

产物（不随安装包分发，安装包只带描述文件）：

- ``dist-kkcore/kkcore/kkcore.exe``：onedir 目录，解压后的运行形态
- ``dist-kkcore/kkcore-<version>-win-x64.zip``：压缩包（约 87MB，发布站附件）
- ``dist-kkcore/core-package.json``：版本 / sha256 / 字节数，发布脚本据此补 url

客户端首次启动时由 ``core_package.install()`` 下载并解压到可写目录，
再用 ``QD_CORE_BIN`` 指向它。

用法：
    python -m pip install -e ".[packaging]"
    python scripts/build_core.py [--no-clean]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
REPO = ROOT.parent
OUT = REPO / "dist-kkcore"
DIST = OUT / "kkcore"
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


def _project_version() -> str:
    payload = json.loads((REPO / "package.json").read_text(encoding="utf-8"))
    return str(payload.get("version") or "0.0.0")


def _make_archive(exe: Path, version: str) -> tuple[Path, str, int]:
    """把 onedir 打成 zip，返回 (包路径, sha256, 字节数)。"""
    archive = OUT / f"kkcore-{version}-win-x64.zip"
    if archive.exists():
        archive.unlink()
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
        for path in sorted(DIST.rglob("*")):
            if path.is_file():
                bundle.write(path, path.relative_to(DIST))
    digest = hashlib.sha256()
    with archive.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return archive, digest.hexdigest(), archive.stat().st_size


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="构建 kkcore 内核发行包")
    parser.add_argument("--no-clean", action="store_true", help="复用 PyInstaller 缓存")
    args = parser.parse_args(argv)

    if not ENTRY.exists():
        raise SystemExit(f"入口不存在：{ENTRY}")

    _check_dependencies()
    OUT.mkdir(parents=True, exist_ok=True)
    build_args = [
        str(ENTRY),
        "--noconfirm",
        "--onedir",
        "--name",
        "kkcore",
        "--distpath",
        str(OUT),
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
    version = _project_version()
    archive, sha256, size = _make_archive(exe, version)
    descriptor = OUT / "core-package.json"
    descriptor.write_text(
        json.dumps(
            {"version": version, "url": "", "sha256": sha256, "size": size},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    raw_mb = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file()) / (1024 * 1024)
    print(f"[ok] 内核目录：{DIST}（{raw_mb:.1f} MB）")
    print(f"[ok] 内核发行包：{archive}（{size / (1024 * 1024):.1f} MB）")
    print(f"[ok] sha256：{sha256}")
    print(f"[ok] 描述文件：{descriptor}（url 由发布脚本补全）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
