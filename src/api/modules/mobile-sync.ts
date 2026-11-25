/**
 * M0-7 同步通道客户端骨架（桌面侧 → 云端，单向 push）
 *
 * 这一层只做一件事：把本机 outbox 里的一批变更 POST 给云端接收端点。
 * 三条硬规则（对应 V2 rev.1 的 R1，写进代码而不是只写进文档）：
 *
 * 1. **归属不随请求体走**。请求体里禁止出现 owner_id / ownerId / user_id 之类字段，
 *    云端一律从 Bearer token 派生归属；客户端带上别人的 id 应当被 403 拒掉，
 *    而这一层在发请求前就会先自查并抛 `SyncContractError`（宁可本地失败，不要发出去被 200）。
 * 2. **只 push，不 pull**。云端不允许反向拉 `127.0.0.1`（评审 P1：云不可达客户端）。
 * 3. **幂等靠确定性 batchId**。同一 (deviceId, asOf) 重试得到同一个 batchId，
 *    服务端按 (owner, batchId) 去重，所以网络重试不会写重。
 */
import { platformFetch, getApiBaseUrl } from '@/config/server'
import { useUserStore } from '@/stores/user'

/** 云端接收端点（与 V2 的 `POST /quant/mobile/sync/batch` 一致；网关根路径由 base 决定） */
export const SYNC_INBOX_PATH = '/quant/mobile/sync/batch'

/** 契约版本：字段形状变更时必须同时改云端与这里，服务端据此拒掉旧客户端 */
export const SYNC_SCHEMA_VERSION = '1'

export type SyncTable = 'advice' | 'alert' | 'review' | 'memory' | 'risk'

export interface SyncOutboxItem {
  table: SyncTable
  /** 本机行主键（云端只做存档与展示，不参与业务主键） */
  rowId: string
  op: 'upsert' | 'delete'
  /** 行内容的摘要，用于服务端判断是否真的变了（同摘要不重复写） */
  payloadHash: string
  payload: Record<string, unknown>
  /** 本机发生时间，ISO8601 带时区 */
  occurredAt: string
}

export interface SyncBatch {
  batchId: string
  deviceId: string
  /** 批快照时间，ISO8601 带时区；服务端据此判断数据新鲜度 */
  asOf: string
  items: SyncOutboxItem[]
}

export interface SyncAck {
  accepted: number
  duplicated: number
  /** 服务端落库时间，客户端不据此改本机时间 */
  serverAsOf: string | null
}

/** 契约被违反（本地自查发现），属于代码错误，不是网络错误 */
export class SyncContractError extends Error {
  path: string
  constructor(message: string, path: string) {
    super(message)
    this.name = 'SyncContractError'
    this.path = path
  }
}

/** 401：token 失效或未登录，调用方应停止重试并提示重新登录 */
export class SyncAuthError extends Error {
  constructor(message = '云端同步拒绝：登录态失效') {
    super(message)
    this.name = 'SyncAuthError'
  }
}

/** 403：token 与请求体归属不一致（越权），调用方不得重试 */
export class SyncOwnerMismatchError extends Error {
  code: string
  constructor(message = '云端同步拒绝：归属与登录态不一致（403）', code = 'OWNER_MISMATCH') {
    super(message)
    this.name = 'SyncOwnerMismatchError'
    this.code = code
  }
}

/**
 * 429/503：云端要求稍后再来。``retryAfter`` 是 Retry-After 解析出的秒数，
 * 调用方把它回写给本机 outbox，退避窗口就不会比云端要求的更短。
 */
export class SyncRateLimitedError extends Error {
  retryAfter?: number
  constructor(message = '云端同步限流（429）', retryAfter?: number) {
    super(message)
    this.name = 'SyncRateLimitedError'
    this.retryAfter = retryAfter
  }
}

/** Retry-After 既可能是秒数，也可能是 HTTP 日期；解析失败返回 undefined */
export function parseRetryAfter(value: string | null | undefined): number | undefined {
  if (!value) return undefined
  const raw = String(value).trim()
  if (/^\d+$/.test(raw)) {
    const secs = Number(raw)
    return secs > 0 ? secs : undefined
  }
  const at = Date.parse(raw)
  if (Number.isNaN(at)) return undefined
  const diff = Math.ceil((at - Date.now()) / 1000)
  return diff > 0 ? diff : undefined
}

