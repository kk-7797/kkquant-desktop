"""扫描发布产物，确认私有内核未被剥离进客户端（S3 / B3）。

用法：
    python scripts/check_release_artifacts.py <产物目录> --report   # 只报告，不失败
    python scripts/check_release_artifacts.py <产物目录>             # 有泄漏即失败

判定：
- 出现 `quant_desk/<私有模块>/` 或 `quant_desk/<私有模块>.py` 文件 → 泄漏
- 文件内容含特征类名 → 泄漏（bytecode / 文本资源均可能命中）
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "artifact_guard.toml"
SKIP_SUFFIXES = {".map"}
TEXT_SUFFIXES = {".json", ".txt", ".js", ".html", ".css"}


def load_config(path: Path) -> tuple[list[str], list[str], int]:
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        return _fallback(path)
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return (
        list(data.get("private_modules", [])),
        list(data.get("symbols", [])),
        int(data.get("max_scan_bytes", 268435456)),
    )


def _fallback(path: Path) -> tuple[list[str], list[str], int]:
    modules: list[str] = []
    symbols: list[str] = []
    limit = 268435456
    section = None
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        if stripped.startswith("private_modules"):
            section = "modules"
            continue
        if stripped.startswith("symbols"):
            section = "symbols"
            continue
        if stripped.startswith("max_scan_bytes"):
            limit = int(stripped.split("=", 1)[1].strip())
            section = None
            continue
        if stripped == "]":
            section = None
            continue
        value = stripped.strip('",')
        if section == "modules":
            modules.append(value)
        elif section == "symbols":
            symbols.append(value)
    return modules, symbols, limit


def path_leaks(root: Path, modules: list[str]) -> list[str]:
    leaks: list[str] = []
    for file in root.rglob("*"):
        if not file.is_file():
            continue
        rel = "/" + file.relative_to(root).as_posix()
        for module in modules:
            if f"/quant_desk/{module}/" in rel or rel.endswith(f"/quant_desk/{module}.py"):
                leaks.append(f"路径命中 {module}: {rel}")
                break
    return leaks


def content_leaks(root: Path, symbols: list[str], limit: int) -> tuple[list[str], list[str]]:
    leaks: list[str] = []
    skipped: list[str] = []
    markers = [(symbol, symbol.encode("utf-8")) for symbol in symbols]
    for file in root.rglob("*"):
        if not file.is_file() or file.suffix in SKIP_SUFFIXES:
            continue
        size = file.stat().st_size
        if size > limit:
            skipped.append(str(file.relative_to(root)))
            continue
        data = file.read_bytes()
        for symbol, marker in markers:
            if marker in data:
                leaks.append(f"符号 {symbol}: {file.relative_to(root)}")
    return leaks, skipped


def main(argv: list[str]) -> int:
    if not argv or argv[0].startswith("-"):
        print("用法: check_release_artifacts.py <产物目录> [--report]", file=sys.stderr)
        return 2

    target = Path(argv[0])
    if not target.exists():
        print(f"[error] 目录不存在: {target}", file=sys.stderr)
        return 2

    modules, symbols, limit = load_config(CONFIG)
    leaks = path_leaks(target, modules)
    content, skipped = content_leaks(target, symbols, limit)

    report_only = "--report" in argv
    total = len(leaks) + len(content)
    print(f"扫描 {target}：路径命中 {len(leaks)}，内容命中 {len(content)}，跳过 {len(skipped)} 个大文件")
    for line in (leaks + content)[:20]:
        print(f"  - {line}")
    if total > 20:
        print(f"  ... 其余 {total - 20} 条略")
    if skipped:
        print(f"  跳过大文件: {', '.join(skipped[:5])}")

    if total and not report_only:
        print("[fail] 客户端产物包含私有内核，请先完成 B3 剥离", file=sys.stderr)
        return 1
    if total:
        print("[report] 存在泄漏，已在报告模式下列出")
    else:
        print("[ok] 未发现私有模块泄漏")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
