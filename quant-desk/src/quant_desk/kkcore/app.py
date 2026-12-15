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

from ..advice.review import build_daily_review, build_weekly_review
from ..backtest import sample_klines
from ..clients.hours import set_holiday_source
from ..contracts.advice import Advice, AdviceOutcome
from ..contracts.strategy import (
    AssumptionsMissing,
    DraftClarifyError,
    DraftRequest,
    DraftSaveRequest,
)
from ..monitor import explain_alert
from ..strategy.draft import build_draft, build_save_payload
from ..strategy.sandbox import check_sandbox
from ..strategy.templates import generate_from_template
from .bootstrap import default_registry
from .registry import Registry, UnknownMethodError, UnknownServiceError

CORE_VERSION = "1.2"
CAPABILITIES = (
    "backtest.sample_klines",
    "monitor.explain_alert",
    "strategy.sandbox",
    "strategy.template",
    "strategy.draft",
    "strategy.draft_save",
    "advice.review_daily",
    "advice.review_weekly",
)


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


class SandboxRequest(BaseModel):
    code: str


class TemplateRequest(BaseModel):
    template: str
    params: dict[str, Any] = Field(default_factory=dict)


class ReviewRequest(BaseModel):
    date: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    advices: list[dict[str, Any]] = Field(default_factory=list)
    outcomes: dict[str, dict[str, Any]] | None = None
    generated_at: str = ""
    errors: list[str] = Field(default_factory=list)


def _typed_error(exc: ValueError) -> dict[str, Any]:
    """业务错误按类型原样回传：客户端要按类型给 400 与问题清单。"""
    error: dict[str, Any] = {"type": type(exc).__name__, "msg": str(exc)}
    for attr in ("questions", "recognized", "missing", "labels"):
        if hasattr(exc, attr):
            error[attr] = getattr(exc, attr)
    return {"ok": False, "error": error}


def create_core_app(registry: Registry | None = None) -> FastAPI:
    services = registry or default_registry()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        # 内核单独进程时也要认节假日：巡检的「是否交易时段」读的是同一份文件
        data_dir = getattr(getattr(services, "settings", None), "data_dir", None)
        set_holiday_source(data_dir)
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

    @app.post("/v1/strategy/sandbox")
    def sandbox_api(req: SandboxRequest) -> dict[str, Any]:
        return {"ok": True, "result": check_sandbox(req.code).model_dump()}

    @app.post("/v1/strategy/template")
    def template_api(req: TemplateRequest) -> dict[str, Any]:
        code, explanation = generate_from_template(req.template, req.params)
        return {"ok": True, "result": {"code": code, "explanation": explanation}}

    @app.post("/v1/strategy/draft")
    def draft_api(req: DraftRequest) -> dict[str, Any]:
        try:
            draft = build_draft(req)
        except DraftClarifyError as exc:
            return _typed_error(exc)
        return {"ok": True, "result": draft.model_dump()}

    @app.post("/v1/strategy/draft-save")
    def draft_save_api(req: DraftSaveRequest) -> dict[str, Any]:
        try:
            payload = build_save_payload(req)
        except (DraftClarifyError, AssumptionsMissing) as exc:
            return _typed_error(exc)
        return {"ok": True, "result": payload.model_dump()}

    @app.post("/v1/advice/review/daily")
    def review_daily_api(req: ReviewRequest) -> dict[str, Any]:
        outcomes = None
        if req.outcomes is not None:
            outcomes = {
                key: AdviceOutcome.model_validate(value)
                for key, value in req.outcomes.items()
            }
        result = build_daily_review(
            date=req.date or "",
            advices=[Advice.model_validate(item) for item in req.advices],
            outcomes=outcomes,
            generated_at=req.generated_at,
            errors=req.errors,
        )
        return {"ok": True, "result": result}

    @app.post("/v1/advice/review/weekly")
    def review_weekly_api(req: ReviewRequest) -> dict[str, Any]:
        outcomes = None
        if req.outcomes is not None:
            outcomes = {
                key: AdviceOutcome.model_validate(value)
                for key, value in req.outcomes.items()
            }
        result = build_weekly_review(
            date_from=req.date_from or "",
            date_to=req.date_to or "",
            advices=[Advice.model_validate(item) for item in req.advices],
            outcomes=outcomes,
            generated_at=req.generated_at,
            errors=req.errors,
        )
        return {"ok": True, "result": result}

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
