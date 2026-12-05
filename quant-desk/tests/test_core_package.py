from __future__ import annotations

import hashlib
import json
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from quant_desk import core_package


def _make_zip(path: Path, payload: bytes = b"fake-kernel") -> str:
    with zipfile.ZipFile(path, "w") as bundle:
        bundle.writestr("kkcore.exe", payload)
        bundle.writestr("_internal/runtime.dll", b"dll")
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture()
def zip_server(tmp_path: Path):
    archive = tmp_path / "kkcore.zip"
    sha = _make_zip(archive)
    data = archive.read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - http.server 约定
            self.send_response(200)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):  # 测试里不需要访问日志
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/kkcore.zip", sha
    finally:
        server.shutdown()
        server.server_close()


def test_load_descriptor_missing_or_placeholder(tmp_path: Path) -> None:
    assert core_package.load_descriptor(tmp_path / "missing.json") is None
    placeholder = tmp_path / "pkg.json"
    placeholder.write_text(
        json.dumps({"version": "1.0.0", "url": "", "sha256": ""}), encoding="utf-8")
    assert core_package.load_descriptor(placeholder) is None


def test_load_descriptor_reads_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "pkg.json"
    path.write_text(
        json.dumps({"version": "2.0.6", "url": "https://example.com/a.zip",
                    "sha256": "abc", "size": 3}),
        encoding="utf-8",
    )
    monkeypatch.setenv("QD_CORE_PKG", str(path))
    package = core_package.load_descriptor()
    assert package is not None
    assert package.version == "2.0.6"
    assert package.size == 3


def test_install_downloads_and_extracts(tmp_path: Path, zip_server) -> None:
    url, sha = zip_server
    target = tmp_path / "runtime" / "kkcore" / "kkcore.exe"
    seen: list[int | None] = []
    installed = core_package.install(
        core_package.CorePackage("2.0.6", url, sha), target,
        progress=lambda pct, note: seen.append(pct),
    )
    assert installed == target
    assert target.exists()
    assert (target.parent / "_internal" / "runtime.dll").exists()
    assert core_package.installed_version(target) == "2.0.6"
    assert seen and seen[-1] == 100


def test_install_rejects_bad_sha(tmp_path: Path, zip_server) -> None:
    url, _sha = zip_server
    target = tmp_path / "runtime" / "kkcore" / "kkcore.exe"
    with pytest.raises(ValueError, match="校验失败"):
        core_package.install(core_package.CorePackage("2.0.6", url, "0" * 64), target)
    assert not target.exists()
    assert not list(target.parent.glob(".part-*"))
