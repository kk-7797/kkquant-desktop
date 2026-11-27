/**
 * 云端增量拉取编排（P4 / 6.2.6）。
 *
 * 方向是固定的：**桌面端去云端取 changes，再交给本机引擎应用**。本机引擎不出网，
 * 云端也不许回连 127.0.0.1（C-01/C-02）——所以"拉"发生在这一层，落库在
 * `/api/local/sync/apply`。
 *
 * 三条纪律（对应 6.2.6 的六步）：
 * 1. `since` 必须读本机游标，**不能从 0 重拉**：读不到游标说明引擎不可达，本轮直接放弃；
 * 2. 一次拉取最多 5 页，每页应用成功后才用 `nextSeq` 作为下一页的 since，
 *    某一页应用失败就立刻停——服务端游标停在失败前一页，下次重放幂等；
 * 3. 拉取不写本机执行态：应用结果是 applied/skipped/conflicts，冲突交给人裁决。
 */
import { useUserStore } from '@/stores/user'
import { platformFetch, getApiBaseUrl } from '@/config/server'
import {
  applyLocalSyncChanges,
  getLocalSyncCursor,
  type LocalSyncChange,
  type LocalSyncStream
} from '@/api/modules/local'

export const SYNC_CHANGES_PATH = '/quant/sync/changes'
const PAGE_LIMIT = 200
const MAX_PAGES = 5

export interface CloudChangesPage {
  items: LocalSyncChange[]
  nextSeq: number
  hasMore: boolean
}

export interface PullResult {
  ok: boolean
  stream: LocalSyncStream
  pages: number
  applied: number
  skipped: number
  conflicts: number
  cursor: number
  error?: string
}

function authHeaders(token: string): Record<string, string> {
  return {
    'Content-Type': 'application/json',
    Authorization: `Bearer ${token}`,
    'X-Client-Type': 'desktop'
  }
}

/** 单页取云端变更。401/403 直接抛出（不可重试），其余状态抛普通 Error。 */
export async function fetchCloudChanges(
  options: { stream: LocalSyncStream; since: number; limit?: number;
             baseUrl?: string; token?: string }
): Promise<CloudChangesPage> {
  const base = (options.baseUrl ?? getApiBaseUrl()).replace(/\/+$/, '')
  const token = options.token ?? useUserStore().token
  if (!token) throw new Error('未登录，无法拉取云端变更')
  const limit = options.limit ?? PAGE_LIMIT
  const url =
    `${base}${SYNC_CHANGES_PATH}?stream=${encodeURIComponent(options.stream)}` +
    `&since=${encodeURIComponent(String(options.since))}&limit=${limit}`
  const resp = await platformFetch(url, { method: 'GET', headers: authHeaders(token) })
  let body: unknown = null
  try {
    body = await resp.json()
  } catch {
    body = null
  }
  if (!resp.ok) {
    const detail =
      body && typeof body === 'object'
        ? String((body as { msg?: unknown }).msg ?? (body as { message?: unknown }).message ?? '')
        : ''
    throw new Error(`拉取失败 (${resp.status})${detail ? `：${detail}` : ''}`)
  }
  const data = (body && typeof body === 'object' && 'data' in body
    ? (body as { data: unknown }).data
    : body) as Partial<CloudChangesPage> | null
  return {
    items: Array.isArray(data?.items) ? (data!.items as LocalSyncChange[]) : [],
    nextSeq: typeof data?.nextSeq === 'number' ? data.nextSeq : options.since,
    hasMore: Boolean(data?.hasMore)
  }
}

let inFlight: Promise<PullResult> | null = null

async function pullInner(stream: LocalSyncStream): Promise<PullResult> {
  const since = await getLocalSyncCursor(stream)
  if (since === null) {
    // 引擎不可达：不当作 since=0 重拉（那会把整条流重放一遍）
    return { ok: false, stream, pages: 0, applied: 0, skipped: 0, conflicts: 0,
             cursor: 0, error: '本机引擎不可达' }
  }
  let cursor = since
  let pages = 0
  let applied = 0
  let skipped = 0
  let conflicts = 0
  while (pages < MAX_PAGES) {
    let page: CloudChangesPage
    try {
      page = await fetchCloudChanges({ stream, since: cursor })
    } catch (e) {
      // 云端没上这条接口（本地/自建网关常见 404）时不要把异常抛给调用方：
      // 账户页是 `void pullAllStreams().then(...)`，抛出去就是一条未处理 Promise
      // 异常 + 控制台红字，而实际只是"这版网关还没实现增量拉取"。
      const message = (e as Error)?.message || '拉取云端变更失败'
      return { ok: false, stream, pages, applied, skipped, conflicts, cursor, error: message }
    }
    pages += 1
    const result = await applyLocalSyncChanges({
      stream, items: page.items, nextSeq: page.nextSeq
    })
    if (!result) {
      return { ok: false, stream, pages, applied, skipped, conflicts, cursor,
               error: '本机应用失败，游标未推进' }
    }
    applied += result.applied
    skipped += result.skipped
    conflicts += result.conflicts
    cursor = result.cursor
    if (!page.hasMore || !page.items.length) break
  }
  return { ok: true, stream, pages, applied, skipped, conflicts, cursor }
}

/** 并发安全入口：定时器与手动刷新共用同一次拉取。 */
export function pullCloudChanges(stream: LocalSyncStream): Promise<PullResult> {
  if (!inFlight) {
    inFlight = pullInner(stream).finally(() => { inFlight = null })
  }
  return inFlight
}

/** 登录态下按数据域依次拉取：策略元数据与建议（其余流暂无投影需求）。 */
export async function pullAllStreams(): Promise<PullResult[]> {
  const out: PullResult[] = []
  for (const stream of ['strategy', 'advice'] as LocalSyncStream[]) {
    out.push(await pullCloudChanges(stream))
  }
  return out
}
