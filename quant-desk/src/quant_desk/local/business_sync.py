"""业务事件上云桥：把本机业务行的变化写进 outbox（只写不发）。

为什么不在各业务 Store 里直接写 outbox：
- 建议/预警由引擎内部写（monitor 定时任务、AI 建议、人工裁决都会改行），
  只在 API 层埋点必然漏掉后台产生的那些；
- 但让每个 Store 直接依赖 ``SyncOutboxStore`` 又会把存储层耦成一个网。

所以走"回调"：Store 只在自己写完一行后调 ``on_change(table, op, row)``，
本模块负责三件事——**只推登录态（PERSON）**（单机/游客零出网）、
**把行序列化成快照**、**失败不外抛**（同步是旁路，绝不能反过来把主业务写坏）。

云端契约见 mobile-sync.ts：`table ∈ advice/alert/review/memory/risk`、
`op ∈ upsert/delete`，归属一律由 token 派生，本模块不往 payload 里塞任何
owner 字段（否则会被云端 403 拒掉整批）。
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from .sync_outbox import SyncOutboxStore

logger = logging.getLogger(__name__)

__all__ = ["BUSINESS_TABLES", "BusinessSyncBridge"]

# 与云端 /quant/mobile/sync/batch 的 table 取值域保持一致
BUSINESS_TABLES = ("advice", "alert", "review", "memory", "risk")


class BusinessSyncBridge:
    """把业务行变化翻译成 outbox 变更事件。"""

    def __init__(self, outbox: SyncOutboxStore) -> None:
        self._outbox = outbox

    def emit_row(self, table: str, op: str, row: Mapping[str, Any],
                 *, owner_scope: str = "", owner_id: str = "") -> bool:
        """按行快照入队。

        归属优先取行自己的 ``owner_scope/owner_id``（行是权威）——Store 改动
        一行时未必带着"当前登录态"，让调用方传反而更容易传错。
        """
        if table not in BUSINESS_TABLES:
            logger.warning("忽略未登记的业务表变更：%s", table)
            return False
        rid = str(row.get("id") or "").strip()
        if not rid:
            logger.warning("业务事件缺少 id，跳过：%s", table)
            return False
        scope = str(row.get("owner_scope") or owner_scope or "GUEST")
        oid = str(row.get("owner_id") or owner_id or "")
        if not self._should_push(scope, oid):
            return False
        payload = _snapshot(row)
        try:
            return self._outbox.enqueue_change(
                table_name=table, row_id=rid, op=op, payload=payload,
                owner_scope=scope, owner_id=oid)
        except Exception as exc:   # noqa: BLE001 - 同步是旁路，不能回滚业务写
            logger.warning("业务事件入队失败（%s/%s）：%s", table, rid, exc)
            return False

    def emit_delete(self, table: str, row_id: str, *,
                    owner_scope: str = "", owner_id: str = "") -> bool:
        """删除只留标记（tombstone）：payload 里带 ``_deleted`` 便于云端与拉取侧识别。"""
        if table not in BUSINESS_TABLES:
            return False
        if not self._should_push(owner_scope, owner_id):
            return False
        try:
            return self._outbox.enqueue_change(
                table_name=table, row_id=row_id, op="delete",
                payload={"_deleted": True, "id": row_id},
                owner_scope=owner_scope, owner_id=owner_id)
        except Exception as exc:   # noqa: BLE001
            logger.warning("删除事件入队失败（%s/%s）：%s", table, row_id, exc)
            return False

    @staticmethod
    def _should_push(scope: str, owner_id: str) -> bool:
        """只推登录态：GUEST（单机/游客）行留在本机，随 P6 转存再决定去留。"""
        return scope == "PERSON" and bool(owner_id)


def _snapshot(row: Mapping[str, Any]) -> dict[str, Any]:
    """行 → 可 JSON 的扁平快照；剔除归属字段（云端由 token 派生归属）。"""
    data: dict[str, Any] = {}
    for key, value in row.items():
        if key in ("owner_scope", "owner_id"):
            continue
        # pydantic 模型可能带嵌套子模型：统一走 model_dump 已在 AdviceStore 侧完成，
        # 这里只兜底 datetime 之类不可序列化的值
        data[str(key)] = value if _jsonable(value) else str(value)
    return data


def _jsonable(value: Any) -> bool:
    return isinstance(value, (str, int, float, bool, type(None), list, dict))
