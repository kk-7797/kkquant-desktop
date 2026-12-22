/**
 * 本机引擎 · 成交回执补传 + 云端增量拉取（从 `local.ts` 拆出，导入方仍从 `@/api/modules/local` 取）。
 *
 * 两段共用同一批私有 helper（`markLocalOutboxFailed` / 分页拉取），所以放在一起而不是再切：
 * 回执补传是「本机 outbox → 云端账本」，增量拉取是「云端 → 本机库」，方向相反但都涉及游标与冲突。
 */
import { localJson } from './http'

import { linkOfSlot } from '@/utils/account-claim'
import { linkedStrategyIds } from '@/config/dataDomain'
import { listLocalStrategies, type LocalBacktestResult } from '../local'
import type { EquityCurve, OrderDist } from '../workbench'

export interface LocalSyncResult {
  ok: boolean
  pushed: number
  confirmed: number
  pendingLeft: number
  /** 本轮被判为不可自愈（403 归属错配）并置为 blocked 的条数 */
  blocked?: number
  /** 本轮被数据域门控拦下的条数：策略未转存，只留本机、不上传 */
  localOnly: number
  error?: string
}

/** 正在进行的补传 promise；并发触发共用同一次，避免重复入账。 */
let localSyncInFlight: Promise<LocalSyncResult> | null = null

/**
 * 当前可上传的策略白名单：本机策略里 storage_state = cloud_linked 的那些。
 *
 * 这是数据域隔离的唯一裁决点——补传不按"有单就传"，而是按策略是否转存。
 * 引擎不可达 / 读取失败时返回空数组：宁可这一轮什么都不传，也不上传归属不明的成交。
 */
async function uploadableStrategyIds(): Promise<string[]> {
  try {
    const r = await listLocalStrategies()
    return linkedStrategyIds(r?.items ?? [])
  } catch {
    return []
  }
}

/** 统计查询带上白名单：引擎据此把"仅本机"条数单独算出来（空串=一条都没转存） */
function outboxStatsPath(linkedIds: string[], orderOnly = false): string {
  const base = `/api/local/sync-outbox/stats?linked_strategy_ids=${encodeURIComponent(linkedIds.join(','))}`
  // order=1：状态条只数成交回执，避免把业务事件算成"还有 N 笔成交待补传"
  return orderOnly ? `${base}&order=1` : base
}

