"""kkcore：私有内核服务（S3 / B3）。

只监听回环地址，客户端经 ``quant_desk.core_transport`` 调用。当前承载的是
无状态、入参出参都可 JSON 化的能力；有状态服务（策略/风控/建议等）仍在
客户端进程内，待后续批次按同一信封迁移。
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from pydantic import BaseModel, Field

from ..backtest import sample_klines
from ..monitor import explain_alert

CORE_VERSION = "1.0"
CAPABILITIES = ("backtest.sample_klines", "monitor.explain_alert")


class SampleKlinesRequest(BaseModel):
    market: str = "USHA"
    code: str
    count: int = 250


class ExplainAlertRequest(BaseModel):
    alert: dict[str, Any] = Field(default_factory=dict)
    rule: dict[str, Any] | None = None
    stats: dict[str, Any] | None = None


def create_core_app() -> FastAPI:
    app = FastAPI(title="kkcore", version=CORE_VERSION)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "ok": True,
            "service": "kkcore",
            "version": CORE_VERSION,
            "capabilities": list(CAPABILITIES),
        }

    @app.post("/v1/backtest/sample-klines")
    def sample_klines_api(req: SampleKlinesRequest) -> dict[str, Any]:
        return {"ok": True, "result": sample_klines(req.market, req.code, req.count)}

    @app.post("/v1/monitor/explain-alert")
    def explain_alert_api(req: ExplainAlertRequest) -> dict[str, Any]:
        return {"ok": True, "result": explain_alert(req.alert, req.rule, req.stats)}

    return app


app = create_core_app()
