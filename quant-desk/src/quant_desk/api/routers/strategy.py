"""策略路由（批次 C2 第六刀：从 ``api/app.py`` 单刀抽出策略主体 + 衰减 + 资金分配）。

不切两刀的原因：``require_owned_strategy`` 是 18 个端点共用的 ``Depends`` 对象，
拆到两个 router 会让依赖身份不一致。

闭包处理：
- ``_state`` / ``_data_gate_on`` 延迟委托 ``api.app``；
- ``_recent_quality_events`` 是 create_app 内嵌函数，用 ``app.state`` 注入后调用；
- ``OwnerContext`` / ``get_owner_context`` 已迁到 ``api/context.py``，可直接 ``Depends``；
- ``_strategy_data_check`` / ``_enforce_data_gate`` 显式接收 ``app``，避免隐式闭包。

行为保持：状态机副作用（``/transition``、``/control``、``/rollback`` 的审计与运行实例改动）
顺序不变；云端链接只调既有 service，不新增出网路径。
"""
from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
from contextlib import suppress
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from ...backtest import BacktestUnavailable, run_backtest_with_factory, run_cross_section_backtest
from ...data import DataRegistry, DerivedCoverageError, attach_derived
from ...data.bundle import build_bundle
from ...data.gate import check_manifest
from ...data.manifest import normalize_manifest
from ...local import sync_pull
from ...local.guest_profile import audit as write_audit
from ...local.order_gate import audit_actor
from ...strategy import (
    TEMPLATES,
    AllocationService,
    DecayService,
    DraftClarifyError,
    DraftRequest,
    DraftSaveRequest,
    StrategyControlError,
    StrategyCreate,
    StrategyStateError,
    StrategyUpdate,
    build_draft,
    build_save_payload,
    check_sandbox,
    generate_from_template,
    make_strategy_factory,
)
from ...strategy.control import ControlCommand
from ...strategy.draft import AssumptionsMissing
from ..context import OwnerContext, get_owner_context
from ..schemas_strategy import StrategyControlRequest, StrategyGenerateRequest

router = APIRouter()
logger = logging.getLogger(__name__)


def _state(app, key):
    from ..app import _state as impl

    return impl(app, key)


def _data_gate_on(app):
    from ..app import _data_gate_on as impl

    return impl(app)


async def _backtest_klines(app, *args, **kwargs):
    from ..app import _backtest_klines as impl

    return await impl(app, *args, **kwargs)


def _cross_section_frames(app, *args, **kwargs):
    from ..app import _cross_section_frames as impl

    return impl(app, *args, **kwargs)

# --- 策略产品线（方案 4.5）---------------------------------------------