async function syncLocalOrderReceiptsToCloudInner(force: boolean): Promise<LocalSyncResult> {
  try {
    // 0. 补传前先确定白名单。没有一条已转存策略时，本轮一笔都不传：
    //    这既是数据域隔离的硬边界，也省掉一次无意义的云端往返。
    const linkedIds = await uploadableStrategyIds()
    if (!linkedIds.length) {
      const stats = await localJson<{ pending: number; local_only?: number }>(
        outboxStatsPath(linkedIds)
      ).catch(() => null)
      return { ok: true, pushed: 0, confirmed: 0, pendingLeft: stats?.pending ?? 0,
               localOnly: stats?.local_only ?? stats?.pending ?? 0 }
    }
    // 1. 补传前先查本机券商，把"已发出的单"刷新为真实成交状态/价量
    //    （只查 FQGate/guling，不访问云端，单机零出网约束不变）。
    try {
      await localJson('/api/local/sync-outbox/refresh?limit=200', { method: 'POST' })
    } catch { /* 本机交易端离线时保持原状态，下次再刷新 */ }
    // ready=1：退避窗口没到期的条目不参与本轮。云端刚恢复时它们会被挡住最多 1h，
    // 换来的是"云端长时间不可达"不再每 3 分钟重打同一批、把 attempts 刷成噪音。
    // force=true（用户手动点「立即补传」）绕过窗口：用户明确知道云端已恢复，
    // 立刻重打一次比等窗口更符合直觉；失败仍会按次数重新排窗口，不重置 attempts。
    // strategy_ids=白名单：未转存策略的回执根本不出现在这一批里（服务端过滤）。
    const pending = await localJson<{
      items: Array<Record<string, any>>
      count: number
    }>(`/api/local/sync-outbox/pending?limit=200&order=1${force ? '' : '&ready=1'}` +
       `&strategy_ids=${encodeURIComponent(linkedIds.join(','))}`)
    if (!pending.count || !pending.items.length) {
      // 队列里可能还有处于退避窗口的：pendingLeft 必须回真实积压数，不能报 0
      // （否则状态条显示"0 笔待补传"，用户会以为账本已经对齐）。
      const stats = await localJson<{ pending: number; local_only?: number }>(
        outboxStatsPath(linkedIds)
      ).catch(() => null)
      return { ok: true, pushed: 0, confirmed: 0, pendingLeft: stats?.pending ?? 0,
               localOnly: stats?.local_only ?? 0 }
    }
    // 云端请求层按需加载：单机模式不把网关链路拖进导入图。
    const { syncLocalOrderReceipts } = await import('../quant')
    const items = pending.items.map((r) => {
      let payload: Record<string, any> = {}
      try { payload = JSON.parse(r.payload_json || '{}') } catch { /* 空 payload 交给服务端跳过 */ }
      // P0-2/P0-3：本机 slot 已认领到云端账户时带上 cloudAccountId，
      // 云端据此精确归账（否则只能拿券商账号原文去撞内部编号，永远撞不上）。
      // 没有映射就留空，服务端会退化到 掩码+slot / 内部编号 匹配，再不行记 UNCLASSIFIED。
      const slot = payload.account_slot == null ? undefined : Number(payload.account_slot)
      const cloudAccountId = linkOfSlot(slot)?.cloudAccountId
      return {
        entryId: r.id,
        clientOrderId: r.client_order_id,
        eventType: r.event_type || 'order_placed',
        symbol: payload.symbol,
        side: payload.side,
        quantity: Number(payload.qty ?? 0),
        price: payload.price == null ? undefined : Number(payload.price),
        status: payload.state,
        channel: r.channel || payload.channel,
        // 账户/模式维度：云端据此把成交归到 quant_account，并在流水页区分模拟/实盘
        accountNo: payload.account_no || undefined,
        cloudAccountId,
        accountType: payload.account_type || undefined,
        execMode: payload.exec_mode || undefined,
        accountSlot: slot,
        adviceId: payload.advice_id || '',
        placedAt: payload.placed_at,
        // truth_as_of 是客户端查券商成交/委托后的真实成交查询时间；隔夜单今天成交时必须用它，
        // 不能拿 placed_at（下单时间）冒充成交时间，否则云端 T+1 和当日盈亏会按昨天算。
        filledAt: payload.truth_as_of || undefined,
        fillPrice: payload.fill_price == null ? undefined : Number(payload.fill_price),
        fillQuantity: payload.fill_qty == null ? undefined : Number(payload.fill_qty)
      }
    })
    const pushedIds = items.map((it) => it.entryId)
    let body: any
    try {
      const resp: any = await syncLocalOrderReceipts(items)
      body = resp?.data ?? resp
    } catch (e: any) {
      const status = Number(e?.response?.status || 0)
      const code = String(e?.response?.data?.code ?? '')
      const msg = e instanceof Error ? e.message : String(e)
      // 429/503 的 Retry-After（秒或 HTTP 日期）：解析成秒回写本机退避窗口，
      // 避免云端说"30 分钟后再来"而本地 1 分钟就撞一次。
      const retryAfter = parseRetryAfterHeader(e?.response?.headers?.['retry-after'])
      // 401 是登录态问题（重新登录就好），不该记失败：记了会进退避窗口，
      // 重新登录后要再等一小时。403 不同——归属/租户错配不会自己好，
      // 交给本机队列置 blocked，由用户在明细里解除（IF-16）。
      if (status === 401) {
        return { ok: false, pushed: items.length, confirmed: 0,
                 pendingLeft: pending.count, blocked: 0, localOnly: 0, error: msg }
      }
      if (status === 403) {
        await markLocalOutboxFailed(pushedIds, msg, {
          httpStatus: 403, errorCode: code || 'OWNER_MISMATCH'
        })
        return { ok: false, pushed: items.length, confirmed: 0,
                 pendingLeft: pending.count, blocked: pushedIds.length, localOnly: 0, error: msg }
      }
      await markLocalOutboxFailed(pushedIds, msg, { httpStatus: status, retryAfter })
      return { ok: false, pushed: items.length, confirmed: 0,
               pendingLeft: pending.count, localOnly: 0, error: msg }
    }
    if (body?.code !== 200) {
      const msg = body?.msg || '云端补传失败'
      // 网关把归属拒绝包成业务码 403 时也要进 blocked，否则这批会每轮重打
      const bizCode = Number(body?.code || 0)
      if (bizCode === 403) {
        await markLocalOutboxFailed(pushedIds, msg, {
          httpStatus: 403, errorCode: String(body?.errorCode || 'OWNER_MISMATCH')
        })
        return { ok: false, pushed: items.length, confirmed: 0,
                 pendingLeft: pending.count, blocked: pushedIds.length, localOnly: 0, error: msg }
      }
      await markLocalOutboxFailed(pushedIds, msg)
      return { ok: false, pushed: items.length, confirmed: 0,
               pendingLeft: pending.count, localOnly: 0, error: msg }
    }
    const accepted: string[] = (body?.data?.accepted || []) as string[]
    // 服务端没确认的（回执字段不合法 / 被风控拒收等）同样记失败：否则它们会
    // 在下一轮被原样重打，用户只看到"待补传数不动"却查不到原因。
    const rejected = pushedIds.filter((id) => !accepted.includes(id))
    if (rejected.length) await markLocalOutboxFailed(rejected, '云端未确认该笔回执')
    let confirmed = 0
    if (accepted.length) {
      const ack = await localJson<{ confirmed: number }>('/api/local/sync-outbox/ack', {
        method: 'POST',
        body: JSON.stringify({ entry_ids: accepted })
      })
      confirmed = ack?.confirmed ?? 0
    }
    // 有确认入账就顺带清理已同步历史：桌面端长期在线时 synced 行只增不减，
    // 不清理会让本地 sqlite 与每次补传的扫描成本一起膨胀。清理失败不影响补传结果。
    if (confirmed > 0) void purgeLocalOutboxSynced()
    const stats = await localJson<{ pending: number; local_only?: number }>(
      outboxStatsPath(linkedIds)
    )
    return { ok: true, pushed: items.length, confirmed, pendingLeft: stats?.pending ?? 0,
             localOnly: stats?.local_only ?? 0 }
  } catch (e) {
    // 离线/未登录/云端不可达：静默返回，等下次在线窗口再补
    return { ok: false, pushed: 0, confirmed: 0, pendingLeft: -1, localOnly: 0,
             error: e instanceof Error ? e.message : String(e) }
  }
}

/** 已同步 outbox 的保留窗口：云端账本才是权威，本地只留短期可追溯。 */
const OUTBOX_SYNCED_RETENTION_DAYS = 30
const OUTBOX_SYNCED_KEEP_LATEST = 2000

/**
 * 清理 outbox 里已同步的历史行（本地 housekeeping，不碰待补传事件，不出网）。
 *
 * 清理是优化项：失败静默返回 0，绝不能反过来影响补传主链路。
 */
export async function purgeLocalOutboxSynced(): Promise<number> {
  try {
    const r = await localJson<{ deleted?: number }>(
      `/api/local/sync-outbox/purge-synced?retention_days=${OUTBOX_SYNCED_RETENTION_DAYS}` +
        `&keep_latest=${OUTBOX_SYNCED_KEEP_LATEST}`,
      { method: 'POST' }
    )
    return r?.deleted ?? 0
  } catch {
    return 0
  }
}

/** outbox 计数（纯本地查询，单机模式也能看「有多少笔待补传」）。 */
export interface LocalOutboxStats {
  /** 待补传（含此前失败待重试的；不含已跳过 / 已阻塞） */
  pending: number
  /** 已补传入云端账本 */
  synced: number
  /** 未同步且尝试过 ≥1 次失败 */
  failed: number
  /** 此刻处于退避窗口、要过一会儿才会再试的条数（pending 的子集） */
  retrying: number
  /** 已跳过、不再参与补传的条数（不计入 pending） */
  skipped: number
  /** 已阻塞（403 归属错配，不可自愈）的条数：等用户切回正确账号后手动解除 */
  blocked: number
  /** 未解决的同步冲突条数（下行通道，不分成交/业务口径） */
  conflicts?: number
  /** 策略未转存（或查不到归属）而只留本机、不上传的条数（pending 的子集） */
  localOnly: number
  /** 窗口内最早的重试时间（ISO 本地时间）；空 = 没有条目在退避 */
  earliestRetryAt?: string | null
}

