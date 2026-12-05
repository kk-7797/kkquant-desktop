"""生成发布清单（release manifest）。

把一次构建的产物固化成可校验的 JSON：版本、commit、构建时间、构建指纹、
每个产物的 SHA256。用于发布归档、下载校验与侵权取证。

用法：
    python scripts/gen_release_manifest.py --version 2.0.2
    python scripts/gen_release_manifest.py --version 2.0.2 --artifacts src-tauri/target/release/bundle

只依赖标准库。构建指纹必须与前端、引擎源码中的常量一致，否则直接失败。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ARTIFACTS = ROOT / "src-tauri" / "target" / "release" / "bundle"
TS_FINGERPRINT_FILE = ROOT / "src" / "config" / "build-fingerprint.ts"
PY_FINGERPRINT_FILE = ROOT / "quant-desk" / "src" / "quant_desk" / "fingerprint.py"
ARTIFACT_SUFFIXES = {".msi", ".exe", ".zip", ".dmg", ".deb", ".rpm"}


def read_fingerprint(path: Path, pattern: str) -> str:
    if not path.exists():
        raise SystemExit(f"[error] 指纹文件不存在: {path}")
    match = re.search(pattern, path.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit(f"[error] 未在 {path} 中找到构建指纹")
    return match.group(1)


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_artifacts(root: Path, out_path: Path, version: str, all_versions: bool) -> list[dict]:
    artifacts = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in ARTIFACT_SUFFIXES:
            continue
        if path.resolve() == out_path.resolve():
            continue
        if not all_versions and version not in path.name:
            continue
        artifacts.append({
            "name": path.name,
            "path": _relative(path),
            "size": path.stat().st_size,
            "sha256": sha256_of(path),
        })
    return artifacts


def _relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.name


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成发布清单 release-manifest.json")
    parser.add_argument("--version", required=True, help="版本号，如 2.0.2")
    parser.add_argument("--artifacts", type=Path, default=DEFAULT_ARTIFACTS)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--all-versions", action="store_true", help="包含目录中所有历史版本（仅调试用）")
    args = parser.parse_args(argv)
    args.artifacts = args.artifacts.resolve()

    client_fp = read_fingerprint(TS_FINGERPRINT_FILE, r"BUILD_FINGERPRINT\s*=\s*'([^']+)'")
    engine_fp = read_fingerprint(PY_FINGERPRINT_FILE, r'BUILD_FINGERPRINT\s*=\s*"([^"]+)"')
    if client_fp != engine_fp:
        print(
            f"[error] 构建指纹不一致：client={client_fp} engine={engine_fp}",
            file=sys.stderr,
        )
        return 2

    if not args.artifacts.exists():
        print(f"[error] 产物目录不存在: {args.artifacts}", file=sys.stderr)
        return 2

    out_path = args.out or (args.artifacts / "release-manifest.json")
    artifacts = collect_artifacts(args.artifacts, out_path, args.version, args.all_versions)
    if not artifacts:
        print(
            f"[error] 未找到版本 {args.version} 的产物：{args.artifacts}",
            file=sys.stderr,
        )
        return 2

    manifest = {
        "manifest_version": 1,
        "product": "KKQuant 桌面客户端",
        "version": args.version,
        "tag": f"v{args.version}",
        "commit": git_commit(),
        "built_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "fingerprint": client_fp,
        "artifacts": artifacts,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"[ok] manifest: {out_path}")
    print(f"     fingerprint: {client_fp}")
    for artifact in artifacts:
        print(f"     {artifact['name']}  {artifact['size']} bytes  {artifact['sha256'][:16]}…")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