@router.get("/api/strategy")
async def strategy_list(request: Request, status: str | None = None,
                         tag: str | None = None,
                         owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    items = await _state(request.app, "strategy").list(
        status=status, tag=tag,
        owner_scope=owner.owner_scope, owner_id=owner.owner_id)
    return {"count": len(items), "items": [s.model_dump() for s in items]}

@router.post("/api/strategy")
async def strategy_create(request: Request, req: StrategyCreate,
                          owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    check = check_sandbox(req.code)
    if not check.passed:
        raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
    if not req.explanation:
        raise HTTPException(400, "必须提供 explanation（这条策略在赌什么）")
    s = await _state(request.app, "strategy").create(
        req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
    return s.model_dump()

@router.get("/api/strategy/templates")
async def strategy_templates(request: Request) -> dict[str, Any]:
    """内置策略模板列表（方案 4.5.1 模板填充模式）。"""
    return {
        "count": len(TEMPLATES),
        "templates": [
            {"name": m.name, "label": m.label,
             "description": m.description, "params": m.params}
            for m in TEMPLATES.values()
        ],
    }

@router.post("/api/strategy/generate")
async def strategy_generate(request: Request, req: StrategyGenerateRequest,
                            owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    """AI 生成策略（方案 4.5.1）。

    流程：生成代码 → 沙箱校验 → 自动回测 → 保存。
    返回策略 + 沙箱结果 + 回测结果。
    """

    # 1. 生成或获取代码
    if req.mode == "template":
        if not req.template:
            raise HTTPException(400, "template 模式必须指定 template")
        try:
            code, explanation = generate_from_template(req.template, req.params)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    else:
        if not req.code:
            raise HTTPException(400, "free 模式必须提供 code")
        code = req.code
        explanation = req.explanation

    # 2. 沙箱校验（导入白名单 + 危险调用 + 未来函数）
    sandbox = check_sandbox(code)
    if not sandbox.passed:
        return {
            "ok": False,
            "sandbox": sandbox.model_dump(),
            "strategy": None,
            "backtest": None,
            "error": f"沙箱校验失败：{'; '.join(sandbox.errors)}",
        }

    # 3. 保存策略
    create_req = StrategyCreate(
        name=req.name, description=req.description, code=code,
        params=req.params, explanation=explanation,
        tags=req.tags, source=req.source)
    strategy = await _state(request.app, "strategy").create(
        create_req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)

    # 4. 自动回测（可选）
    backtest_result: dict[str, Any] | None = None
    if req.auto_backtest:
        try:
            market_source, klines = await _backtest_klines(
                request.app, req.backtest_market, req.backtest_code,
                req.backtest_count, adjust="forward")
            factory = make_strategy_factory(code)
            auto_params = req.params if isinstance(req.params, dict) else {}
            backtest_result = await asyncio.to_thread(
                run_backtest_with_factory, klines, factory,
                strategy_name=req.name, cash=1_000_000.0,
                commission=0.0003, **auto_params)
            backtest_result = {**backtest_result, "market_source": market_source}
            await _state(request.app, "strategy").save_backtest(
                strategy.id, req.backtest_market, req.backtest_code,
                req.backtest_count, backtest_result,
                owner_scope=owner.owner_scope)
        except BacktestUnavailable as exc:
            backtest_result = {"error": str(exc)}
        except Exception as exc:
            backtest_result = {"error": f"回测失败：{exc}"}

    return {
        "ok": True,
        "sandbox": sandbox.model_dump(),
        "strategy": strategy.model_dump(),
        "backtest": backtest_result,
    }

@router.post("/api/strategy/draft")
async def strategy_draft(request: Request, req: DraftRequest) -> dict[str, Any]:
    """一句话 → 策略草稿（W5-2，本地确定性解析，不联网、不花钱）。

    认出意图才返回草稿；认不出返回 422 + 待澄清问题，不编一个策略糊弄。
    返回的 `assumptions` 里 `source=inferred` 的值是模型替用户做的决定，`missing` 是必须先补的。
    """
    try:
        draft = build_draft(req)
    except DraftClarifyError as exc:
        raise HTTPException(422, detail={
            "questions": exc.questions, "recognized": exc.recognized}) from exc
    return draft.model_dump()

@router.post("/api/strategy/draft/save")
async def strategy_draft_save(request: Request, req: DraftSaveRequest,
                              owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    """保存策略草稿：假设必填 + 代码必须过沙箱。

    两条 DoD 都在这里守：
    - 生成的策略 100% 过沙箱：即使客户端改过 code，也重新 `check_sandbox`，不过就不保存；
    - 未填假设不允许保存：六项假设任一为空 → 400，并把缺的项列出来。
    """
    try:
        payload = build_save_payload(req)
    except DraftClarifyError as exc:
        raise HTTPException(422, detail={
            "questions": exc.questions, "recognized": exc.recognized}) from exc
    except AssumptionsMissing as exc:
        raise HTTPException(400, detail={
            "missing": exc.missing,
            "message": f"未填假设不允许保存：{'、'.join(exc.labels)}",
        }) from exc

    if not payload.ok:
        return {
            "ok": False,
            "sandbox": payload.sandbox.model_dump(),
            "strategy": None,
            "missing": payload.missing,
            "error": payload.error,
        }

    # 假设跟着策略一起存：将来复核"当时基于什么假设回测的"不用另开表
    create_req = StrategyCreate(
        name=payload.name,
        description=req.description or req.prompt.strip(),
        code=payload.code,
        params=payload.params,
        explanation=payload.explanation,
        tags=req.tags,
        source=req.source,
    )
    strategy = await _state(request.app, "strategy").create(
        create_req, owner_scope=owner.owner_scope, owner_id=owner.owner_id)
    return {
        "ok": True,
        "sandbox": payload.sandbox.model_dump(),
        "strategy": strategy.model_dump(),
        "assumptions": payload.assumptions,
        "warnings": payload.warnings,
    }

async def require_owned_strategy(
        sid: str, request: Request, owner: OwnerContext = Depends(get_owner_context)) -> OwnerContext:
    """按 id 的读写入口统一校验策略归属。

    列表接口已经按归属过滤，详情/回测/删除/版本等入口若不校验，
    跨模式或跨账号拿到 id 就能读改别人的行（"列表看不到 ≠ 打不开"）。
    不一致统一按 404 返回，与"不存在"不可区分，避免被用来探测策略 id。
    """
    info = await _state(request.app, "strategy").get_owner(sid)
    if info is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    owner_scope, owner_id = info
    if (owner_scope != owner.owner_scope
            or (owner_scope == "PERSON" and owner_id != owner.owner_id)):
        raise HTTPException(404, f"策略 {sid} 不存在")
    return owner

@router.get("/api/strategy/{sid}")
async def strategy_detail(
        request: Request,
        sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    s = await _state(request.app, "strategy").get(sid)
    if s is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    versions = await _state(request.app, "strategy").list_versions(sid)
    backtests = await _state(request.app, "strategy").list_backtests(sid)
    return {"strategy": s.model_dump(),
            "versions": [v.model_dump() for v in versions],
            "backtests": [b.model_dump() for b in backtests]}

@router.put("/api/strategy/{sid}")
async def strategy_update(
        request: Request,
        sid: str, req: StrategyUpdate,
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    if req.code:
        check = check_sandbox(req.code)
        if not check.passed:
            raise HTTPException(400, f"沙箱校验失败：{'; '.join(check.errors)}")
    s = await _state(request.app, "strategy").update(sid, req)
    if s is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    return s.model_dump()

@router.post("/api/strategy/{sid}/cloud-link")
async def strategy_cloud_link(
        request: Request,
        sid: str, body: dict[str, Any],
        owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    """登记"这条本机策略已在云端有副本"（D3 转存前置的落状态半步）。

    上传本身由客户端在用户显式确认后调云端 `/quant/strategy` 完成，属 P3；
    这里只记账，作用是让 `run_target=cloud` 的准入条件有据可依——否则
    `storage_state` 永远停在 `local_only`，"先转存再跑"这道闸门形同虚设。

    安全修复(P2)：写入前校验策略归属，防止任意本机调用方伪造"已转云端"状态。
    """
    # 归属校验：目标策略必须属于当前调用方（与 advice/signal 写入口径一致）
    owner_info = await _state(request.app, "strategy").get_owner(sid)
    if owner_info is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    owner_scope, owner_id = owner_info
    if (owner_scope != owner.owner_scope
            or (owner_scope == "PERSON" and owner_id != owner.owner_id)):
        raise HTTPException(403, "无权登记该策略的云端转存状态")
    cloud_id = str(body.get("cloud_id") or "").strip()
    if not cloud_id:
        raise HTTPException(400, "cloud_id 必填：没有云端记录就不算转存")
    try:
        rev = int(body.get("rev") or 1)
    except (TypeError, ValueError):
        raise HTTPException(400, "rev 必须是整数") from None
    # P5：云端副本的 rev 已经比这次转存所基于的修订号高（别的设备推过 / 拉取记下过
    # 更高的 synced_rev）→ 不静默覆盖，转 F07 裁决（保存双方的版本信息）。
    current = await _state(request.app, "strategy").get(sid)
    if current is not None and current.storage_state == "cloud_linked" \
            and current.cloud_id == cloud_id:
        known_cloud_rev = max(
            int(getattr(current, "rev", 0) or 0),
            await asyncio.to_thread(sync_pull.synced_rev_of, request.app.state.adopt_db_path(),
                                    "strategy", sid, owner_scope, owner_id))
        if rev < known_cloud_rev:
            conflict_id = await asyncio.to_thread(
                sync_pull.add_conflict, request.app.state.adopt_db_path(),
                table="strategy", row_id=sid, kind="version",
                owner_scope=owner_scope, owner_id=owner_id,
                local_rev=rev, cloud_rev=known_cloud_rev,
                local_payload={"rev": rev, "cloud_id": cloud_id},
                cloud_payload={"rev": known_cloud_rev, "cloud_id": cloud_id})
            raise HTTPException(409, detail={
                "code": "SYNC_CONFLICT",
                "conflictId": conflict_id,
                "message": (f"云端副本已到 rev {known_cloud_rev}，本次转存基于 rev {rev}："
                            "不自动覆盖，请到同步冲突里裁决"),
            })
    s = await _state(request.app, "strategy").link_to_cloud(sid, cloud_id, rev)
    if s is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    return s.model_dump()

@router.post("/api/strategy/{sid}/cloud-unlink")
async def strategy_cloud_unlink(
        request: Request,
        sid: str,
        owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    """取消转存：本机策略退回 local_only，之后产生的成交不再上传云端。

    与 cloud-link 对称的归属校验：不允许任意本机调用方把别人的策略
    "取消转存"（那会让对方云端副本与本机记录脱钩）。

    **不删云端副本**：云端那份可能被网页端引用或在跑，删不删由用户在网页端定。
    同时把 ``run_target`` 回落 ``local``——云端副本没了，cloud 运行没有落点。
    """
    owner_info = await _state(request.app, "strategy").get_owner(sid)
    if owner_info is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    owner_scope, owner_id = owner_info
    if (owner_scope != owner.owner_scope
            or (owner_scope == "PERSON" and owner_id != owner.owner_id)):
        raise HTTPException(403, "无权取消该策略的云端转存状态")
    s = await _state(request.app, "strategy").unlink_from_cloud(sid)
    if s is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    return s.model_dump()

@router.post("/api/strategy/{sid}/transition")
async def strategy_transition(
        request: Request,
        sid: str, body: dict[str, Any],
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    new_status = body.get("status", "")
    try:
        s = await _state(request.app, "strategy").transition_status(sid, new_status)
    except StrategyStateError as exc:
        raise HTTPException(409, str(exc)) from exc
    _state(request.app, "hub").publish({
        "type": "strategy_status",
        "strategy_id": s.id,
        "name": s.name,
        "status": s.status,
    })
    return s.model_dump()

@router.post("/api/strategy/{sid}/control")
async def strategy_control_endpoint(
        sid: str, req: StrategyControlRequest, request: Request,
        owner: OwnerContext = Depends(get_owner_context)) -> dict[str, Any]:
    """路径 B：桌面代理调本机启停（T12）。

    STOP 只停信号/新委托，不平仓、不撤单；START 回 live 需信任 ≥ L3、
    风控未封且版本未变，否则降级 simulating（degraded=true）。
    """
    expected = os.environ.get("KK_LOCAL_TOKEN", "")
    # 远程控制开启时不允许"无 token 裸奔"；只绑 127.0.0.1 不足以作为鉴权。
    remote_enabled = os.environ.get("QD_REMOTE_CONTROL", "").lower() in (
        "1", "true", "yes", "on")
    if remote_enabled and not expected:
        raise HTTPException(
            503, detail={"code": "LOCAL_TOKEN_REQUIRED",
                         "message": "远程控制开启时必须配置 KK_LOCAL_TOKEN"})
    if expected:
        provided = request.headers.get("X-KK-Local-Token", "")
        if not hmac.compare_digest(provided, expected):
            raise HTTPException(401, "invalid local token")
    trust = await _state(request.app, "trust").status()
    try:
        result = await asyncio.to_thread(
            _state(request.app, "strategy_control").control, sid,
            ControlCommand(action=req.action,
                           idempotency_key=req.idempotency_key,
                           source=req.source, device_id=req.device_id),
            owner_scope=owner.owner_scope, owner_id=owner.owner_id,
            # V1 借用全局演练开关近似"风控被封"，接单策略风控后替换。
            trust_level=trust.current_level, risk_blocked=trust.dry_run)
    except StrategyControlError as exc:
        raise HTTPException(
            exc.status_code,
            detail={"code": exc.code, "message": exc.message}) from exc

    audit_target = json.dumps({
        "strategyId": sid, "source": req.source, "deviceId": req.device_id,
        "from": result["from"], "to": result["to"],
        "idempotencyKey": req.idempotency_key,
    }, ensure_ascii=False)
    try:
        write_audit(_state(request.app, "settings").data_dir / "quant_desk.sqlite3",
                    audit_actor(owner.owner_scope, owner.owner_id),
                    "strategy_control", audit_target)
    except Exception as exc:  # noqa: BLE001 - 审计写失败不能改变业务结论
        logger.warning("策略控制审计写入失败：%s", exc)

    _state(request.app, "hub").publish({
        "type": "strategy_status",
        "strategy_id": sid,
        "status": result["to"],
    })
    return result

@router.get("/api/strategy/{sid}/versions")
async def strategy_versions(
        request: Request,
        sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """版本历史（新→旧）。diff 卡的两个下拉就靠它。"""
    versions = await _state(request.app, "strategy").list_versions(sid)
    return {"count": len(versions), "items": [v.model_dump() for v in versions]}

@router.get("/api/strategy/{sid}/versions/diff")
async def strategy_versions_diff(request: Request, sid: str,
                                 from_version: int,
                                 to_version: int | None = None,
                                 _owner: OwnerContext = Depends(
                                     require_owned_strategy)) -> dict[str, Any]:
    """旧/新版本对照：参数逐项 + 假设逐项 + 代码行级。to_version 缺省为当前版本。"""
    diff = await _state(request.app, "strategy").diff_versions(sid, from_version, to_version)
    if diff is None:
        raise HTTPException(404, f"策略 {sid} 或指定版本不存在")
    return diff.model_dump()

@router.post("/api/strategy/{sid}/versions/rollback-items")
async def strategy_rollback_items(
        request: Request,
        sid: str, body: dict[str, Any],
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """逐项回滚到旧版本：只恢复选中项，生成新版本（不回写历史）。

    参数项回滚会按模板重新生成代码——策略代码里参数是写死的，只改 params 会让
    「界面显示 5/20、实际跑 10/60」静默错位。
    """
    from_version = int(body.get("from_version", 0))
    keys = [str(k) for k in (body.get("keys") or [])]
    result = await _state(request.app, "strategy").rollback_items(sid, from_version, keys)
    if not result.ok:
        raise HTTPException(400, detail={
            "error": result.error, "skipped": result.skipped,
            "restorable": result.sandbox.model_dump() if result.sandbox else None,
        })
    return result.model_dump()

async def _strategy_data_check(app, s, mode: str) -> dict[str, Any]:
    """体检一份策略契约；结果顺手记到 strategy_data_req 供排查。"""
    registry: DataRegistry = _state(app, "data_registry")
    matrix = await asyncio.to_thread(registry.matrix)
    result = check_manifest(
        s.data_requirements or {}, matrix, mode=mode,
        enabled=_data_gate_on(app),
        strategy_id=s.id, version=s.version,
        quality_events=app.state.recent_quality_events("inconsistent"))
    try:
        await asyncio.to_thread(
            _state(app, "strategy").store.record_requirement_check,
            s.id, s.version, result)
    except Exception as exc:  # noqa: BLE001 - 体检记账失败不改变结论
        logger.debug("数据体检结果落库失败：%s", exc)
    return result

async def _enforce_data_gate(app, s, mode: str) -> dict[str, Any]:
    """门禁开启且必需数据缺失 → 409，带完整体检结果供前端展示。"""
    check = await _strategy_data_check(app, s, mode)
    if check.get("blocked"):
        raise HTTPException(409, detail={
            "code": "DATA_GATE_BLOCKED",
            "message": check.get("summary") or "必需数据缺失，策略无法安全运行",
            "dataCheck": check,
        })
    return check

@router.get("/api/strategy/{sid}/data-check")
async def strategy_data_check(
        request: Request,
        sid: str, mode: str = "backtest",
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """回测/启动前体检：契约要求的能力当前有没有来源、缺了怎么办。"""
    s = await _state(request.app, "strategy").get(sid)
    if s is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    return await _strategy_data_check(request.app, s, mode)

@router.put("/api/strategy/{sid}/data-requirements")
async def strategy_data_requirements(
        request: Request,
        sid: str, body: dict[str, Any],
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """声明/修改策略的数据契约。

    body 可以是契约本身，也可以是 ``{"manifest": {...}}``；
    传 ``{}`` 表示回到默认推断（只依赖日线）。
    """
    s = await _state(request.app, "strategy").get(sid)
    if s is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    raw = body.get("manifest") if isinstance(body.get("manifest"), dict) else body
    manifest = normalize_manifest(raw, params=s.params)
    updated = await _state(request.app, "strategy").update(
        sid, StrategyUpdate(data_requirements=manifest))
    if updated is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    return {
        "strategy": updated.model_dump(),
        "dataCheck": await _strategy_data_check(request.app, updated, "backtest"),
    }

@router.post("/api/strategy/{sid}/backtest/run")
async def strategy_backtest_run(request: Request, sid: str, body: dict[str, Any],
                                owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """对已存策略跑一次回测并落库（W5-4 解释回测的前置）。

    行情源不可用时回 200 + `ok=false` + `error`，不假装有结果。
    """
    s = await _state(request.app, "strategy").get(sid)
    if s is None:
        raise HTTPException(404, f"策略 {sid} 不存在")
    manifest = s.data_requirements or {}
    is_cross = bool(manifest.get("crossSection"))
    data_check = await _enforce_data_gate(request.app, s, "backtest")
    market = str(body.get("market") or "USHA")
    code = str(body.get("code") or ((s.params or {}).get("assumptions") or {}).get("symbol") or "")
    count = int(body.get("count") or 250)

    async def record_failure(error: str, fail_code: str = "") -> None:
        """B9：失败也落一条历史（带原因+参数），历史区不再空着没有下一步。
        落库失败不能覆盖原始错误，所以这里吞掉自己的异常。"""
        # 审计落库失败不影响用户看到的错误，这里只吞自己的异常
        with suppress(Exception):
            await _state(request.app, "strategy").save_backtest(
                sid, market, fail_code, count,
                {"status": "failed", "error": error,
                 "params": {"code": fail_code, "count": count, "market": market}},
                owner_scope=owner.owner_scope)

    if not code and not is_cross:
        err = "缺少标的代码：策略假设里没有 symbol，请求里也没给 code"
        await record_failure(err)
        raise HTTPException(400, err)
    cash = float(body.get("cash") or 1_000_000.0)
    commission = float(body.get("commission") or 0.0003)
    # 策略参数：历史上这里只读 market/code/count/cash/commission，
    # 前端「参数」传了也不生效（fast/slow 一律用策略默认值）。这里原样透传给
    # 策略工厂（`factory(bt, **params)` → 覆盖 bt.Strategy.params）。
    raw_params = body.get("params")
    params: dict[str, Any] = {}
    if isinstance(raw_params, dict):
        for key, value in raw_params.items():
            name = str(key).strip()
            if not name or not name.isidentifier():
                continue
            if isinstance(value, str):
                text = value.strip()
                try:
                    value = int(text)
                except ValueError:
                    with suppress(ValueError):
                        value = float(text)
            params[name] = value
    try:
        factory = make_strategy_factory(s.code)
        if is_cross:
            frames, adjust = await asyncio.to_thread(
                _cross_section_frames, request.app, manifest, count, code=code)
            if len(frames) < 2:
                err = (f"横截面回测至少需要 2 个标的的本地日线（{adjust}），"
                       f"当前只有 {len(frames)} 个：先到设置页同步这些标的的日线")
                await record_failure(err, "DATA_UNIVERSE_EMPTY")
                return {"ok": False, "backtest": None, "backtest_id": None,
                        "market_source": None, "error": err}
            code = code or next(iter(frames))
            market_source = "local_store"
            report = await asyncio.to_thread(
                run_cross_section_backtest, frames, factory,
                strategy_name=s.name, cash=cash, commission=commission,
                **params)
            report = {**report, "market_source": market_source,
                      "params": params, "adjust": adjust}
        else:
            market_source, klines = await _backtest_klines(
                request.app, market, code, count, adjust="forward")
            if klines:
                bundle = attach_derived(
                    build_bundle(manifest, klines,
                                 source=market_source),
                    _state(request.app, "data_store"), code,
                    required=manifest.get("required") or [],
                    optional=manifest.get("optional") or [])
                klines = bundle.bars
            report = await asyncio.to_thread(
                run_backtest_with_factory, klines, factory,
                strategy_name=s.name, cash=cash, commission=commission,
                **params)
            report = {**report, "market_source": market_source,
                      "params": params}
    except DerivedCoverageError as exc:
        await record_failure(str(exc), "DATA_DERIVED_MISSING")
        return {"ok": False, "backtest": None, "backtest_id": None,
                "market_source": None, "error": str(exc)}
    except BacktestUnavailable as exc:
        await record_failure(str(exc), code)
        return {"ok": False, "backtest": None, "backtest_id": None,
                "market_source": None, "error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - 回测失败按错误回给前端
        err = f"回测失败：{exc}"
        await record_failure(err, code)
        return {"ok": False, "backtest": None, "backtest_id": None,
                "market_source": None, "error": err}
    bt = await _state(request.app, "strategy").save_backtest(
        sid, market, code, count, report, owner_scope=owner.owner_scope)
    return {"ok": True, "backtest_id": bt.id, "backtest": report,
            "market_source": market_source, "code": code, "error": None,
            "data_check": data_check}

@router.post("/api/strategy/{sid}/explain")
async def strategy_explain(
        request: Request,
        sid: str, body: dict[str, Any],
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """解释一次回测（W5-4）。DoD：解释里的每个数字都能在报告里找到同值。

    `verification.unverified` 非空即表示有一条数字对不上报告——这是 bug，不是文案问题。
    """
    explanation = await _state(request.app, "strategy").explain_backtest(
        sid, body.get("backtest_id"))
    if explanation is None:
        raise HTTPException(404, f"策略 {sid} 还没有可解释的回测（先跑一次回测）")
    return explanation.model_dump()

@router.post("/api/strategy/{sid}/rollback")
async def strategy_rollback(
        request: Request,
        sid: str, body: dict[str, Any],
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    version = int(body.get("version", 0))
    s = await _state(request.app, "strategy").rollback(sid, version)
    if s is None:
        raise HTTPException(404, f"版本 {version} 不存在")
    return s.model_dump()

@router.delete("/api/strategy/{sid}")
async def strategy_delete(
        request: Request,
        sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    ok = await _state(request.app, "strategy").delete(sid)
    if not ok:
        raise HTTPException(404, f"策略 {sid} 不存在")
    return {"deleted": sid}

@router.get("/api/strategy/{sid}/backtest")
async def strategy_backtests(
        request: Request,
        sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    bts = await _state(request.app, "strategy").list_backtests(sid)
    return {"count": len(bts), "items": [b.model_dump() for b in bts]}


# --- 策略衰减监控（方案 4.8）--------------------------------------------

@router.get("/api/strategy/{sid}/decay")
async def strategy_decay(
        request: Request,
        sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """策略衰减监控指标与状态（方案 4.8）。

    5 项指标：滚动胜率/回撤/夏普/连亏天数/信号量异常。
    三级处置：黄（推送）/橙（自动暂停）/红（自动停用）。
    不可关闭，只能调阈值。
    """
    status = await _state(request.app, "decay").evaluate(sid)
    return {
        "strategy_id": sid,
        "overall_level": status.overall_level,
        "action": status.action,
        "action_reason": status.action_reason,
        "can_disable": status.can_disable,
        "metrics": [m.__dict__ for m in status.metrics],
    }

@router.post("/api/strategy/{sid}/decay/evaluate")
async def strategy_decay_evaluate(
        request: Request,
        sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """手动触发衰减评估并执行自动处置（橙→暂停，红→停用）。"""
    decay: DecayService = _state(request.app, "decay")
    status = await decay.evaluate(sid)
    action_result = ""
    if status.action in ("pause", "stop"):
        action_result = await decay.apply_action(status)
        # 自动处置会改策略状态，推送给前端
        _state(request.app, "hub").publish({
            "type": "strategy_status",
            "strategy_id": sid,
            "status": "stopped",
            "decay_action": status.action,
            "decay_reason": status.action_reason,
        })
    return {
        "strategy_id": sid,
        "overall_level": status.overall_level,
        "action": status.action,
        "action_reason": status.action_reason,
        "action_result": action_result,
        "metrics": [m.__dict__ for m in status.metrics],
    }


# --- 策略资金分配（方案 4.5.7）-----------------------------------------

@router.get("/api/allocation")
async def allocation_summary(request: Request) -> dict[str, Any]:
    """资金分配总览：总资金、默认方法、各策略的分配与可用额度。"""
    svc: AllocationService = _state(request.app, "allocation")
    return svc.summary()

@router.get("/api/strategy/{sid}/allocation")
async def allocation_get(
        request: Request,
        sid: str, _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """获取单个策略的资金分配配置。"""
    svc: AllocationService = _state(request.app, "allocation")
    sa = svc.get_allocation(sid)
    if sa is None:
        return {"strategy_id": sid, "configured": False,
                "available": svc.get_available_capital(sid)}
    return {
        "strategy_id": sid,
        "configured": True,
        "method": sa.method,
        "fixed_capital": sa.fixed_capital,
        "weight": sa.weight,
        "used_capital": sa.used_capital,
        "available": svc.get_available_capital(sid),
    }

@router.put("/api/strategy/{sid}/allocation")
async def allocation_set(
        request: Request,
        sid: str, body: dict[str, Any],
        _owner: OwnerContext = Depends(require_owned_strategy)) -> dict[str, Any]:
    """设置策略资金分配。

    method: equal（等权）/ sharpe（按夏普加权）/ risk_parity（风险平价）/ fixed（固定上限）
    fixed_capital: fixed 模式下的固定资金上限
    weight: 权重（equal/sharpe/risk_parity 用）
    """
    svc: AllocationService = _state(request.app, "allocation")
    method = str(body.get("method", "equal"))
    if method not in ("equal", "sharpe", "risk_parity", "fixed"):
        raise HTTPException(400, "method 必须是 equal/sharpe/risk_parity/fixed")
    try:
        sa = svc.set_strategy_allocation(
            sid, method=method,
            fixed_capital=float(body.get("fixed_capital", 0.0) or 0.0),
            weight=float(body.get("weight", 1.0) or 1.0))
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, f"参数错误：{exc}") from exc
    return {
        "strategy_id": sid,
        "method": sa.method,
        "fixed_capital": sa.fixed_capital,
        "weight": sa.weight,
        "available": svc.get_available_capital(sid),
    }

@router.post("/api/allocation/reset-daily")
async def allocation_reset_daily(request: Request) -> dict[str, Any]:
    """每日重置各策略已用资金（由定时任务或人工触发）。"""
    svc: AllocationService = _state(request.app, "allocation")
    svc.reset_daily_usage()
    return {"reset": True}

