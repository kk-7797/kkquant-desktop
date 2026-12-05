"""内核后端状态：进程内（inproc）或远程 core 服务（http）。

S3 / B3：内核拆成独立进程后，客户端需要知道它是否就绪，并在未就绪时降级为只读。
当前默认 inproc，行为与拆分前完全一致；HTTP 模式留给 kkcore 落地后启用。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

DEFAULT_URL = "http://127.0.0.1:8791"


@dataclass
class CoreStatus:
    """内核状态。

    刻意不是 frozen：首次启动下载内核时，后台线程要原地更新 ready/reason，
    而 ``app.state.core_status`` 与中间件共享同一个实例，换对象会让页面一直
    停在“下载中”。
    """

    mode: str
    ready: bool
    reason: str = ""

    def as_dict(self) -> dict[str, object]:
        return {"mode": self.mode, "ready": self.ready, "reason": self.reason}


def probe(timeout: float = 1.0) -> CoreStatus:
    mode = os.environ.get("QD_CORE_MODE", "inproc").strip().lower()
    if mode != "http":
        return CoreStatus("inproc", True, "内核运行于本进程")

    url = os.environ.get("QD_CORE_URL", DEFAULT_URL).rstrip("/") + "/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            payload = json.loads(response.read() or b"{}")
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return CoreStatus("http", False, f"内核服务不可达: {str(exc)[:160]}")
    return CoreStatus("http", bool(payload.get("ok", True)), url)