/**
 * 读 outbox 计数；引擎没起 / 离线时返回 null，调用方据此隐藏状态条，
 * 绝不显示假 0（0 pending ≠ 引擎不可达）。
 *
 * `linkedStrategyIds` 传当前已转存策略的 id，引擎据此拆出 `localOnly`（只留本机的条数）。
 * 不传时该字段为 0，保持旧调用点的语义不变。
 */
export async function getLocalOutboxStats(linkedIds?: string[]): Promise<LocalOutboxStats | null> {
  try {
    const ids = linkedIds ?? (await uploadableStrategyIds())
    const r = await localJson<Partial<LocalOutboxStats> & {
      earliest_retry_at?: string | null
      local_only?: number
    }>(outboxStatsPath(ids, true))
    if (!r || typeof r.pending !== 'number') return null
    return {
      pending: r.pending,
      synced: r.synced ?? 0,
      failed: r.failed ?? 0,
      retrying: r.retrying ?? 0,
      skipped: r.skipped ?? 0,
      blocked: r.blocked ?? 0,
      conflicts: r.conflicts ?? 0,
      localOnly: r.local_only ?? 0,
      earliestRetryAt: r.earliest_retry_at ?? null
    }
  } catch {
    return null
  }
}

// ==================== 云端增量拉取（P4 / IF-11 的本机落点） ====================

export type LocalSyncStream = 'advice' | 'alert' | 'strategy' | 'account'

export interface LocalSyncChange {
  table?: string
  rowId: string
  op: 'upsert' | 'delete'
  rev?: number
  payload?: Record<string, unknown>
  serverSeq: number
  updatedAt?: string
}

export interface LocalSyncConflict {
  id: string
  table_name: string
  row_id: string
  kind: 'version' | 'content' | 'delete'
  local_rev: number
  cloud_rev: number
  created_at: string
  resolved_at?: string | null
  resolution?: string | null
  local_payload?: Record<string, unknown> | null
  cloud_payload?: Record<string, unknown> | null
}

export type LocalSyncResolution = 'keep_local' | 'use_cloud' | 'save_as_copy'

/** 读本流游标；返回 null 表示引擎不可达（调用方应放弃本轮拉取，而不是从 0 重拉） */
export async function getLocalSyncCursor(stream: LocalSyncStream): Promise<number | null> {
  try {
    const r = await localJson<{ lastSeq?: number }>(
      `/api/local/sync/cursor?stream=${encodeURIComponent(stream)}`
    )
    return typeof r?.lastSeq === 'number' ? r.lastSeq : null
  } catch {
    return null
  }
}

/** 应用一页云端变更：整页成功才由服务端推进游标，失败会整体回滚 */
export async function applyLocalSyncChanges(input: {
  stream: LocalSyncStream
  items: LocalSyncChange[]
  nextSeq: number
}): Promise<{ applied: number; skipped: number; conflicts: number; cursor: number } | null> {
  try {
    return await localJson('/api/local/sync/apply', {
      method: 'POST',
      body: JSON.stringify(input)
    })
  } catch {
    return null
  }
}

export async function listLocalSyncConflicts(includeResolved = false): Promise<LocalSyncConflict[]> {
  try {
    const r = await localJson<{ items?: LocalSyncConflict[] }>(
      `/api/local/sync/conflicts?include_resolved=${includeResolved ? 1 : 0}`
    )
    return Array.isArray(r?.items) ? r.items : []
  } catch {
    return []
  }
}

export async function resolveLocalSyncConflict(
  conflictId: string,
  resolution: LocalSyncResolution
): Promise<{ ok: boolean; conflicts: number } | null> {
  try {
    return await localJson(`/api/local/sync/conflicts/${encodeURIComponent(conflictId)}/resolve`, {
      method: 'POST',
      body: JSON.stringify({ resolution })
    })
  } catch {
    return null
  }
}

/**
 * 把一批 outbox 条目记成失败（引擎侧 attempts+1 + 写退避窗口）。
 *
 * 云端不可达时前端无从 ack，只能把「这批没进账本」回报给本地队列；不回报的话
 * 失败计数永远是 0，下一轮又会把同一批全打一遍。失败静默——连本地引擎都写不进去
 * 时只能等下一轮。
 *
 * ``opts.httpStatus=403``（或 ``errorCode=OWNER_MISMATCH``）时引擎侧改走「阻塞」：
 * 不累加 attempts、不退避，等用户切回正确账号后手动解除。归属错配不会自愈，
 * 记成失败只会让每轮补传都把同一批重打一遍。
 */
/** Retry-After 可能是秒数或 HTTP 日期，统一成秒；解析不出来就忽略 */
function parseRetryAfterHeader(value: unknown): number | undefined {
  if (value == null || value === '') return undefined
  const raw = String(value).trim()
  if (/^\d+$/.test(raw)) return Number(raw) > 0 ? Number(raw) : undefined
  const at = Date.parse(raw)
  if (Number.isNaN(at)) return undefined
  const diff = Math.ceil((at - Date.now()) / 1000)
  return diff > 0 ? diff : undefined
}

export async function markLocalOutboxFailed(
  entryIds: string[],
  error: string,
  opts: { httpStatus?: number; errorCode?: string; retryAfter?: number } = {}
): Promise<void> {  if (!entryIds.length) return
  try {
    await localJson('/api/local/sync-outbox/fail', {
      method: 'POST',
      body: JSON.stringify({
        entry_ids: entryIds,
        error: error.slice(0, 500),
        http_status: opts.httpStatus ?? 0,
        error_code: opts.errorCode ?? '',
        retry_after: opts.retryAfter && opts.retryAfter > 0 ? Math.floor(opts.retryAfter) : 0
      })
    })
  } catch {
    /* 忽略：本地都不可达时这一轮补传本就没开始 */
  }
}

/**
 * 解除阻塞（IF-16）：把 blocked 行放回待补传队列。
 *
 * 只清状态位，不触发立即推送——解除后还是要等下一轮取批被云端接受，
 * 否则一次点击就会把整批被拒事件重推一遍。解除本身不代表补传成功。
 */
