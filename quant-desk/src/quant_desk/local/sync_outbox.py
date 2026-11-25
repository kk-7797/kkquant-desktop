"""成交回执 outbox：本机下单成功后把"待补传事件"落进本地 SQLite。

为什么需要这张表（双模式账本机密）：
- 单机模式零出网，下单/成交只落本机，云端 Java 账本看不见；
- 切到在线模式后，这些成交必须补传到 Java 的 `quant_order_log/quant_fill_log`，
  否则 Java 的对账（只读自己的表）永远漏算单机成交。

本模块只负责"可靠地产生待补传事件"，**不发任何网络请求**——补传是下一步的
独立组件，只在在线模式、拿到云端授权后消费本表。这样单机模式仍严格零出网。

设计约定：
- 幂等键 `(event_type, client_order_id)`：同一笔单（含 `submitted_unconfirmed`
  的重复回执）只入队一次，杜绝补传时重复成交；
- owner 隔离：与 advice 同款 `owner_scope/owner_id` 过滤，A 账号补传任务
  看不到 B 账号的单；
- fail-safe：入队失败只记 warning，绝不影响下单主结果（下单已成功不能回滚）。
"""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

__all__ = ["SyncOutboxStore"]

# 事件类型：下单 / 撤单（成交状态刷新走 payload.state，不单独建事件类型）
EVENT_ORDER_PLACED = "order_placed"
EVENT_ORDER_CANCELLED = "order_cancelled"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


# 补传失败退避：1min → 3min → 9min → 27min → 60min 封顶。
# 云端长时间不可达时，每 3 分钟把同一批 pending 全打一遍只会刷噪音，
# 也让"失败次数"失去参考价值；退避窗口内的条目由 pending(ready_only=True) 过滤。
_RETRY_BASE_SECONDS = 60
_RETRY_MAX_SECONDS = 3600
# 云端 Retry-After 上限：24h。超过就按 24h 算，避免一条脏 header 把行卡死一年。
_RETRY_AFTER_MAX_SECONDS = 86400


def _retry_backoff_seconds(attempts: int) -> int:
    n = max(1, min(int(attempts), 5))
    return min(_RETRY_BASE_SECONDS * (3 ** (n - 1)), _RETRY_MAX_SECONDS)


def _retry_delay_seconds(attempts: int, retry_after: int | None = None) -> int:
    """本轮退避秒数：本地指数退避与云端 Retry-After 取较大者。

    取 max 而不是直接采信云端：本地窗口是"不打扰云端"的下限，云端说更久才尊重；
    云端给一个更短的值没有意义——只会把同一批提前打回去。
    """
    backoff = _retry_backoff_seconds(attempts)
    if retry_after is None:
        return backoff
    try:
        hinted = int(retry_after)
    except (TypeError, ValueError):  # noqa: TRY302 - 脏 header 直接忽略
        return backoff
    if hinted <= 0:
        return backoff
    return max(backoff, min(hinted, _RETRY_AFTER_MAX_SECONDS))


def _owner_clause(owner_scope: str | None, owner_id: str | None,
                  *, prefix: str = "") -> tuple[str, list[Any]]:
    """归属过滤，与 ``advice/store.py`` 的 `_owner_clause` 同款语义。

    PERSON 行保留 ``owner_id=''`` 的历史行可见（迁移前的无主数据），
    新行一律带账号 id，避免 A 账号的补传任务读到 B 账号的回执。
    """
    if not owner_scope:
        return "", []
    if owner_scope != "PERSON" or not owner_id:
        return f" AND {prefix}owner_scope = ?", [owner_scope]
    return (
        f" AND {prefix}owner_scope = ? AND ({prefix}owner_id = ? OR {prefix}owner_id = '')",
        [owner_scope, owner_id],
    )


