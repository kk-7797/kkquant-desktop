"""数据能力层请求模型（批次 C2：从 ``api/app.py`` 迁出）。

迁出的原因不是"文件太长"，而是循环依赖：``api.routers.data_capability`` 需要
这些 Pydantic 模型做请求体校验，而 ``api.app`` 又要导入路由。模型留在 app 里就会
``app → routers → app``；放到独立模块后两边都单向导入。

字段默认值与约束逐字保留——它们直接决定 FastAPI 生成的 422 结构与前端提示。
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class DataProbeReq(BaseModel):
    """P0 数据能力探测：默认探 kkdate 行情网关（历史键 fqgate 作兼容别名）。"""
    providers: list[str] = Field(default_factory=lambda: ["kkdate"])


class DataSyncReq(BaseModel):
    """P2 日线预暖：把标的灌进本地仓，断网回测才有数可读。"""
    symbols: list[str] = Field(default_factory=list)
    count: int = Field(default=250, ge=60, le=5000)
    adjust: str = Field(default="none", pattern="^(none|forward|backward)$")
    # 同步成功后就地增量派生涨停池，让能力矩阵/策略门禁不必等用户再点一次。
    auto_derive: bool = True


class DataImportReq(BaseModel):
    """P2b 文件导入：path 指向本机文件，mapping 是「标准字段 → 源列名」。"""
    path: str = Field(min_length=1)
    capability: str = Field(min_length=1)
    mapping: dict[str, str] | None = None
    name: str = ""


class DataDeriveReq(BaseModel):
    """P3a 派生：从本地日线仓生成画像/涨跌停池，可指定标的与回看根数。"""
    capability: str = Field(default="limit.pool", min_length=1)
    symbols: list[str] = Field(default_factory=list)
    count: int = Field(default=120, ge=2, le=2000)
    adjust: str = Field(default="all", pattern="^(none|forward|backward|all)$")
    as_of: str = ""
    persist: bool = True
    # 只补每个标的最新派生日期之后的新 K 线；首次/补历史时仍走 full。
    incremental: bool = False