const FORBIDDEN_OWNER_KEYS = ['owner_id', 'ownerId', 'owner', 'user_id', 'userId', 'tenant_id', 'tenantId']

/** 深度扫描请求体，命中归属字段就抛错（返回命中的 JSON 路径便于定位） */
export function assertNoOwnerFields(value: unknown, path = '$'): void {
  if (Array.isArray(value)) {
    value.forEach((v, i) => assertNoOwnerFields(v, `${path}[${i}]`))
    return
  }
  if (!value || typeof value !== 'object') return
  for (const [k, v] of Object.entries(value as Record<string, unknown>)) {
    if (FORBIDDEN_OWNER_KEYS.includes(k)) {
      throw new SyncContractError(`同步请求体不得携带归属字段 ${k}（归属由 token 派生）`, `${path}.${k}`)
    }
    assertNoOwnerFields(v, `${path}.${k}`)
  }
}

/**
 * 确定性批号：同一设备同一时点重试得到同一个 id，服务端据此去重。
 * 刻意不用随机数/时间戳——那会让每次重试都变成一次新写入。
 */
export function makeBatchId(deviceId: string, asOf: string): string {
  return `${deviceId}@${asOf}`
}

export function createSyncBatch(input: {
  deviceId: string
  asOf: string
  items: SyncOutboxItem[]
}): SyncBatch {
  const batch: SyncBatch = {
    batchId: makeBatchId(input.deviceId, input.asOf),
    deviceId: input.deviceId,
    asOf: input.asOf,
    items: input.items
  }
  assertNoOwnerFields(batch)
  return batch
}

function authHeaders(token: string): Record<string, string> {
  return {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
    'X-Client-Type': 'desktop',
    'X-Sync-Schema': SYNC_SCHEMA_VERSION
  }
}

function failFromStatus(status: number, body: unknown, headers?: Headers): never {
  const detail =
    body && typeof body === 'object'
      ? String((body as { msg?: unknown; message?: unknown; detail?: unknown }).msg ??
          (body as { message?: unknown }).message ??
          (body as { detail?: unknown }).detail ??
          '')
      : ''
  if (status === 401) throw new SyncAuthError(detail || undefined)
  if (status === 403) throw new SyncOwnerMismatchError(detail || undefined)
  if (status === 429 || status === 503) {
    throw new SyncRateLimitedError(
      detail || `云端同步限流 (${status})`,
      parseRetryAfter(headers?.get('retry-after'))
    )
  }
  throw new Error(`云端同步失败 (${status})${detail ? `：${detail}` : ''}`)
}

/**
 * 推一批变更到云端。
 * `baseUrl` 缺省取网关地址；本地假接收端技验时传 `http://127.0.0.1:18790`。
 * 单次调用只发一次请求：401/403 都不可重试，网络错误由调用方决定是否重投（同 batchId 幂等）。
 */
export async function pushSyncBatch(
  batch: SyncBatch,
  options: { baseUrl?: string; token?: string } = {}
): Promise<SyncAck> {
  // 发出去之前先自查：伪造归属是代码缺陷，不该占用一次云端往返
  assertNoOwnerFields(batch)

  const base = (options.baseUrl ?? getApiBaseUrl()).replace(/\/+$/, '')
  const userStore = useUserStore()
  const token = options.token ?? userStore.token
  if (!token) throw new SyncAuthError('未登录或 token 缺失，无法推送同步批次')

  const resp = await platformFetch(`${base}${SYNC_INBOX_PATH}`, {
    method: 'POST',
    headers: authHeaders(token),
    body: JSON.stringify(batch)
  })

  let body: unknown = null
  try {
    body = await resp.json()
  } catch {
    /* 空响应体（假接收端可能不返回 JSON）按状态码处理 */
  }

  if (!resp.ok) failFromStatus(resp.status, body, resp.headers)

  const data = (body && typeof body === 'object' && 'data' in (body as Record<string, unknown>)
    ? (body as Record<string, unknown>).data
    : body) as SyncAck | null

  return {
    accepted: typeof data?.accepted === 'number' ? data.accepted : batch.items.length,
    duplicated: typeof data?.duplicated === 'number' ? data.duplicated : 0,
    serverAsOf: typeof data?.serverAsOf === 'string' ? data.serverAsOf : null
  }
}