class SyncOutboxStore:
    """待补传事件队列（sqlite3 标准库，零新依赖；单进程 uvicorn 场景线程安全）。"""

    def __init__(self, db_path: Path) -> None:
        self._db_path = Path(db_path)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        return conn

    def enqueue(
        self,
        *,
        client_order_id: str,
        payload: dict[str, Any],
        event_type: str = EVENT_ORDER_PLACED,
        channel: str = "guling",
        owner_scope: str = "GUEST",
        owner_id: str = "",
        op: str | None = None,
        strategy_id: str = "",
    ) -> bool:
        """入队一笔待补传事件；同 `(event_type, client_order_id)` 重复调用只落一行。

        返回 ``True`` 表示本次新增，``False`` 表示幂等命中已存在的行。
        `client_order_id` 为空时不入队——没有幂等键的回执补传会造成重复成交。

        ``strategy_id`` 是补传门控的归属键（v11）：由本机策略 id 决定这笔回执
        能不能上传云端。空串表示"查不到属于哪条策略"，按最保守的仅本机处理。
        """
        coid = (client_order_id or "").strip()
        if not coid:
            logger.warning("outbox 跳过无 client_order_id 的事件：%s", event_type)
            return False
        try:
            payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            logger.warning("outbox payload 序列化失败，跳过：%s", exc)
            return False
        entry_id = uuid.uuid4().hex
        now = _now()
        op_value = op or ("cancel" if event_type == EVENT_ORDER_CANCELLED else "place")
        payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        conn = self._connect()
        try:
            # INSERT ... WHERE NOT EXISTS：并发/重复回执下也不会产生第二条。
            conn.execute(
                """
                INSERT INTO sync_outbox
                    (id, table_name, row_id, op, event_type, client_order_id,
                     channel, payload_json, owner_scope, owner_id, attempts,
                     strategy_id, biz_key, rev, payload_hash, created_at, synced_at)
                SELECT ?, 'trade_order', ?, ?, ?, ?, ?, ?, ?, ?, 0,
                       ?, ?, 1, ?, ?, NULL
                WHERE NOT EXISTS (
                    SELECT 1 FROM sync_outbox
                    WHERE event_type = ? AND client_order_id = ?
                )
                """,
                (entry_id, coid, op_value, event_type, coid, channel, payload_json,
                 owner_scope, owner_id, (strategy_id or "").strip(), coid,
                 payload_hash, now, event_type, coid),
            )
            conn.commit()
            inserted = conn.execute(
                "SELECT 1 FROM sync_outbox WHERE id = ?", (entry_id,)
            ).fetchone() is not None
            return inserted
        finally:
            conn.close()

    def enqueue_change(self, *, table_name: str, row_id: str, op: str,
                       payload: dict[str, Any] | str | None,
                       owner_scope: str = "GUEST", owner_id: str = "",
                       occurred_at: str | None = None) -> bool:
        """业务行变更入队（建议/预警/复盘/记忆/风险：`op=upsert|delete`）。

        与成交事件的差别是"同一条数据可以被反复改"：幂等键用 ``biz_key =
        <table>:<row_id>``，同一条未同步的变更再次入队时**合并成一条**并只保留
        最新 payload——云端只做存档展示，中间态没有价值；不合并就会把一次
        "改了三遍状态"变成三条批次、云端还要自己挑哪条算数。

        删除同理：pending 的 upsert 后面紧跟删除时直接改写成 delete，避免
        云端先写进来再删一次（也就避免拉取侧先看到一条其实已经不存在的行）。

        合并时把 attempts/退避清掉：内容变了就是一次新的尝试机会，沿用上一轮
        的退避窗口只会让"刚改完的状态"卡在窗口里不出去。

        返回 ``True`` 表示新增，``False`` 表示合并或忽略（调用方不需要区别对待，
        入队是 fail-safe 的旁路）。
        """
        table = (table_name or "").strip()
        rid = (row_id or "").strip()
        op_value = "delete" if str(op or "").lower() == "delete" else "upsert"
        if not table or not rid:
            logger.warning("outbox 跳过缺少表名/行号的业务事件：%s/%s", table, rid)
            return False
        if isinstance(payload, str):
            payload_json = payload
        else:
            try:
                payload_json = json.dumps(payload or {}, ensure_ascii=False,
                                          separators=(",", ":"))
            except (TypeError, ValueError) as exc:
                logger.warning("outbox 业务事件序列化失败，跳过：%s", exc)
                return False
        event_type = f"{table}_{op_value}"
        biz_key = f"{table}:{rid}"
        payload_hash = hashlib.sha256(payload_json.encode("utf-8")).hexdigest()
        now = occurred_at or _now()
        conn = self._connect()
        try:
            pending = conn.execute(
                """
                SELECT id FROM sync_outbox
                 WHERE synced_at IS NULL AND biz_key = ? AND table_name = ?
                 ORDER BY created_at DESC LIMIT 1
                """,
                (biz_key, table),
            ).fetchone()
            if pending is not None:
                conn.execute(
                    """
                    UPDATE sync_outbox
                       SET op = ?, event_type = ?, payload_json = ?, payload_hash = ?,
                           rev = rev + 1, attempts = 0, next_retry_at = NULL,
                           last_error = NULL, blocked_reason = NULL
                     WHERE id = ?
                    """,
                    (op_value, event_type, payload_json, payload_hash, pending["id"]),
                )
                conn.commit()
                return False
            conn.execute(
                """
                INSERT INTO sync_outbox
                    (id, table_name, row_id, op, event_type, client_order_id,
                     channel, payload_json, owner_scope, owner_id, attempts,
                     biz_key, rev, payload_hash, created_at, synced_at)
                VALUES (?,?,?,?,?,'','',?,?,?,0,?,1,?,?,NULL)
                """,
                (uuid.uuid4().hex, table, rid, op_value, event_type, payload_json,
                 owner_scope, owner_id, biz_key, payload_hash, now),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def pending(self, *, owner_scope: str | None = None, owner_id: str | None = None,
                limit: int = 100, ready_only: bool = False,
                include_skipped: bool = False,
                include_blocked: bool = False,
                business_only: bool = False,
                order_only: bool = False,
                strategy_ids: list[str] | None = None) -> list[dict[str, Any]]:
        """列出未同步事件（oldest first），按归属过滤。

        ``ready_only=True`` 只返回退避窗口已到期的（补传通路用）；明细展示/ack
        校验仍走全量，否则"失败 N 笔"的计数会因为窗口内不可见而看起来像丢了。
        跳过的条目默认排除（既不补传也不进 pending 计数），明细展示用
        ``include_skipped=True`` 显式带出来——用户要能看到"哪些被跳过、为什么"。
        blocked 条目同理默认排除：它们不可自愈、不参与自动补传，只在明细里用
        ``include_blocked=True`` 露出，交给用户切账号或人工 unblock。

        ``strategy_ids`` 是补传门控白名单（v11）：传了就只返回这些策略的回执，
        空列表等价于"没有任何策略可上传"，直接返回空——调用方不必再判空。
        """
        if strategy_ids is not None and not strategy_ids:
            return []
        sql = "SELECT * FROM sync_outbox WHERE synced_at IS NULL"
        params: list[Any] = []
        if order_only:
            # 成交回执表固定是 trade_order；业务事件（advice/alert…）由 enqueue_change 落表
            sql += " AND table_name = 'trade_order'"
        if business_only:
            sql += " AND table_name <> 'trade_order'"
        if ready_only:
            sql += " AND (next_retry_at IS NULL OR next_retry_at <= ?)"
            params.append(_now())
        if not include_skipped:
            sql += " AND skip_reason IS NULL"
        if not include_blocked:
            sql += " AND blocked_reason IS NULL"
        if strategy_ids is not None:
            placeholders = ",".join("?" for _ in strategy_ids)
            sql += f" AND strategy_id IN ({placeholders})"
            params.extend([str(x) for x in strategy_ids])
        clause, clause_params = _owner_clause(owner_scope, owner_id)
        sql += clause
        params.extend(clause_params)
        sql += " ORDER BY created_at ASC, rowid ASC LIMIT ?"
        params.append(int(limit))
        conn = self._connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    def update_payload(self, entry_id: str, patch: dict[str, Any]) -> bool:
        """把成交真值（state/filled_qty/avg_price 等）合并进 payload_json。

        只在未同步的条目上更新——已补传的不改，避免账本与本地回执口径漂移。
        """
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT payload_json FROM sync_outbox WHERE id = ? AND synced_at IS NULL",
                (entry_id,),
            ).fetchone()
            if row is None:
                return False
            try:
                payload = json.loads(row["payload_json"] or "{}")
            except (TypeError, ValueError):
                payload = {}
            if not isinstance(payload, dict):
                payload = {}
            payload.update(patch)
            conn.execute(
                "UPDATE sync_outbox SET payload_json = ? WHERE id = ? AND synced_at IS NULL",
                (json.dumps(payload, ensure_ascii=False, separators=(",", ":")), entry_id),
            )
            conn.commit()
            return True
        finally:
            conn.close()

    def mark_synced(self, entry_id: str) -> bool:
        conn = self._connect()
        try:
            cur = conn.execute(
                "UPDATE sync_outbox SET synced_at = ?, next_retry_at = NULL,"
                " blocked_reason = NULL"
                " WHERE id = ? AND synced_at IS NULL",
                (_now(), entry_id),
            )
            conn.commit()
            return cur.rowcount > 0
        finally:
            conn.close()

    def mark_failed(self, entry_id: str, error: str,
                    retry_after: int | None = None) -> None:
        """记一次补传失败：attempts+1，并按次数写退避窗口（下一轮到期才重试）。

        ``retry_after`` 是云端 Retry-After（秒）。与本地指数退避取较大者，
        429/503 明确要求"X 秒后再来"时就不会按 1 分钟硬撞。
        """
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT attempts FROM sync_outbox WHERE id = ? AND synced_at IS NULL",
                (entry_id,),
            ).fetchone()
            if row is None:
                return
            attempts = int(row["attempts"] or 0) + 1
            next_retry = (
                datetime.now() + timedelta(seconds=_retry_delay_seconds(attempts, retry_after))
            ).strftime("%Y-%m-%dT%H:%M:%S")
            conn.execute(
                """
                UPDATE sync_outbox
                   SET attempts = ?, last_error = ?, next_retry_at = ?
                 WHERE id = ? AND synced_at IS NULL
                """,
                (attempts, (error or "")[:500], next_retry, entry_id),
            )
            conn.commit()
        finally:
            conn.close()

    def mark_failed_many(self, entry_ids: list[str], error: str,
                        retry_after: int | None = None) -> int:
        """批量记失败（一次云端请求打回一整批时用），返回实际更新行数。"""
        updated = 0
        for entry_id in entry_ids:
            self.mark_failed(str(entry_id), error, retry_after)
            updated += 1
        return updated

    def mark_skipped(self, entry_ids: list[str], reason: str) -> int:
        """跳过若干条：不再参与补传与重试（脏回执 / 用户明确不补传）。

        只动未同步行；顺带清掉退避窗口，避免"已跳过却还在 retrying 计数里"。
        返回实际更新行数。
        """
        if not entry_ids:
            return 0
        conn = self._connect()
        try:
            total = 0
            for entry_id in entry_ids:
                cur = conn.execute(
                    """
                    UPDATE sync_outbox
                       SET skip_reason = ?, next_retry_at = NULL
                     WHERE id = ? AND synced_at IS NULL
                    """,
                    ((reason or "用户跳过")[:200], str(entry_id)),
                )
                total += cur.rowcount
            conn.commit()
            return int(total or 0)
        finally:
            conn.close()

    def unskip(self, entry_ids: list[str]) -> int:
        """恢复被跳过的条目（回到普通待补传，下一轮 ready 到期即参与）。"""
        if not entry_ids:
            return 0
        conn = self._connect()
        try:
            total = 0
            for entry_id in entry_ids:
                cur = conn.execute(
                    "UPDATE sync_outbox SET skip_reason = NULL WHERE id = ? AND synced_at IS NULL",
                    (str(entry_id),),
                )
                total += cur.rowcount
            conn.commit()
            return int(total or 0)
        finally:
            conn.close()

    def mark_blocked(self, entry_ids: list[str], reason: str) -> int:
        """置为阻塞态（403 归属/租户不匹配这类不可自愈错误）。

        与 ``mark_failed`` 的区别是明确的：不累加 attempts、不写退避窗口，
        直接退出自动补传，等用户切回正确归属或人工 unblock。按失败处理会让
        在线窗口每 3 分钟重推同一批被拒事件、污染失败计数；按成功处理又会
        "看似已补、实际未入账"。只动未同步行，返回实际更新行数。
        """
        if not entry_ids:
            return 0
        conn = self._connect()
        try:
            total = 0
            for entry_id in entry_ids:
                cur = conn.execute(
                    """
                    UPDATE sync_outbox
                       SET blocked_reason = ?, next_retry_at = NULL
                     WHERE id = ? AND synced_at IS NULL
                    """,
                    ((reason or "OWNER_MISMATCH")[:200], str(entry_id)),
                )
                total += cur.rowcount
            conn.commit()
            return int(total or 0)
        finally:
            conn.close()

    def unblock(self, entry_ids: list[str]) -> int:
        """解除阻塞：清 blocked_reason 与退避窗口、attempts 归零，回到待补传。

        只把行恢复成 pending，真正入账仍要等下一次取批被云端接受；解除后再次
        403 会重新置 blocked（不累加 attempts）。归属校验由调用方（API 层）做，
        这里只管状态位。

        ``blocked_reason IS NOT NULL`` 的过滤不只是幂等：若放开，前端误传一个
        "正在退避的失败行" 会把它的 attempts 清零，指数退避被悄悄改成每轮重试。
        """
        if not entry_ids:
            return 0
        conn = self._connect()
        try:
            total = 0
            for entry_id in entry_ids:
                cur = conn.execute(
                    """
                    UPDATE sync_outbox
                       SET blocked_reason = NULL, next_retry_at = NULL, attempts = 0
                     WHERE id = ? AND synced_at IS NULL AND blocked_reason IS NOT NULL
                    """,
                    (str(entry_id),),
                )
                total += cur.rowcount
            conn.commit()
            return int(total or 0)
        finally:
            conn.close()

    def purge_synced(self, *, retention_days: int = 30, keep_latest: int = 2000,
                     owner_scope: str | None = None,
                     owner_id: str | None = None) -> int:
        """清理已同步的历史行，防止 outbox 无限膨胀（pending / failed 永不清）。

        桌面端长期在线时会不断 ack，``synced_at`` 非空的行只增不减。两条策略叠加：

        1. 时间窗：``synced_at`` 早于 ``retention_days`` 天的删除——云端账本已是权威，
           本地只留短期可追溯窗口；
        2. 数量上限：时间窗内仍多于 ``keep_latest`` 时按 ``synced_at`` 倒序保留最新，
           避免"一天补传几万笔"把窗口内的行也堆爆。

        只删 ``synced_at IS NOT NULL``：``attempts>0`` 的失败行仍属待补传，必须留着重试。
        owner 过滤与 pending 同款语义：A 账号触发清理不动 B 账号的本地追溯窗口。
        返回删除行数。
        """
        days = max(1, int(retention_days))
        keep = max(0, int(keep_latest))
        clause, clause_params = _owner_clause(owner_scope, owner_id)
        cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S")
        conn = self._connect()
        try:
            deleted = conn.execute(
                "DELETE FROM sync_outbox WHERE synced_at IS NOT NULL AND synced_at < ?" + clause,
                [cutoff, *clause_params],
            ).rowcount
            if keep > 0:
                deleted += conn.execute(
                    """
                    DELETE FROM sync_outbox
                     WHERE synced_at IS NOT NULL
                       AND id NOT IN (
                           SELECT id FROM sync_outbox
                            WHERE synced_at IS NOT NULL{clause}
                            ORDER BY synced_at DESC, rowid DESC
                            LIMIT ?
                       )
                    {clause}
                    """.format(clause=clause),
                    [*clause_params, keep, *clause_params],
                ).rowcount
            conn.commit()
            return int(deleted or 0)
        finally:
            conn.close()

    def stats(self, *, owner_scope: str | None = None,
              owner_id: str | None = None,
              order_only: bool = False,
              business_only: bool = False,
              linked_strategy_ids: list[str] | None = None) -> dict[str, int]:
        """给前端状态卡用：pending / synced / failed / retrying / skipped / blocked / local_only。

        ``failed`` 是"此前失败过"、``retrying`` 是"此刻在退避窗口里", 两者都是 pending
        的子集——前者回答"有没有出过问题", 后者回答"还要等多久才会再试"；
        ``earliest_retry_at`` 是窗口内最早的重试时间，给前端渲染"约 N 分钟后重试"。
        ``skipped`` 已跳过不参与补传，不计入 pending（口径：pending = 还在等补传的）。

        ``order_only`` / ``business_only`` 分流通路计数：成交回执卡只该显示成交笔数，
        把业务事件（建议状态流转）算进"还有 N 笔成交待补传"会让用户以为单子丢了。

        ``local_only`` 是"策略未转存、按数据域规则不上传"的条数（pending 的子集）。
        口径：策略 id 为空（历史行 / 查不到归属）或不在 ``linked_strategy_ids`` 里。
        不传该参数时返回 0——调用方不关心数据域时的默认行为，不改变既有语义。
        """
        clause, params = _owner_clause(owner_scope, owner_id)
        if order_only:
            clause += " AND table_name = 'trade_order'"
        elif business_only:
            clause += " AND table_name <> 'trade_order'"
        now = _now()
        if linked_strategy_ids is None:
            local_only_expr = "0"
        elif linked_strategy_ids:
            placeholders = ",".join("?" for _ in linked_strategy_ids)
            local_only_expr = (
                "SUM(CASE WHEN synced_at IS NULL AND skip_reason IS NULL"
                f" AND (strategy_id = '' OR strategy_id NOT IN ({placeholders}))"
                " THEN 1 ELSE 0 END)"
            )
        else:
            # 一条策略都没转存：所有待补传都是仅本机
            local_only_expr = (
                "SUM(CASE WHEN synced_at IS NULL AND skip_reason IS NULL"
                " THEN 1 ELSE 0 END)"
            )
        conn = self._connect()
        try:
            row = conn.execute(
                """
                SELECT
                    SUM(CASE WHEN synced_at IS NULL AND skip_reason IS NULL
                              AND blocked_reason IS NULL THEN 1 ELSE 0 END) AS pending,
                    SUM(CASE WHEN synced_at IS NOT NULL THEN 1 ELSE 0 END) AS synced,
                    SUM(CASE WHEN attempts > 0 AND synced_at IS NULL
                              AND skip_reason IS NULL AND blocked_reason IS NULL
                         THEN 1 ELSE 0 END) AS failed,
                    SUM(CASE WHEN synced_at IS NULL AND skip_reason IS NULL
                              AND blocked_reason IS NULL
                              AND next_retry_at IS NOT NULL
                              AND next_retry_at > ? THEN 1 ELSE 0 END) AS retrying,
                    SUM(CASE WHEN synced_at IS NULL AND skip_reason IS NOT NULL
                         THEN 1 ELSE 0 END) AS skipped,
                    SUM(CASE WHEN synced_at IS NULL AND blocked_reason IS NOT NULL
                         THEN 1 ELSE 0 END) AS blocked,
                """ + local_only_expr + """ AS local_only,
                    MIN(CASE WHEN synced_at IS NULL AND skip_reason IS NULL
                              AND blocked_reason IS NULL
                              AND next_retry_at IS NOT NULL
                              AND next_retry_at > ? THEN next_retry_at END) AS earliest_retry_at
                FROM sync_outbox WHERE 1=1
                """ + clause,
                # 占位符顺序与 SELECT 一致：retrying 的 now → local_only 的白名单 → earliest 的 now
                [now, *([str(x) for x in (linked_strategy_ids or [])] if linked_strategy_ids else []), now, *params],
            ).fetchone()
            return {
                "pending": int(row["pending"] or 0),
                "synced": int(row["synced"] or 0),
                "failed": int(row["failed"] or 0),
                "retrying": int(row["retrying"] or 0),
                "skipped": int(row["skipped"] or 0),
                "blocked": int(row["blocked"] or 0),
                "local_only": int(row["local_only"] or 0),
                "earliest_retry_at": row["earliest_retry_at"] or None,
            }
        finally:
            conn.close()
