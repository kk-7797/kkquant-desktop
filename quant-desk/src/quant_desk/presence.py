"""quant-desk 网关自报（P2b-2）。

桌面端用人员凭证换取短期 presence_token，通过本地回环 API 注入本模块内存；
网关每 15s 直接向云端上报自身状态。凭证不落盘、不写日志。
"""
from __future__ import annotations

import json
import logging
import threading
import time
import urllib.request
import uuid
from typing import Any, Callable, Dict, Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

LOG = logging.getLogger(__name__)
_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


class PresenceReporter:
    APP = "KK_QUANT_DESKTOP"

    def __init__(self, interval_s: float = 15.0) -> None:
        self._token: Optional[str] = None
        self._cloud_url: Optional[str] = None
        self._instance_id = f"quantdesk-{uuid.uuid4().hex[:8]}"
        self._interval = interval_s
        self._last_report_at = 0.0
        self._last_error = ""
        self._status_provider: Optional[Callable[[], Dict[str, Any]]] = None
        self._last_snapshot: Dict[str, Any] = {}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def set_status_provider(self, provider: Callable[[], Dict[str, Any]]) -> None:
        """注入本机 Provider 实测结果，不写死「未知」。"""
        self._status_provider = provider

    def _snapshot(self) -> Dict[str, Any]:
        provider = self._status_provider
        if provider is None:
            return {"marketStatus": "UNKNOWN", "tradeStatus": "UNKNOWN"}
        try:
            data = provider() or {}
        except Exception as exc:  # noqa: BLE001 - 状态源异常按不可用上报
            LOG.debug("[presence] 状态源异常: %s", exc)
            return {"marketStatus": "UNAVAILABLE", "tradeStatus": "UNAVAILABLE"}
        return {
            "marketStatus": str(data.get("marketStatus") or "UNKNOWN"),
            "tradeStatus": str(data.get("tradeStatus") or "UNKNOWN"),
            "capabilities": data.get("capabilities") or None,
        }

    def configure(self, token: str, cloud_url: str) -> bool:
        if not token or not cloud_url:
            return False
        with self._lock:
            self._token = token
            self._cloud_url = cloud_url.rstrip("/")
        self.report()
        return True

    def status(self) -> Dict[str, Any]:
        return {
            "app": self.APP,
            "instance_id": self._instance_id,
            "configured": bool(self._token),
            "last_report_at": self._last_report_at,
            "last_error": self._last_error,
            "last_snapshot": self._last_snapshot,
        }

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop, name="quantdesk-presence", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self._interval):
            if self._token:
                self.report()

    def report(self) -> None:
        with self._lock:
            token, cloud_url = self._token, self._cloud_url
        if not token or not cloud_url:
            return
        snapshot = self._snapshot()
        self._last_snapshot = snapshot
        payload: Dict[str, Any] = {
            "app": self.APP,
            "instanceId": self._instance_id,
            "sessionMode": "ONLINE",
            "cloudLink": "ONLINE",
            "marketStatus": snapshot["marketStatus"],
            "tradeStatus": snapshot["tradeStatus"],
        }
        if snapshot.get("capabilities"):
            payload["capabilities"] = snapshot["capabilities"]
        try:
            body = json.dumps(payload).encode("utf-8")
            request = urllib.request.Request(
                f"{cloud_url}/api/quant/client/heartbeat",
                data=body,
                headers={"Content-Type": "application/json", "X-Presence-Token": token},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=3.0) as response:
                status = response.status
            if status == 200:
                self._last_report_at = time.time()
                self._last_error = ""
            else:
                self._last_error = f"HTTP {status}"
        except Exception as exc:  # noqa: BLE001 - 上报失败只影响状态展示
            self._last_error = str(exc)
            LOG.debug("[presence] 上报失败: %s", exc)


def register_presence_api(app: FastAPI, reporter: PresenceReporter) -> None:
    @app.post("/api/presence/credentials", include_in_schema=False)
    async def presence_credentials(request: Request) -> JSONResponse:
        host = request.client.host if request.client else ""
        if host not in _LOOPBACK_HOSTS:
            return JSONResponse(status_code=403, content={"error": "loopback_only"})
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return JSONResponse(status_code=400, content={"error": "invalid_json"})
        accepted = reporter.configure(
            str(body.get("token") or ""), str(body.get("cloud_url") or ""))
        return JSONResponse(status_code=200 if accepted else 400, content={"accepted": accepted})

    @app.get("/api/presence/status", include_in_schema=False)
    async def presence_status() -> Dict[str, Any]:
        return reporter.status()
