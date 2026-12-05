"""内核 HTTP 通道（S3 / B3）。

``QD_CORE_MODE=http`` 时，门面里已远程化的能力改由 kkcore 提供；默认 inproc
行为不变。本模块只做传输，不含业务逻辑。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

DEFAULT_URL = "http://127.0.0.1:8791"


class CoreTransportError(RuntimeError):
    """kkcore 不可达，或返回结构不符合约定。"""


def core_mode() -> str:
    mode = os.environ.get("QD_CORE_MODE", "inproc").strip().lower()
    return "http" if mode == "http" else "inproc"


def core_url() -> str:
    return os.environ.get("QD_CORE_URL", DEFAULT_URL).rstrip("/")


def call(path: str, payload: dict[str, Any], timeout: float = 5.0) -> Any:
    """POST 一个 JSON 请求到 kkcore，返回信封里的 ``result``。"""
    if core_mode() != "http":
        raise CoreTransportError("当前为 inproc 模式，不应走内核 HTTP 通道")
    request = urllib.request.Request(
        core_url() + path,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise CoreTransportError(f"内核服务调用失败（{path}）：{str(exc)[:160]}") from exc
    if not isinstance(data, dict) or not data.get("ok"):
        raise CoreTransportError(f"内核返回异常（{path}）：{str(data)[:160]}")
    return data.get("result")
