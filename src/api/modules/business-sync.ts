/**
 * 业务事件上云消费端（P3）：把本机 outbox 里的业务变更按批次推给云端。
 *
 * 契约在 `mobile-sync.ts`（只 push 不 pull、请求体禁带归属字段、batchId 确定性）。
 * 这里只做编排，三件事必须钉住：
 *
 * 1. **确定性 batchId**：同一批（同 deviceId + 同 asOf）重试得到同一个 id，云端按
 *    (owner, batchId) 去重——所以 asOf 取"这一批里最早的产生时间"，不是 now()。
 *    取 now() 会让每次重试都变成新批次，等于放弃去重。
 * 2. **整批才算成功**：云端 ack 只给 accepted/duplicated 计数，没有逐条 id。
 *    只有 accepted+duplicated ≥ 条数才 ack 本机全部行；否则一条都不 ack
 *    （宁可下一轮重投，也不能把"没进去的那条"标成已同步）。
 * 3. **错误分级**：401 不记失败（重新登录就该立刻能补）、403 记 blocked（归属错配
 *    不可自愈），其余才进退避。与成交回执通路的口径完全一致。
 */
import { ackLocalOutbox, getLocalBusinessPending, markLocalOutboxFailed } from '@/api/modules/local'
import {
  createSyncBatch,
  pushSyncBatch,
  SyncAuthError,
  SyncOwnerMismatchError,
  SyncRateLimitedError,
  type SyncOutboxItem,
  type SyncTable
} from '@/api/modules/mobile-sync'

export interface BusinessPushResult {
  ok: boolean
  pushed: number
  accepted: number
  duplicated: number
  pendingLeft: number
  blocked?: number
  error?: string
}

/** 单批上限：与云端接收端的单批容量一致，超出会让整批变慢且更易超时 */
const BATCH_LIMIT = 200

const DEVICE_ID_KEY = 'kk.deviceId'

/**
 * 本机设备标识（只存 localStorage，不出网、不含任何账号信息）。
 * 用来拼 batchId 的确定性前缀；换设备就是新设备，云端按 batchId 去重不会串。
 */
export function getDeviceId(): string {
  try {
    const saved = localStorage.getItem(DEVICE_ID_KEY)
    if (saved) return saved
    const generated =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : `dev-${Math.random().toString(36).slice(2, 12)}`
    localStorage.setItem(DEVICE_ID_KEY, generated)
    return generated
  } catch {
    // 隐私模式/存储不可写：退化成本次会话内稳定的临时 id，仍能保证同轮重试幂等
    return `dev-ephemeral-${Math.random().toString(36).slice(2, 12)}`
  }
}

function toItem(change: {
  table: string
  rowId: string
  op: string
  payloadHash: string
  payload: Record<string, unknown>
  occurredAt: string
}): SyncOutboxItem {
  return {
    table: change.table as SyncTable,
    rowId: change.rowId,
    op: change.op === 'delete' ? 'delete' : 'upsert',
    payloadHash: change.payloadHash,
    payload: change.payload,
    occurredAt: change.occurredAt
  }
}

let inFlight: Promise<BusinessPushResult> | null = null

async function pushInner(force: boolean): Promise<BusinessPushResult> {
  const changes = await getLocalBusinessPending(BATCH_LIMIT, force)
  if (!changes.length) {
    return { ok: true, pushed: 0, accepted: 0, duplicated: 0, pendingLeft: 0 }
  }

  // asOf 取最早发生时间：批内容不变 → batchId 不变 → 云端去重命中
  const asOf = changes.reduce(
    (min, c) => (c.occurredAt && c.occurredAt < min ? c.occurredAt : min),
    changes[0].occurredAt || ''
  )
  const batch = createSyncBatch({
    deviceId: getDeviceId(),
    asOf: asOf || new Date().toISOString(),
    items: changes.map(toItem)
  })

  const ids = changes.map((c) => c.id)
  try {
    const ack = await pushSyncBatch(batch)
    const covered = ack.accepted + ack.duplicated
    if (covered < changes.length) {
      // 部分未落库：一条都不标已同步，交给下一轮重投（同 batchId，云端幂等）
      await markLocalOutboxFailed(ids, `云端只确认 ${covered}/${changes.length} 条业务变更`)
      return { ok: false, pushed: changes.length, accepted: ack.accepted,
               duplicated: ack.duplicated, pendingLeft: changes.length,
               error: '云端未全部确认' }
    }
    await ackLocalOutbox(ids)
    return { ok: true, pushed: changes.length, accepted: ack.accepted,
             duplicated: ack.duplicated, pendingLeft: 0 }
  } catch (e) {
    const msg = e instanceof Error ? e.message : String(e)
    if (e instanceof SyncAuthError) {
      // 登录态失效：不记失败，等用户重新登录后同一批自然重投
      return { ok: false, pushed: changes.length, accepted: 0, duplicated: 0,
               pendingLeft: changes.length, error: msg }
    }
    if (e instanceof SyncOwnerMismatchError) {
      await markLocalOutboxFailed(ids, msg, {
        httpStatus: 403, errorCode: e.code || 'OWNER_MISMATCH'
      })
      return { ok: false, pushed: changes.length, accepted: 0, duplicated: 0,
               pendingLeft: changes.length, blocked: changes.length, error: msg }
    }
    if (e instanceof SyncRateLimitedError) {
      // 429/503：带 Retry-After 时按云端要求退避，本地窗口不会短于它
      await markLocalOutboxFailed(ids, msg, {
        httpStatus: 429, retryAfter: e.retryAfter
      })
      return { ok: false, pushed: changes.length, accepted: 0, duplicated: 0,
               pendingLeft: changes.length, error: msg }
    }
    await markLocalOutboxFailed(ids, msg)
    return { ok: false, pushed: changes.length, accepted: 0, duplicated: 0,
             pendingLeft: changes.length, error: msg }
  }
}

/** 并发安全入口：定时器与用户手动触发共用同一次，避免两批同时推进重复写。 */
export function pushLocalBusinessChanges(force = false): Promise<BusinessPushResult> {
  if (!inFlight) {
    inFlight = pushInner(force).finally(() => { inFlight = null })
  }
  return inFlight
}
