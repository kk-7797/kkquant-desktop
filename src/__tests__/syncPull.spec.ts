/**
 * 云端增量拉取编排（P4）：锁三件事。
 * 1. 读不到本机游标就不拉（不能退化成 since=0 把整条流重放）；
 * 2. 每页应用后用 nextSeq 续拉，最多 5 页；
 * 3. 某页应用失败立刻停，游标停在失败前一页（AC-10）。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const fetchMock = vi.fn()
const cursorMock = vi.fn()
const applyMock = vi.fn()

vi.mock('@/config/server', () => ({
  platformFetch: (...args: unknown[]) => fetchMock(...args),
  getApiBaseUrl: () => 'http://127.0.0.1:18790'
}))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ token: 'jwt-abc' }) }))
vi.mock('@/api/modules/local', () => ({
  getLocalSyncCursor: (...args: unknown[]) => cursorMock(...args),
  applyLocalSyncChanges: (...args: unknown[]) => applyMock(...args)
}))

import { fetchCloudChanges, pullCloudChanges } from '@/api/modules/sync-pull'

const jsonResponse = (body: unknown) =>
  Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) } as Response)

beforeEach(() => {
  fetchMock.mockReset()
  cursorMock.mockReset()
  applyMock.mockReset()
})

describe('fetchCloudChanges', () => {
  it('带上 stream/since/limit 与 Bearer，解包 data', async () => {
    fetchMock.mockReturnValue(jsonResponse({
      data: { items: [{ rowId: 'a1', op: 'upsert', serverSeq: 3 }], nextSeq: 3, hasMore: false }
    }))
    const page = await fetchCloudChanges({ stream: 'advice', since: 0 })
    expect(page.items).toHaveLength(1)
    expect(page.nextSeq).toBe(3)
    const url = fetchMock.mock.calls[0][0] as string
    expect(url).toContain('/quant/sync/changes')
    expect(url).toContain('stream=advice')
    expect(url).toContain('since=0')
    expect(url).toContain('limit=200')
    const init = fetchMock.mock.calls[0][1] as { headers: Record<string, string> }
    expect(init.headers.Authorization).toBe('Bearer jwt-abc')
  })

  it('非 2xx 抛出（401 不该被静默当成空页）', async () => {
    fetchMock.mockReturnValue(Promise.resolve({
      ok: false, status: 401, json: () => Promise.resolve({ msg: '未登录' })
    } as Response))
    await expect(fetchCloudChanges({ stream: 'advice', since: 0 })).rejects.toThrow('401')
  })
})

describe('pullCloudChanges', () => {
  it('引擎不可达（游标读不到）时直接放弃，不发起请求', async () => {
    cursorMock.mockResolvedValue(null)
    const r = await pullCloudChanges('strategy')
    expect(r.ok).toBe(false)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('按 since 续页，并用 nextSeq 推进下一页起点', async () => {
    cursorMock.mockResolvedValue(4)
    fetchMock
      .mockReturnValueOnce(jsonResponse({ data: {
        items: [{ rowId: 'a1', op: 'upsert', serverSeq: 5 }], nextSeq: 5, hasMore: true } }))
      .mockReturnValueOnce(jsonResponse({ data: { items: [], nextSeq: 6, hasMore: false } }))
    applyMock
      .mockResolvedValueOnce({ applied: 1, skipped: 0, conflicts: 0, cursor: 5 })
      .mockResolvedValueOnce({ applied: 0, skipped: 0, conflicts: 0, cursor: 6 })
    const r = await pullCloudChanges('advice')
    expect(r.ok).toBe(true)
    expect(r.pages).toBe(2)
    expect(r.applied).toBe(1)
    const secondUrl = fetchMock.mock.calls[1][0] as string
    expect(secondUrl).toContain('since=5')
  })

  it('应用失败即停：后续页不再请求，游标停在失败前', async () => {
    cursorMock.mockResolvedValue(0)
    fetchMock.mockReturnValue(jsonResponse({ data: {
      items: [{ rowId: 'a1', op: 'upsert', serverSeq: 2 }], nextSeq: 2, hasMore: true } }))
    applyMock.mockResolvedValue(null)
    const r = await pullCloudChanges('advice')
    expect(r.ok).toBe(false)
    expect(r.cursor).toBe(0)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
})