export async function unblockLocalOutbox(entryIds: string[], reason = ''): Promise<number> {
  if (!entryIds.length) return 0
  try {
    const r = await localJson<{ unblocked?: number }>('/api/local/sync-outbox/unblock', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds, reason })
    })
    return r?.unblocked ?? 0
  } catch {
    return 0
  }
}

/**
 * 通用 ack：把已成功送到云端的 entryId 标成本机已同步。
 * 成交回执与业务事件共用同一条通路（本机 outbox 只有一张表）。
 */
export async function ackLocalOutbox(entryIds: string[]): Promise<number> {
  if (!entryIds.length) return 0
  try {
    const r = await localJson<{ confirmed?: number }>('/api/local/sync-outbox/ack', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds })
    })
    return r?.confirmed ?? 0
  } catch {
    return 0
  }
}

/** 待上云的业务变更（建议/预警/复盘/记忆/风险），由 mobile-sync 批次推送消费。 */
export interface LocalBusinessChange {
  /** outbox 行 id（ack 用） */
  id: string
  /** 与云端 /quant/mobile/sync/batch 的 table 取值一致 */
  table: string
  rowId: string
  op: 'upsert' | 'delete' | string
  /** 本机改动发生时间（batchId 用它做确定性，重试同批同 id） */
  occurredAt: string
  payloadHash: string
  payload: Record<string, unknown>
}

/**
 * 读待上云的业务变更。
 *
 * 只取 ``business=1``（成交回执走另一条通路，请求体契约不同，混批会被云端整批拒）；
 * 默认按退避窗口过滤（``ready=1``），force=true 是用户手动点「立即同步」。
 */
export async function getLocalBusinessPending(
  limit = 200,
  force = false
): Promise<LocalBusinessChange[]> {
  try {
    const r = await localJson<{ items?: Array<Record<string, any>> }>(
      `/api/local/sync-outbox/pending?limit=${limit}&business=1${force ? '' : '&ready=1'}`
    )
    return (r?.items || []).map((row) => {
      let payload: Record<string, unknown> = {}
      try {
        const parsed = JSON.parse(String(row.payload_json || '{}'))
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) payload = parsed
      } catch {
        payload = {}
      }
      return {
        id: String(row.id || ''),
        table: String(row.table_name || ''),
        rowId: String(row.row_id || ''),
        op: String(row.op || 'upsert'),
        occurredAt: String(row.created_at || ''),
        payloadHash: String(row.payload_hash || ''),
        payload
      }
    })
  } catch {
    return []
  }
}

/** 待补传明细（状态卡「查看明细」用）：引擎侧原始行 + 解析好的 payload。 */
export interface LocalOutboxPendingItem {
  id: string
  /** order_placed / order_cancelled */
  eventType: string
  clientOrderId: string
  channel: string
  /** 已尝试补传次数；>0 表示此前失败过 */
  attempts: number
  lastError: string
  /** 退避窗口结束时间；空 = 下一轮就会重试 */
  nextRetryAt: string
  /** 非空 = 已被跳过、不再参与补传（明细里灰显，可恢复） */
  skipReason: string
  /** 非空 = 已阻塞（403 归属错配），自动补传已停，需人工解除 */
  blockedReason: string
  /** 产生该回执的本机策略 id；空串 = 查不到归属，按仅本机处理 */
  strategyId: string
  createdAt: string
  /** 回执 payload：symbol/side/qty/state/fill_price... */
  payload: Record<string, unknown>
}

/**
 * 读待补传明细（含此前失败的，它们仍在 pending 里等下一轮重试）。
 * ``includeSkipped=true`` 额外带出已跳过的行（明细抽屉要展示"哪些被跳过"）；
 * ``includeBlocked=true`` 额外带出被阻塞的行（否则明细里看不到、也无法解除）。
 * 引擎不可达返回空数组——明细是排障辅助，不能因此弹错误挡住页面。
 */
export async function getLocalOutboxPending(
  limit = 200,
  includeSkipped = false,
  includeBlocked = false
): Promise<LocalOutboxPendingItem[]> {
  try {
    const params = [`limit=${limit}`, 'order=1']
    if (includeSkipped) params.push('include_skipped=1')
    if (includeBlocked) params.push('include_blocked=1')
    const r = await localJson<{ items?: Array<Record<string, any>> }>(
      `/api/local/sync-outbox/pending?${params.join('&')}`
    )
    return (r?.items || []).map((row) => {
      let payload: Record<string, unknown> = {}
      try {
        const parsed = JSON.parse(String(row.payload_json || '{}'))
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) payload = parsed
      } catch {
        payload = {}
      }
      return {
        id: String(row.id || ''),
        eventType: String(row.event_type || ''),
        clientOrderId: String(row.client_order_id || ''),
        channel: String(row.channel || ''),
        attempts: Number(row.attempts || 0),
        lastError: String(row.last_error || ''),
        nextRetryAt: String(row.next_retry_at || ''),
        skipReason: String(row.skip_reason || ''),
        blockedReason: String(row.blocked_reason || ''),
        strategyId: String(row.strategy_id || ''),
        createdAt: String(row.created_at || ''),
        payload
      }
    })
  } catch {
    return []
  }
}

/** 跳过若干条（脏回执 / 用户明确不补传）：引擎侧留 skip_reason，可恢复。 */
export async function markLocalOutboxSkipped(entryIds: string[], reason: string): Promise<void> {
  if (!entryIds.length) return
  try {
    await localJson('/api/local/sync-outbox/skip', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds, reason })
    })
  } catch {
    /* 本地引擎不可达：下一轮再试 */
  }
}

/** 恢复被跳过的条目：回到普通待补传队列。 */
export async function unskipLocalOutbox(entryIds: string[]): Promise<void> {
  if (!entryIds.length) return
  try {
    await localJson('/api/local/sync-outbox/unskip', {
      method: 'POST',
      body: JSON.stringify({ entry_ids: entryIds })
    })
  } catch {
    /* 同上 */
  }
}

/**
 * 补传入口（并发安全）：watch immediate + 快速切模式可能连续触发，
 * 共用同一次 in-flight promise，避免两个请求都读到同一批 pending 而重复入账。
 */
export function syncLocalOrderReceiptsToCloud(force = false): Promise<LocalSyncResult> {
  if (!localSyncInFlight) {
    localSyncInFlight = syncLocalOrderReceiptsToCloudInner(force).finally(() => {
      localSyncInFlight = null
    })
  }
  return localSyncInFlight
}

