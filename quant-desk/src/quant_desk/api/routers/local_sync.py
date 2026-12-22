"""本机引擎 · 云端增量拉取路由（批次 C2：从 ``api/app.py`` 抽出）。

方向固定（C-02）：云端 /quant/sync/changes 由桌面端取，再交给本机应用；
本机引擎不出网，也不接受云端回连 127.0.0.1。

抽离原则：只搬路由，不改行为——状态码、返回结构、审计写入点与原实现逐一对应。
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from ...local import sync_pull
from ...local.guest_profile import audit as write_audit
from ...local.order_gate import audit_actor
from ...local.receipt import find_in_rows, resolve_order_truth
from ...local.scope import sanitize_owner_id, storage_scope
from ...local.sync_outbox import EVENT_ORDER_CANCELLED, SyncOutboxStore

router = APIRouter()
logger = logging.getLogger(__name__)


def _owner(request: Request):
    """延迟导入避免 ``api.app`` ↔ ``api.routers`` 循环。"""
    from ..app import get_owner_context

    return get_owner_context(request)


def _adopt_path(request: Request):
    """归属库路径由 ``create_app`` 注入到 ``app.state``，路由侧不持有闭包。"""
    return request.app.state.adopt_db_path()


# ---------------- 云端增量拉取与应用（P4 / IF-11 的本机落点） ----------------
# 方向固定（C-02）：云端 /quant/sync/changes 由桌面端取，再交给本机应用；
# 本机引擎不出网，也不接受云端回连 127.0.0.1。

@router.get("/api/local/sync/cursor")
async def sync_cursor_get(request: Request, stream: str = "advice") -> dict[str, Any]:
    """读本流游标（6.2.6.2 第 1 步）。游标按 owner 隔离，跨账号不共用。"""
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    if stream not in sync_pull.STREAMS:
        raise HTTPException(400, "未知 stream")
    last_seq = await asyncio.to_thread(
        sync_pull.cursor_of, _adopt_path(request), stream,
        owner_scope=scope, owner_id=owner_id)
    return {"stream": stream, "lastSeq": last_seq}

@router.post("/api/local/sync/apply")
async def sync_apply(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """应用一页云端变更：只写同步元数据与冲突，不动业务行（C-04）。

    整页在一个事务里应用，成功才推进游标；失败整体回滚、保持原 ``last_seq``，
    重放同一 seq 命中 ``server_seq`` 去重（AC-10）。
    """
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    stream = str(payload.get("stream") or "")
    if stream not in sync_pull.STREAMS:
        raise HTTPException(400, "未知 stream")
    items = payload.get("items")
    if not isinstance(items, list):
        raise HTTPException(400, "items 必须是数组")
    try:
        next_seq = int(payload.get("nextSeq") or 0)
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, "nextSeq 必须是整数") from exc
    result = await asyncio.to_thread(
        sync_pull.apply_changes, _adopt_path(request), stream=stream, items=items,
        next_seq=next_seq, owner_scope=scope, owner_id=owner_id)
    if result["conflicts"]:
        try:
            write_audit(_adopt_path(request), audit_actor(scope, owner_id),
                        "sync_conflict", f"{stream} 新增 {result['conflicts']} 条冲突")
        except Exception as exc:   # noqa: BLE001 - 审计失败不改应用结果
            logger.warning("拉取冲突审计写入失败：%s", exc)
    return {"ok": True, **result}

@router.get("/api/local/sync/conflicts")
async def sync_conflicts(request: Request, include_resolved: int = 0) -> dict[str, Any]:
    """当前归属内可见的冲突（6.2.7.9：未解决的要计入状态卡，不能隐藏）。"""
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    rows = await asyncio.to_thread(
        sync_pull.list_conflicts, _adopt_path(request), owner_scope=scope,
        owner_id=owner_id, include_resolved=bool(include_resolved))
    return {"items": rows, "total": len(rows)}

@router.post("/api/local/sync/conflicts/{conflict_id}/resolve")
async def sync_conflict_resolve(request: Request, conflict_id: str,
                                payload: dict[str, Any]) -> dict[str, Any]:
    """裁决一条冲突（保留本地 / 使用云端 / 另存副本），每次只处理一条并写审计。"""
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    resolution = str((payload or {}).get("resolution") or "")
    if resolution not in sync_pull.SYNC_RESOLUTIONS:
        raise HTTPException(400, "resolution 不在允许集合内")
    try:
        result = await asyncio.to_thread(
            sync_pull.resolve_conflict, _adopt_path(request), conflict_id, resolution,
            owner_scope=scope, owner_id=owner_id, resolved_by=scope or "local")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    try:
        write_audit(_adopt_path(request), audit_actor(scope, owner_id),
                    "sync_resolve", f"{conflict_id} {resolution}")
    except Exception as exc:   # noqa: BLE001
        logger.warning("裁决审计写入失败：%s", exc)
    return {**result, "conflicts": await asyncio.to_thread(
        sync_pull.count_conflicts, _adopt_path(request),
        owner_scope=scope, owner_id=owner_id)}



# --- 出箱（outbox）相关：复用 create_app 的运行时与券商客户端 -------------------
# 这两个都是 ``create_app`` 里的模块级/闭包依赖，路由侧只做延迟委托，
# 不复制实现，保证「查哪只券商、状态怎么取」只有一处定义。

def _state(app, key):
    from ..app import _state as impl

    return impl(app, key)


def _read_client(app, channel):
    from ..app import _read_client as impl

    return impl(app, channel)


# ==================== 本机 outbox（双模式账本同步） ====================

# --- 本地 outbox 状态（双模式账本同步）---------------------------------
# 纯本地查询，不补传、不出网——单机模式也能看"有多少笔待补传"。
# 真正的补传由在线模式的独立组件消费 /api/local/sync-outbox/pending。

@router.get("/api/local/sync-outbox/stats")
async def sync_outbox_stats(request: Request, business: int = 0,
                            order: int = 0,
                            linked_strategy_ids: str | None = None) -> dict[str, Any]:
    """补传队列计数。``order=1`` 只数成交回执、``business=1`` 只数业务事件——
    两条通路的进度分开显示，混在一起会把"建议改状态"误报成"成交待补传"。

    ``linked_strategy_ids``（逗号分隔，v11 数据域）：用于拆出"仅本机"条数。
    不传该参数时 ``local_only`` 恒为 0，调用方不关心数据域时语义不变；
    传空串表示"一条策略都没转存"，此时全部 pending 都是仅本机。
    """
    owner = _owner(request)
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    linked = None if linked_strategy_ids is None else [
        s for s in linked_strategy_ids.split(",") if s.strip()
    ]
    result = store.stats(owner_scope=storage_scope(owner.owner_scope),
                         owner_id=sanitize_owner_id(owner.owner_id),
                         order_only=bool(order),
                         business_only=bool(business) and not bool(order),
                         linked_strategy_ids=linked)
    # 冲突数不分成交/业务口径：它属于下行通道，状态卡要能一直看到未解决数
    try:
        result["conflicts"] = await asyncio.to_thread(
            sync_pull.count_conflicts, _adopt_path(request),
            owner_scope=storage_scope(owner.owner_scope),
            owner_id=sanitize_owner_id(owner.owner_id))
    except Exception:   # noqa: BLE001 - 统计失败不影响 outbox 主口径
        result["conflicts"] = 0
    return result

@router.get("/api/local/sync-outbox/pending")
async def sync_outbox_pending(request: Request, limit: int = 100,
                              ready: int = 0, include_skipped: int = 0,
                              include_blocked: int = 0,
                              business: int = 0, order: int = 0,
                              strategy_ids: str | None = None) -> dict[str, Any]:
    """待补传明细。``ready=1`` 只给退避窗口已到期的（补传通路用）。

    明细展示走默认全量：否则"失败 3 笔"的计数会因为窗口内不可见而对不上列表。
    ``include_skipped=1`` 额外带出已跳过的行（补传通路永远不带）；
    ``include_blocked=1`` 额外带出被阻塞的行（403 归属错配，等人工解除）。
    ``order=1`` 只给成交回执（``business=1`` 只给业务事件）：两条补传通路的
    请求体契约不同，混在一批里发出去会被云端整批拒。
    ``strategy_ids``（逗号分隔）是补传白名单：只返回这些策略的回执；
    传空串 = 没有策略可上传，直接返回空（数据域隔离的硬边界）。
    """
    owner = _owner(request)
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    only = None if strategy_ids is None else [
        s for s in strategy_ids.split(",") if s.strip()
    ]
    rows = store.pending(owner_scope=storage_scope(owner.owner_scope),
                         owner_id=sanitize_owner_id(owner.owner_id),
                         limit=limit, ready_only=bool(ready),
                         include_skipped=bool(include_skipped),
                         include_blocked=bool(include_blocked),
                         business_only=bool(business) and not bool(order),
                         order_only=bool(order),
                         strategy_ids=only)
    return {"items": rows, "count": len(rows)}

@router.post("/api/local/sync-outbox/refresh")
async def sync_outbox_refresh(request: Request, limit: int = 100) -> dict[str, Any]:
    """补传前刷新成交真值：对本账号 pending 事件逐笔查券商，回填 state/成交价量。

    只查本机交易通道（FQGate/guling），不访问云端——单机零出网约束不变。
    查不到的单保持 submitted_unconfirmed（绝不猜成"没成交"），下次刷新再试。
    """
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    rows = store.pending(owner_scope=scope, owner_id=owner_id, limit=limit)
    refreshed = 0
    filled = 0
    for row in rows:
        # 撤单事件的 state=cancelled 来自成功的撤单调用，是权威状态；
        # 不能用 query_order(wanted=0) 的回执覆盖——那会把撤单误判成 partially_filled。
        if row["event_type"] == EVENT_ORDER_CANCELLED:
            continue
        coid = row["client_order_id"]
        channel = row["channel"] or "guling"
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, ValueError):
            payload = {}
        wanted = int(payload.get("qty") or 0)
        try:
            client = _read_client(request.app, channel)
            result = (await client.query_order(client_order_id=coid)).as_dict()
            broker_payload = result.get("data") if result.get("ok") else None
            unconfirmed = bool(result.get("unconfirmed"))
            broker_error = None if unconfirmed or result.get("ok") else str(
                result.get("message") or result.get("code") or "查询失败")
            truth = resolve_order_truth(
                broker_payload, client_order_id=coid, wanted_qty=wanted,
                request_unconfirmed=unconfirmed, broker_error=broker_error)

            # fqgate 的 query_order 只查"在飞委托"(cmd_qu_weituo)，已成交单会从
            # 列表消失、matched=[] 但仍 ok=True——必须额外查成交明细(cmd_qu_chengjiao)。
            # 两个来源都试：任一命中且是成交终态就采用，绝不把"在飞查不到"当成没成交。
            if channel == "kktrade" and truth["state"] not in ("filled", "partially_filled"):
                try:
                    f = (await client.orders_filled()).as_dict()
                    if f.get("ok") and f.get("data") is not None:
                        fill_row = find_in_rows(f.get("data"), coid)
                        if fill_row is not None:
                            fill_truth = resolve_order_truth(
                                {"list": [fill_row]}, client_order_id=coid,
                                wanted_qty=wanted)
                            # 成交明细命中优先（它是真值；在飞委托只是缓存快照）
                            if fill_truth["state"] in ("filled", "partially_filled"):
                                truth = fill_truth
                except Exception:  # noqa: BLE001 - 成交明细查询失败保留在飞结果
                    logger.debug("outbox 成交明细查询失败 coid=%s", coid)
            if truth["found"]:
                patch = {
                    "state": truth["state"],
                    "fill_price": truth["avg_price"],
                    "fill_qty": truth["filled_qty"],
                    "truth_as_of": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
                }
                if store.update_payload(row["id"], patch):
                    refreshed += 1
                if truth["state"] in ("filled", "partially_filled"):
                    filled += 1
        except Exception as exc:  # noqa: BLE001 - 单笔查询失败不影响整批刷新
            logger.debug("outbox 刷新单笔失败 coid=%s：%s", coid, exc)
    return {"scanned": len(rows), "refreshed": refreshed, "filled": filled}

@router.post("/api/local/sync-outbox/ack")
async def sync_outbox_ack(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """前端把已成功补传到 Java 的 entryId 回传确认，标记本地 outbox 已同步。

    只接受属于当前 owner 的 entryId——防止 A 账号 ack 掉 B 账号的待补传项。
    """
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    ids = payload.get("entry_ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        raise HTTPException(400, "entry_ids 必须是数组")
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    conn_ids = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                                limit=10000)}
    confirmed = 0
    for entry_id in ids:
        if entry_id in conn_ids and store.mark_synced(str(entry_id)):
            confirmed += 1
    return {"confirmed": confirmed, "requested": len(ids)}

@router.post("/api/local/sync-outbox/fail")
async def sync_outbox_fail(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """补传失败回写：attempts+1 并按指数退避写 next_retry_at（1/3/9/27/60 分钟）。

    云端不可达时前端无从 ack，只能把"这批没进账本"回报给本地队列；没有这一步
    失败计数永远是 0、退避也无从谈起（此前 mark_failed 只在测试里被调用）。
    只接受属于当前 owner 的 entryId，与 ack 同款校验。

    ``http_status=403``（或 ``error_code=OWNER_MISMATCH``）走阻塞分支：
    归属/租户错配不会因等待自愈，记失败只会让在线窗口每 3 分钟重推同一批、
    污染失败计数，因此置 blocked、不累加 attempts、不退避，等人工解除。

    ``retry_after``（秒）来自云端 Retry-After：与本地指数退避取较大者，
    429/503 要求"X 秒后再来"时不会按 1 分钟硬撞。
    """
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    ids = payload.get("entry_ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        raise HTTPException(400, "entry_ids 必须是数组")
    error = str(payload.get("error") or "补传失败")
    status = int(payload.get("http_status") or 0)
    code = str(payload.get("error_code") or "")
    try:
        retry_after = int(payload.get("retry_after") or 0) or None
    except (TypeError, ValueError):
        retry_after = None
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    mine = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                           limit=10000)}
    hit = [str(i) for i in ids if str(i) in mine]
    if status == 403 or code == "OWNER_MISMATCH":
        blocked = await asyncio.to_thread(store.mark_blocked, hit, error)
        return {"blocked": blocked, "marked": 0, "requested": len(ids),
                **store.stats(owner_scope=scope, owner_id=owner_id)}
    marked = await asyncio.to_thread(store.mark_failed_many, hit, error, retry_after)
    return {"marked": marked, "requested": len(ids),
            **store.stats(owner_scope=scope, owner_id=owner_id)}

@router.post("/api/local/sync-outbox/unblock")
async def sync_outbox_unblock(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """解除阻塞（IF-16）：blocked 态的唯一出口，纯本机动作，云端不参与。

    只接受属于当前 owner 的 entryId——否则会出现 A 账号替 B 账号解除阻塞、
    把他人待补传队列放回重试路径。解除只清状态位，不触发立即推送：真正入账
    仍要等下一轮取批被云端接受，避免一次点击把整批被拒事件重推一遍。
    未阻塞的行返回在 ``skipped`` 里（幂等：重复调用不报错）。
    """
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    ids = payload.get("entry_ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        raise HTTPException(400, "entry_ids 必须是数组")
    reason = str(payload.get("reason") or "")
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    rows = store.pending(owner_scope=scope, owner_id=owner_id, limit=10000,
                         include_skipped=True, include_blocked=True)
    blocked_ids = {r["id"] for r in rows if r["blocked_reason"]}
    hit = [str(i) for i in ids if str(i) in blocked_ids]
    # 字段名不能叫 skipped：stats 里也有 skipped（"手动跳过"计数），
    # 展开时会互相覆盖，前端会看到一个 0 而不是"被忽略的 id 列表"。
    not_blocked = [str(i) for i in ids if str(i) not in blocked_ids]
    unblocked = await asyncio.to_thread(store.unblock, hit)
    if hit:
        try:
            write_audit(_adopt_path(request), audit_actor(scope, owner_id),
                        "unblock", f"{len(hit)} entries {reason[:80]}")
        except Exception as exc:   # noqa: BLE001 - 审计写失败不改解除结果
            logger.warning("解除阻塞审计写入失败：%s", exc)
    return {"ok": True, "unblocked": unblocked, "not_blocked": not_blocked,
            "requested": len(ids),
            **store.stats(owner_scope=scope, owner_id=owner_id)}


@router.post("/api/local/sync-outbox/skip")
async def sync_outbox_skip(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """跳过若干条：确实无法入账的脏回执不再参与每轮重试，失败计数不再被刷高。

    只接受属于当前 owner 的 entryId；skip_reason 留痕，前端可一键恢复。
    """
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    ids = payload.get("entry_ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        raise HTTPException(400, "entry_ids 必须是数组")
    reason = str(payload.get("reason") or "用户跳过")
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    mine = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                           limit=10000, include_skipped=True)}
    hit = [str(i) for i in ids if str(i) in mine]
    skipped = await asyncio.to_thread(store.mark_skipped, hit, reason)
    return {"skipped": skipped, "requested": len(ids),
            **store.stats(owner_scope=scope, owner_id=owner_id)}

@router.post("/api/local/sync-outbox/unskip")
async def sync_outbox_unskip(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """恢复被跳过的条目：回到普通待补传，下一轮补传就会带上。"""
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    ids = payload.get("entry_ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list):
        raise HTTPException(400, "entry_ids 必须是数组")
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    mine = {r["id"] for r in store.pending(owner_scope=scope, owner_id=owner_id,
                                           limit=10000, include_skipped=True)}
    hit = [str(i) for i in ids if str(i) in mine]
    restored = await asyncio.to_thread(store.unskip, hit)
    return {"restored": restored, "requested": len(ids),
            **store.stats(owner_scope=scope, owner_id=owner_id)}

@router.post("/api/local/sync-outbox/purge-synced")
async def sync_outbox_purge_synced(request: Request, retention_days: int = 30,
                                   keep_latest: int = 2000) -> dict[str, Any]:
    """清理已同步的 outbox 历史（不碰待补传事件，只清当前账号的行）。

    桌面端长期在线会不断 ack，``synced_at`` 非空的行只增不减。补传成功后由前端
    顺带调用；纯本地 housekeeping，不出网。owner 隔离与 ack/fail 同款——
    A 账号触发清理不动 B 账号的本地追溯窗口。
    """
    owner = _owner(request)
    scope = storage_scope(owner.owner_scope)
    owner_id = sanitize_owner_id(owner.owner_id)
    store: SyncOutboxStore = _state(request.app, "sync_outbox")
    deleted = await asyncio.to_thread(
        store.purge_synced, retention_days=retention_days, keep_latest=keep_latest,
        owner_scope=scope, owner_id=owner_id)
    return {"deleted": deleted,
            **store.stats(owner_scope=scope, owner_id=owner_id)}

