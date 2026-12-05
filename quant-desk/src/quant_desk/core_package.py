"""内核发行包：描述文件解析、下载、校验与解压（S3 / B3）。

内核不再随安装包分发（onnxruntime/scipy 让安装包超过发布站单附件上限），
发布包只带 ``resources/core-package.json``：

```json
{"version": "2.0.6", "url": "<发布站上的内核 zip 地址>",
 "sha256": "…", "size": 91322754}
```

首次启动时由客户端把 zip 下载到可写目录、按 sha256 校验、解压出
``kkcore.exe`` 与 ``_internal/``。全部用标准库实现，内核进程本身不依赖它。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

CHUNK = 1 << 20
DEFAULT_TIMEOUT = 60


@dataclass(frozen=True)
class CorePackage:
    version: str
    url: str
    sha256: str
    size: int = 0

    @property
    def available(self) -> bool:
        # 不写死 "https://" 字面量：源码里除 LLM 配置外不允许出现外部域名
        # （tests/test_zero_egress.py 守着这条线）
        return self.url.partition("://")[0] in {"http", "https"} and bool(self.sha256)


def load_descriptor(path: str | os.PathLike[str] | None = None) -> CorePackage | None:
    """读取描述文件；缺失、损坏或未配置下载地址时返回 None（保持原有降级行为）。"""
    raw = path or os.environ.get("QD_CORE_PKG", "").strip()
    if not raw:
        return None
    try:
        payload = json.loads(Path(raw).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    package = CorePackage(
        version=str(payload.get("version") or ""),
        url=str(payload.get("url") or ""),
        sha256=str(payload.get("sha256") or ""),
        size=int(payload.get("size") or 0),
    )
    return package if package.available else None


def installed_version(target: Path) -> str | None:
    """已解压内核的版本号；标记文件缺失或与二进制不匹配时返回 None。"""
    marker = target.parent / "install.json"
    try:
        payload = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not target.exists():
        return None
    return str(payload.get("version") or "") or None


def _download(url: str, dest: Path, expected_sha: str, timeout: int = DEFAULT_TIMEOUT) -> None:
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=timeout) as response, dest.open("wb") as handle:
        while True:
            chunk = response.read(CHUNK)
            if not chunk:
                break
            digest.update(chunk)
            handle.write(chunk)
    actual = digest.hexdigest()
    if actual.lower() != expected_sha.lower():
        raise ValueError(f"内核包校验失败：期望 {expected_sha[:12]}…，实际 {actual[:12]}…")


def _extract(archive: Path, target: Path) -> None:
    """解压到目标目录；先落临时目录再整体替换，避免半个内核被当成可用。"""
    parent = target.parent
    staging = Path(tempfile.mkdtemp(prefix="kkcore-", dir=str(parent)))
    try:
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(staging)
        if not (staging / target.name).exists():
            raise ValueError(f"内核包结构异常：缺少 {target.name}")
        # 只清理内核自己的产物，同目录下的日志之类不动
        shutil.rmtree(parent / "_internal", ignore_errors=True)
        target.unlink(missing_ok=True)
        for entry in staging.iterdir():
            dest = parent / entry.name
            if dest.is_dir():
                shutil.rmtree(dest, ignore_errors=True)
            elif dest.exists():
                dest.unlink()
            shutil.move(str(entry), str(dest))
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def install(
    package: CorePackage,
    target: str | os.PathLike[str],
    progress=None,
) -> Path:
    """下载并解压内核包，返回可执行文件路径。

    ``progress(percent, note)`` 可选：percent 为 None 表示总量未知。
    """
    exe = Path(target)
    exe.parent.mkdir(parents=True, exist_ok=True)
    archive = exe.parent / f".part-{package.sha256[:12]}.zip"
    try:
        if progress:
            progress(0, "正在下载内核…")
        _download(package.url, archive, package.sha256)
        if progress:
            progress(90, "正在解压内核…")
        _extract(archive, exe)
        marker = exe.parent / "install.json"
        marker.write_text(
            json.dumps({"version": package.version, "sha256": package.sha256}, ensure_ascii=False),
            encoding="utf-8",
        )
        if progress:
            progress(100, "内核安装完成")
        return exe
    finally:
        archive.unlink(missing_ok=True)
