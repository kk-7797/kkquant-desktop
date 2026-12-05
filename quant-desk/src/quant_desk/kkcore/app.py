"""kkcore：私有内核服务（S3 / B3）。

只监听回环地址，客户端经 ``quant_desk.core_transport`` 调用。两类通道：

- 无状态能力：``/v1/backtest/sample-klines``、``/v1/monitor/explain-alert``
- 有状态服务：``/v1/handles`` 取句柄，``/v1/rpc`` 按方法名调用（见 registry.py）
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from ..backtest import sample_klines
from ..monitor import explain_alert
from .bootstrap import default_registry
from .registry import Registry, UnknownMethodError, UnknownServiceError

CORE_VERSION = "1.1"
CAPABILITIES = ("backtest.sample_klines", "monitor.explain_alert")


class SampleKlinesRequest(BaseModel):
    market: str = "USHA"
    code: str
    count: int = 250


class ExplainAlertRequest(BaseModel):
    alert: dict[str, Any] = Field(default_factory=dict)
    rule: dict[str, Any] | None = None
    stats: dict[str, Any] | None = None


class OpenHandleRequest(BaseModel):
    name: str


class RpcRequest(BaseModel):
    handle: str
    method: str
    args: list[Any] = Field(default_factory=list)
    kwargs: dict[str, Any] = Field(default_factory=dict)


def create_core_app(registry: Registry | None = None) -> FastAPI:
    services = registry or default_registry()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        yield
        services.close_all()

    app = FastAPI(title="kkcore", version=CORE_VERSION, lifespan=lifespan)
    app.state.registry = services

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "service": "kkcore",
            "version": CORE_VERSION,
            "capabilities": list(CAPABILITIES),
            "services": services.names(),
        }

    @app.post("/v1/backtest/sample-klines")
    def sample_klines_api(req: SampleKlinesRequest) -> dict[str, Any]:
        return {"ok": True, "result": sample_klines(req.market, req.code, req.count)}

    @app.post("/v1/monitor/explain-alert")
    def explain_alert_api(req: ExplainAlertRequest) -> dict[str, Any]:
        return {"ok": True, "result": explain_alert(req.alert, req.rule, req.stats)}

    @app.post("/v1/handles")
    def open_handle(req: OpenHandleRequest) -> dict[str, Any]:
        try:
            handle = services.open(req.name)
        except UnknownServiceError:
            raise HTTPException(status_code=404, detail=f"服务未注册: {req.name}") from None
        return {"ok": True, "result": {"handle": handle, "service": req.name}}

    @app.post("/v1/rpc")
    async def rpc(req: RpcRequest) -> dict[str, Any]:
        try:
            result = await services.invoke(req.handle, req.method, req.args, req.kwargs)
        except UnknownServiceError:
            raise HTTPException(status_code=404, detail=f"句柄不存在: {req.handle}") from None
        except UnknownMethodError:
            raise HTTPException(
                status_code=404, detail=f"{req.handle} 无方法: {req.method}") from None
        except ValueError as exc:
            # 业务校验错误需要端到端语义一致（如 incident 记忆不可删除 → 409）
            return {"ok": False, "error": {"type": "ValueError", "msg": str(exc)}}
        except Exception as exc:  # noqa: BLE001 - 带错误码的业务异常按原样回传
            code = getattr(exc, "code", None)
            status = getattr(exc, "status_code", None)
            if not code or not status:
                raise
            # StrategyControlError 之类：端点要按 code/status 回 403/404/409/429
            return {"ok": False, "error": {
                "type": type(exc).__name__, "msg": str(exc),
                "code": str(code), "status": int(status)}}
        return {"ok": True, "result": result}

    return app


app = create_core_app()