/** 券商侧持仓（受控端在线才可用；未连接时后端回 503 并给出中文原因） */
export function getLocalTraderPosition() {
  return localJson<{ ok: boolean; status?: string; code?: string; data?: unknown; message?: string }>(
    '/api/trader/position'
  )
}

export interface LocalPaperCashFlow {
  timestamp: string
  /** deposit / withdraw / reset */
  kind: string
  amount: number
  cash_after: number
  note: string
}

export interface LocalPaperSummary {
  initial_cash: number
  cash: number
  positions: Record<string, { qty: number; avg_cost: number; available: number }>
  trades: number
  trading_days: number
  started_at: string
  cash_flows?: LocalPaperCashFlow[]
}

/** 模拟盘账户摘要（本地台账，按成本价，不含实时市值） */
export function getLocalPaperSummaryTyped() {
  return localJson<LocalPaperSummary>('/api/paper-trading/summary')
}

/** 模拟盘买入：只动本地纸面账本，不触碰券商通道 */
export function buyLocalPaper(payload: { symbol: string; qty: number; price: number }) {
  return localJson<Record<string, unknown>>('/api/paper-trading/buy', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

/** 模拟盘卖出：同上，本地账本内撮合 */
export function sellLocalPaper(payload: { symbol: string; qty: number; price: number }) {
  return localJson<Record<string, unknown>>('/api/paper-trading/sell', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

/** 模拟盘即时补结算：刷新 T+1 可用量与交易日（天数按日历推算，点击不会多算一天） */
export function settleLocalPaper() {
  return localJson<{
    settled: boolean
    trading_days: number
    /**
     * 交易日历同步结果。`snapshot` 用本机日历快照、`fqgate` 现问网关、
     * `index` 按上证指数日线反推，`local` 表示三条都没拿到、沿用周一~周五口径。
     */
    calendar?: {
      source: 'snapshot' | 'fqgate' | 'index' | 'local'
      note?: string
      added?: number
      removed?: number
      tradingDays?: number
    }
  }>('/api/paper-trading/settle', {
    method: 'POST'
  })
}

/** 模拟盘入金：只动本机纸面账本，不涉及真实资金划转 */
export function depositLocalPaper(amount: number, note = '') {
  return localJson<{ ok: boolean; cash: number; initial_cash: number }>(
    '/api/paper-trading/deposit',
    { method: 'POST', body: JSON.stringify({ amount, note }) }
  )
}

/** 模拟盘出金：只能取可用现金（不能把持仓市值当现金抽走） */
export function withdrawLocalPaper(amount: number, note = '') {
  return localJson<{ ok: boolean; cash: number; initial_cash: number }>(
    '/api/paper-trading/withdraw',
    { method: 'POST', body: JSON.stringify({ amount, note }) }
  )
}

/** 重置模拟盘：清空持仓/成交/流水，按新本金重来（破坏性操作，UI 必须先二次确认） */
export function resetLocalPaper(initial_cash: number, note = '') {
  return localJson<LocalPaperSummary & { ok: boolean }>('/api/paper-trading/reset', {
    method: 'POST',
    body: JSON.stringify({ initial_cash, note, confirm: true })
  })
}

/**
 * 本机净值曲线：模拟盘取 paper_account.json 成交 + 最新持仓价估值，实盘取本机 live 运行委托成交。
 * 与云端 /quant/monitor/equity-curve 返回同构，前端可共用一套渲染。
 */
export function getLocalPulseEquityCurve(mode: 'SIM' | 'LIVE' = 'SIM') {
  return localJson<EquityCurve>(
    `/api/local-pulse/equity-curve?mode=${encodeURIComponent(mode)}`
  )
}

/** 本机委托分布：最近 N 日按标的聚合买/卖笔数与成交额（不经过云端台账） */
export function getLocalPulseOrderDist(params?: {
  days?: number
  limit?: number
  mode?: 'SIM' | 'LIVE'
}) {
  const qs = new URLSearchParams({
    mode: params?.mode ?? 'SIM',
    days: String(params?.days ?? 1),
    limit: String(params?.limit ?? 8)
  })
  return localJson<OrderDist>(`/api/local-pulse/order-dist?${qs.toString()}`)
}

/** 可转实盘判定：模拟天数与回测胜率双门槛 */
export function getLocalPaperCanGoLive(params: { min_days?: number; backtest_win_rate?: number } = {}) {
  const qs = new URLSearchParams()
  if (params.min_days !== undefined) qs.set('min_days', String(params.min_days))
  if (params.backtest_win_rate !== undefined) qs.set('backtest_win_rate', String(params.backtest_win_rate))
  const suffix = qs.toString() ? `?${qs.toString()}` : ''
  return localJson<Record<string, unknown>>(`/api/paper-trading/can-go-live${suffix}`)
}

/** 某策略的历史回测记录（最近在前） */
export function listLocalStrategyBacktests(id: string) {
  return localJson<{ count: number; items: LocalBacktestRecord[] }>(
    `/api/strategy/${encodeURIComponent(id)}/backtest`
  )
}

export interface LocalBacktestRecord {
  id: string
  strategy_id: string
  /** 后端落库时记录的标的与根数：老记录补画行情折线要用 */
  market?: string
  code?: string
  count?: number
  created_at: string
  market_source?: string | null
  result: LocalBacktestResult
}

// --- 风险三指标（W1-4）------------------------------------------------------
// 三项出自服务端同一份持仓快照；今日盈亏在行情不可用时 value 为 null
// 且带 reason，前端据此显示「不可用」，绝不自行补 0 或用成本价推算。

export interface LocalRiskOverview {
  as_of: string
  source: 'live' | 'paper' | 'none'
  position_count: number
  concentration: {
    max_symbol: string | null
    max_weight_pct: number | null
    basis: 'market_value' | 'cost'
    basis_note: string
    top: { symbol: string; weight_pct: number }[]
  }
  today_pnl: {
    value: number | null
    pct: number | null
    covered: number
    total: number
    /** 因停牌/报价陈旧被剔除的持仓数量：剔除了就要在界面上说出来 */
    excluded_stale?: number
    reason: string | null
  }
  daily_quota: {
    dry_run: boolean
    cap: number | null
    used: number
    remaining: number | null
    used_pct: number | null
    orders: number
    note: string
  }
  /** 模拟盘账户摘要：现金 / 持仓市值 / 总资产 / 今日浮动；行情缺现价时 market_value 为 null */
  paper_account?: {
    cash: number | null
    initial_cash: number | null
    position_cost: number | null
    market_value: number | null
    total_asset: number | null
    total_pnl: number | null
    today_pnl: number | null
    today_pnl_pct: number | null
    quote_complete: boolean
    position_count: number
  } | null
  quotes: { online: boolean; error: string | null }
  live_error?: string | null
}

/** 集中度 / 今日盈亏 / 日内额度（服务端算，前端只展示） */
export function getLocalRiskOverview() {
  return localJson<LocalRiskOverview>('/api/risk/overview')
}

// --- T22 游客数据导入（GUEST → PERSON）-------------------------------------
// 首次登录**只查询不导入**：先拿数量给用户看，点“导入”才真的复制。
// 复制而非搬移：退出登录后游客数据还在；登录态原有数据一条不动。

export interface GuestDataPreview {
  strategies: number
  backtests: number
  memories: number
  advices: number
  signals: number
  total: number
  already_adopted: boolean
  adopted_at: string | null
  /** P6：会与个人空间重复的条数（复制一律新建 id，不撞主键，但界面会出现两份） */
  conflicts?: { strategies: number; advices: number }
  /** 给用户看的中文提示（预览阶段就该知道重复后果） */
  warnings?: string[]
}

export interface GuestDataAdoptResult {
  ok: boolean
  already_adopted: boolean
  adopted_at?: string
  copied: Record<string, number>
  empty?: boolean
}

export function getGuestDataPreview() {
  return localJson<GuestDataPreview>('/api/local/adopt/preview')
}

/** 显式导入：必须 confirm=true，后端缺省 false 会回 400 */
export function adoptGuestData() {
  return localJson<GuestDataAdoptResult>('/api/local/adopt', {
    method: 'POST',
    body: JSON.stringify({ confirm: true })
  })
}

// --- 策略运行（单机模式闭环：运行策略 = sim / live）--------------------------
// 运行实例 = 已保存策略 × 模式（sim=模拟盘 / live=实盘通道）× 标的列表；
// 引擎侧按交易时段轮询：窗口重放策略 → 最新 bar 信号 → 同日去重 → 执行。

export interface LocalRunChannel {
  code: string
  label: string
  ready: boolean
  blockReason: string
}

/** 实盘通道白名单（fqgate / guling-trader）+ 就绪探测，启动弹窗的数据源 */
export function listLocalRunChannels() {
  return localJson<{ count: number; items: LocalRunChannel[] }>('/api/run/channels')
}

export interface LocalRun {
  id: string
  strategyId: string
  strategyName: string
  mode: 'sim' | 'live' | string
  /** sim 固定 paper；live 为 fqgate | guling */
  channel: string
  symbols: string[]
  /** 标的来源：user=启动时手填；strategy=策略自带；auto=留空后开盘自动选股 */
  symbolsSource?: 'user' | 'strategy' | 'auto' | string
  capital: number
  tickInterval: number
  status: 'running' | 'stopped' | 'error' | string
  /** trading=盯盘；waiting_open=非交易时段等待开盘 */
  phase?: 'trading' | 'waiting_open' | 'stopped' | string
  /** 下一交易时段开始时间（ISO，仅 waiting_open 有值） */
  nextOpenAt?: string
  lastError: string
  tickCount: number
  lastTickAt: string
  createdAt: string
  stoppedAt: string
  /** 本 run 跟踪的持仓（live 卖出按它计算） */
  positions: Record<string, number>
  /** 执行账户 slot（本机 accounts，0=未指定） */
  accountSlot?: number
}

export interface LocalRunEvent {
  id: number
  ts: string
  kind: 'signal' | 'order' | 'error' | 'info' | string
  symbol: string
  side: string
  qty: number
  price: number
  /** JSON 文本（signalDate / marketSource / reason …） */
  detail: string
}

/** 启动策略运行：live 通道未就绪、策略不存在、重复运行等 → 400 带中文原因 */
export function startLocalRun(payload: {
  strategyId: string
  mode: 'sim' | 'live'
  channel?: string
  symbols: string[]
  capital?: number
  tickInterval?: number
  /** 执行账户 slot（本机账户管理里的序号），引擎会校验存在且已启用 */
  accountSlot?: number
}) {
  return localJson<LocalRun>('/api/runs', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

export function listLocalRuns(status?: string) {
  const qs = status ? `?status=${encodeURIComponent(status)}` : ''
  return localJson<{ count: number; items: LocalRun[] }>(`/api/runs${qs}`)
}

export function getLocalRunDetail(id: string, eventsLimit = 50) {
  return localJson<LocalRun & { events: LocalRunEvent[] }>(
    `/api/runs/${encodeURIComponent(id)}?events_limit=${eventsLimit}`
  )
}

export function stopLocalRun(id: string) {
  return localJson<LocalRun>(`/api/runs/${encodeURIComponent(id)}/stop`, { method: 'POST' })
}

export function deleteLocalRun(id: string) {
  return localJson<{ deleted: string }>(`/api/runs/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

/** 手动触发一次信号探测与执行（不受交易时段限制，用于验证链路 / 离线演示） */
export function tickLocalRun(id: string) {
  return localJson<{ executed: Record<string, unknown>[]; skipped: Record<string, unknown>[] }>(
    `/api/runs/${encodeURIComponent(id)}/tick`,
    { method: 'POST' }
  )
}

// --- 能力解锁状态（实盘 / 风控强平）-----------------------------------------
// 2026-11-20 起取消兑换：引擎 status 恒返回全部已解锁，redeem 接口保留形状不再校验码。
// 前端已无兑换入口（config/rewards.ts 恒解锁），下面这些封装留给诊断脚本与旧调用。

export type RewardFeature = 'live_trading' | 'risk_control'

export interface RewardFeatureStatus {
  key: RewardFeature
  name: string
  unlocked: boolean
  unlockedAt: string
}

export interface RewardStatus {
  features: RewardFeatureStatus[]
  unlocked: Record<RewardFeature, boolean>
}

export function getLocalRewardStatus() {
  return localJson<RewardStatus>('/api/rewards/status')
}

export function redeemLocalReward(code: string) {
  return localJson<{
    ok: boolean
    code: string
    unlocked: RewardFeature[]
    status: RewardStatus
  }>('/api/rewards/redeem', {
    method: 'POST',
    body: JSON.stringify({ code })
  })
}

// --- 本机风控：自动扫描 + 手动强平 ------------------------------------------

export type RiskRuleType =
  | 'STOP_LOSS'
  | 'MAX_LOSS_AMOUNT'
  | 'TAKE_PROFIT'
  | 'MAX_HOLDING_TIME'
  | 'TRAILING_STOP'
  | 'EOD_CLOSE'

export interface LocalRiskRule {
  type: RiskRuleType | string
  name: string
  enabled: boolean
  params: Record<string, number | string>
  priority: number
  scope: 'POSITION' | 'SYSTEM' | string
}

export interface LocalRiskPosition {
  symbol: string
  qty: number
  available: number
  avgCost: number
  lastPrice: number
  priceSource: 'market' | 'cost' | string
  pnl: number
  pnlPct: number
  highestPrice: number
  openedAt: string
}

export interface LocalRiskLivePosition {
  symbol: string
  qty: number
  avgCost: number
  lastPrice: number
  priceSource: 'market' | 'none' | string
  pnl: number
  pnlPct: number
  highestPrice: number
  openedAt: string
  runId: string
  channel: string
  /** 运行实例没有回写成本价：只告警不强平，界面要显式标出 */
  costMissing: boolean
}

export interface LocalRiskEvent {
  id: number
  ts: string
  symbol: string
  rule: string
  reason: string
  qty: number
  price: number
  ok: boolean
  detail: Record<string, unknown>
}

export interface LocalRiskStatus {
  unlocked: boolean
  enabled: boolean
  /** 实盘兜底强平独立开关：默认关闭，避免开启模拟盘风控就自动卖真实持仓 */
  liveEnabled: boolean
  rules: LocalRiskRule[]
  trading: boolean
  positions: LocalRiskPosition[]
  /** 在跑实盘实例的持仓（后台兜底守护的标的），与模拟盘 positions 分开 */
  livePositions: LocalRiskLivePosition[]
  events: LocalRiskEvent[]
  liveNote: string
}

export function getLocalRiskControl() {
  return localJson<LocalRiskStatus>('/api/risk/control')
}

export function updateLocalRiskControl(payload: {
  enabled?: boolean
  liveEnabled?: boolean
  rules?: Array<Pick<LocalRiskRule, 'type' | 'enabled' | 'params' | 'priority' | 'scope'>>
}) {
  return localJson<{ enabled: boolean; liveEnabled: boolean; rules: LocalRiskRule[] }>(
    '/api/risk/control',
    {
      method: 'PUT',
      body: JSON.stringify(payload)
    }
  )
}

export function forceCloseLocalRisk() {
  return localJson<{
    closed: { symbol: string; qty: number; price: number }[]
    skipped: { symbol: string; reason: string }[]
    status: LocalRiskStatus
  }>('/api/risk/force-close', { method: 'POST' })
}

// --- 账户管理（多账户，方案 4.9）-------------------------------------------
// slot 对应 guling-trader 的账号序号（从 1 开始）；切换前引擎会拦在飞委托与待确认建议。

export interface LocalAccount {
  slot: number
  name: string
  broker: string
  account_no: string
  enabled: boolean
  /** 该账户的分配资金（元）：新建时填的初始额度，启动策略时默认带出；0=未分配 */
  capital?: number
  /** 交易费用口径：不同账户可不同；缺省沿用系统默认 */
  commission_rate?: number
  min_commission?: number
  stamp_duty_rate?: number
  transfer_fee_rate?: number
}

export interface LocalAccountsState {
  current_slot: number
  current: LocalAccount | null
  accounts: LocalAccount[]
}

export function getLocalAccounts() {
  return localJson<LocalAccountsState>('/api/accounts')
}

export function createLocalAccount(payload: Partial<LocalAccount>) {
  return localJson<LocalAccount>('/api/accounts', {
    method: 'POST',
    body: JSON.stringify(payload)
  })
}

export function updateLocalAccount(slot: number, payload: Partial<LocalAccount>) {
  return localJson<LocalAccount>(`/api/accounts/${slot}`, {
    method: 'PUT',
    body: JSON.stringify(payload)
  })
}

export function deleteLocalAccount(slot: number) {
  return localJson<{ deleted: number }>(`/api/accounts/${slot}`, { method: 'DELETE' })
}

/** 安全切换：引擎侧校验在飞委托 / 待确认建议，被拦时抛出带原因的 409 */
export function switchLocalAccount(slot: number) {
  return localJson<{ switched: boolean; reason?: string; current_slot: number; account?: LocalAccount }>(
    `/api/accounts/${slot}/switch`,
    { method: 'POST' }
  )
}

// --- 渠道管理（行情 FQGate + 交易通道）---------------------------------------

/** 启用前置：ready=false 时 blockers 说明缺什么，blocker_codes 给出机器可读原因 */
export interface LocalChannelEnablement {
  ready?: boolean
  blockers?: string[]
  blocker_codes?: string[]
  warnings?: string[]
}

export interface LocalChannelPregate {
  status?: string
  live_allowed?: boolean
  block_reason?: string
  fields?: Record<string, unknown>
  details?: Record<string, unknown>
  probed_at?: number
}

export interface LocalTradeChannel {
  spec?: {
    code?: string
    label?: string
    desktop_supported?: boolean
    capabilities?: string[]
    notes?: string
    [key: string]: unknown
  }
  pregate?: LocalChannelPregate
  enablement?: LocalChannelEnablement
  contract_gate_ready?: boolean
  contract_gate_enforced?: boolean
}

export interface LocalTradeChannelsResult {
  ok: boolean
  channels: LocalTradeChannel[]
}

/** 全通道协议状态；force=true 绕过 PreGate 的 5s 缓存（界面上叫"重新探测"） */
export function getLocalTradeChannels(force = false) {
  return localJson<LocalTradeChannelsResult>(`/api/trade-channels?force=${force ? 'true' : 'false'}`)
}

export interface LocalTradeConfig {
  ok: boolean
  allowLive: boolean
  /** 引擎被 QD_FQGATE_TRADE_ALLOW_LIVE 显式钉住时 UI 开关不生效（界面据此置灰并解释） */
  envOverride?: boolean
}

/** 实盘发包开关当前值 */
export function getLocalTradeConfig() {
  return localJson<LocalTradeConfig>('/api/trade-config')
}

/** 翻转 fqgate 实盘发包开关（引擎侧持久化，翻转即时生效无需重启） */
export function setLocalTradeConfig(allowLive: boolean) {
  return localJson<{ ok: boolean; allowLive: boolean }>('/api/trade-config', {
    method: 'POST',
    body: JSON.stringify({ allowLive })
  })
}

/** FQGate 本机进程态（发现到的 exe 路径 + 是否在跑；只读，不会触发启动） */
export interface LocalFqgateStatus {
  ok: boolean
  exe_path?: string | null
  process_running?: boolean | null
  last_action?: string
  last_error?: string | null
}

export function getLocalFqgateStatus() {
  return localJson<LocalFqgateStatus>('/api/local-fqgate/status')
}

export interface LocalFqgateLaunchResult {
  ok: boolean
  launched: boolean
  running: boolean
  exe_path?: string | null
  /** already_running：已在跑不重复拉起；exe_not_found：没装或路径没配；launch_failed：Popen 失败 */
  reason?: 'already_running' | 'exe_not_found' | 'launch_failed' | null
  message?: string
}

/** 用户点「启动 FQGate.exe」：拉起外部网关；不自动、不监护重拉（掉了再点一次） */
export function launchLocalFqgate() {
  return localJson<LocalFqgateLaunchResult>('/api/local-fqgate/launch', { method: 'POST' })
}

/** 实盘资金账户同步：引擎只读回查券商端资金/持仓快照（字段名与 FQGate /v2/trade/summary 一致） */
export interface LocalChannelAccount {
  ok: boolean
  channel: string
  /** ok=false 时的原因（如插件不可用） */
  message?: string
  account: {
    accountId?: string
    accountName?: string
    tradingMode?: string
    loggedIn?: boolean
    /** 总资产（元） */
    totalAsset?: number | null
    /** 可用资金（元） */
    availableAmount?: number | null
    /** 持仓市值（元） */
    marketValue?: number | null
    /** 当日盈亏（元），券商不提供时为 null */
    dayProfit?: number | null
    /** 累计盈亏（元），券商不提供时为 null */
    totalProfit?: number | null
    positionRowCount?: number
    positions?: Array<Record<string, unknown>>
    /** 快照部分字段缺失时为 true（missingFields/warnings 说明缺什么） */
    partial?: boolean
    missingFields?: string[]
    warnings?: string[]
    observedAtUtc?: string
  }
}

/** 读取实盘资金账户快照（channel=fqgate；只读，不涉及发包） */
export function getLocalChannelAccount(channel = 'kktrade') {
  return localJson<LocalChannelAccount>(`/api/channel/account?channel=${encodeURIComponent(channel)}`)
}

// ── 策略信号台账（strategy_signal → advice 闭环）─────────────────────────────
// 后端：POST /api/signals（策略产信号，自动冲突检测）、GET /api/signals（台账）、
//       POST /api/signals/{id}/resolve（用户裁决冲突）。
// 与「待确认建议」是上下游：无冲突的信号自动转成 advice（同一张 advice 表），
// 所以工作台的「待你处理」能看到策略产生的建议；冲突信号留在这里等人裁决。
// 实盘实例自动成交的信号以 auto_executed 直接落 executed（只审计、不转建议，防重复下单）。

/** 信号冲突状态：pending 待处理 / converted 已转建议 / conflict 冲突待裁决 /
 *  merged 同向合并 / rejected 已拒绝 / executed 已成交（auto_executed 审计记录） */
export type LocalSignalStatus =
  | 'pending' | 'converted' | 'conflict' | 'merged' | 'rejected' | 'executed'
  | string

export interface LocalSignal {
  id: string
  strategy_id: string
  /** 转成建议后的 advice id；executed / 冲突信号为 null */
  advice_id: string | null
  symbol: string
  market: string
  side: 'buy' | 'sell' | string
  qty: number
  price_ref: number | null
  /** 成交价：executed 有值；未成交为空 */
  fill_price?: number | null
  /** 成交金额 = 成交价/参考价 × 数量 */
  amount?: number | null
  commission?: number | null
  stamp_duty?: number | null
  transfer_fee?: number | null
  total_fee?: number | null
  /** paper=模拟盘实扣；estimated=按账户费率估算 */
  fee_source?: string
  /** 执行账户与费率快照：不同账户费率不同 */
  account_slot?: number
  account_name?: string
  fee_profile?: {
    commission_rate?: number
    min_commission?: number
    stamp_duty_rate?: number
    transfer_fee_rate?: number
  } | null
  stop_loss: number | null
  reason: string
  conflict_status: LocalSignalStatus
  /** conflict 状态下指向对方信号 id */
  conflict_with: string | null
  /** true = 模拟盘信号，false = 实盘信号（来自 auto_executed 成交审计） */
  is_paper: boolean
  created_at: string
}

export interface LocalSignalList {
  count: number
  items: LocalSignal[]
}

/**
 * 策略信号台账。
 * `is_paper` 是模拟/实盘互斥的关键过滤：模拟视图传 true、实盘视图传 false，
 * 绝不在同一张表里并列两种口径。
 */
export function listLocalSignals(
  params: { strategy_id?: string; symbol?: string; conflict_status?: string; is_paper?: boolean } = {}
) {
  const qs = new URLSearchParams()
  if (params.strategy_id) qs.set('strategy_id', params.strategy_id)
  if (params.symbol) qs.set('symbol', params.symbol)
  if (params.conflict_status) qs.set('conflict_status', params.conflict_status)
  if (params.is_paper !== undefined) qs.set('is_paper', params.is_paper ? 'true' : 'false')
  const suffix = qs.toString()
  return localJson<LocalSignalList>(`/api/signals${suffix ? `?${suffix}` : ''}`)
}

/**
 * 裁决冲突信号：accept=true 本信号转建议、对方拒绝；false 反之。
 * 后端只收 { accept }、无 nonce/PIN，所以前端必须自行做二次确认；
 * 本接口不直接下单，转出的建议仍要走 decideLocalAdvice 的 PIN 闸门。
 */
export function resolveLocalSignal(signalId: string, accept: boolean) {
  return localJson<LocalSignal>(`/api/signals/${encodeURIComponent(signalId)}/resolve`, {
    method: 'POST',
    body: JSON.stringify({ accept }),
  })
}

