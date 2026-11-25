/**
 * 补传 403 分流（AC-13 / IF-16）前端契约。
 *
 * 钉三件事：
 * 1. 云端 403 不再被当成"登录态问题"静默跳过，而是带 http_status=403 回写本机队列
 *    → 引擎置 blocked（不累加 attempts、不退避）；
 * 2. 401 仍不记失败（重新登录后不该被退避窗口挡住一小时）；
 * 3. 5xx 仍走普通失败（attempts+1 + 退避），不能被误置成需要人工解除的阻塞。
 */
import { describe, expect, it, vi, beforeEach } from 'vitest'

const fetchMock = vi.hoisted(() => vi.fn())
const syncCloud = vi.hoisted(() => vi.fn())

vi.mock('@/config/server', () => ({ platformFetch: (...a: unknown[]) => fetchMock(...a) }))
vi.mock('@tauri-apps/api/core', () => ({
  invoke: vi.fn(async (cmd: string) => (cmd === 'local_ai_port' ? 18788 : 'local-token'))
}))
vi.mock('@/config/ownerContext', () => ({ ownerHeaders: () => ({}) }))
vi.mock('@/utils/account-claim', () => ({ linkOfSlot: () => undefined }))
vi.mock('@/api/modules/quant', () => ({
  syncLocalOrderReceipts: (...a: unknown[]) => syncCloud(...a)
}))

const ROW = {
  id: 'e-1',
  client_order_id: 'gl-1',
  event_type: 'order_placed',
  channel: 'fqgate',
  payload_json: JSON.stringify({ symbol: '600000', side: 'buy', qty: 100, state: 'filled' })
}

function jsonResp(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body }
}

/** 本机引擎的应答序列：refresh → pending → (fail)；fail 的请求体攒进 failCalls */
const failCalls: Array<Record<string, any>> = []
function engineStub() {
  fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
    // 数据域门控：补传白名单取自"已转存策略"，没有它整轮直接不传（返回早退）
    if (url.includes('/api/strategy')) {
      return jsonResp({ count: 1, items: [{ id: 'strat-1', storage_state: 'cloud_linked', cloud_id: '11' }] })
    }
    if (url.includes('/sync-outbox/refresh')) return jsonResp({ scanned: 1 })
    if (url.includes('/sync-outbox/pending')) return jsonResp({ items: [ROW], count: 1 })
    if (url.includes('/sync-outbox/fail')) {
      failCalls.push(JSON.parse(String(init?.body || '{}')))
      return jsonResp({ marked: 1, requested: 1, pending: 0, blocked: 1, failed: 0 })
    }
    if (url.includes('/sync-outbox/stats')) return jsonResp({ pending: 0, synced: 0, failed: 0, blocked: 1 })
    if (url.includes('/sync-outbox/purge-synced')) return jsonResp({ deleted: 0 })
    return jsonResp({})
  })
}

function axiosError(status: number, code = 'FORBIDDEN', headers: Record<string, string> = {}) {
  return Object.assign(new Error(`Request failed with status ${status}`), {
    response: { status, data: { code, msg: '归属不符' }, headers }
  })
}

describe('补传失败分类', () => {
  beforeEach(() => {
    vi.resetModules()
    fetchMock.mockReset()
    syncCloud.mockReset()
    failCalls.length = 0
  })

  it('403 带 http_status 回写，结果为 blocked', async () => {
    engineStub()
    syncCloud.mockRejectedValue(axiosError(403, 'OWNER_MISMATCH'))

    const { syncLocalOrderReceiptsToCloud } = await import('@/api/modules/local')
    const r = await syncLocalOrderReceiptsToCloud(true)

    expect(r.ok).toBe(false)
    expect(r.blocked).toBe(1)
    expect(failCalls).toHaveLength(1)
    expect(failCalls[0]).toMatchObject({
      entry_ids: ['e-1'],
      http_status: 403,
      error_code: 'OWNER_MISMATCH'
    })
  })

  it('401 不记失败（重新登录就该立刻能补）', async () => {
    engineStub()
    syncCloud.mockRejectedValue(axiosError(401, 'UNAUTHORIZED'))

    const { syncLocalOrderReceiptsToCloud } = await import('@/api/modules/local')
    const r = await syncLocalOrderReceiptsToCloud(true)

    expect(r.ok).toBe(false)
    expect(failCalls).toHaveLength(0)
  })

  it('503 走普通失败（attempts 退避，不进 blocked）', async () => {
    engineStub()
    syncCloud.mockRejectedValue(axiosError(503, 'GATEWAY_DOWN'))

    const { syncLocalOrderReceiptsToCloud } = await import('@/api/modules/local')
    const r = await syncLocalOrderReceiptsToCloud(true)

    expect(r.blocked).toBeUndefined()
    expect(failCalls).toHaveLength(1)
    expect(failCalls[0]).toMatchObject({ http_status: 503, error_code: '' })
  })

  it('429 带 Retry-After 时把它回写给本机退避窗口', async () => {
    engineStub()
    syncCloud.mockRejectedValue(axiosError(429, 'RATE_LIMITED', { 'retry-after': '1800' }))

    const { syncLocalOrderReceiptsToCloud } = await import('@/api/modules/local')
    const r = await syncLocalOrderReceiptsToCloud(true)

    expect(r.ok).toBe(false)
    expect(failCalls).toHaveLength(1)
    expect(failCalls[0]).toMatchObject({ http_status: 429, retry_after: 1800 })
  })

  it('429 没有 Retry-After 时 retry_after 传 0（退回本地指数退避）', async () => {
    engineStub()
    syncCloud.mockRejectedValue(axiosError(429, 'RATE_LIMITED'))

    const { syncLocalOrderReceiptsToCloud } = await import('@/api/modules/local')
    await syncLocalOrderReceiptsToCloud(true)

    expect(failCalls[0]).toMatchObject({ http_status: 429, retry_after: 0 })
  })

  it('业务码 403（HTTP 200 里包错误）同样进 blocked', async () => {
    engineStub()
    syncCloud.mockResolvedValue({ code: 403, msg: '归属不符', data: null })

    const { syncLocalOrderReceiptsToCloud } = await import('@/api/modules/local')
    const r = await syncLocalOrderReceiptsToCloud(true)

    expect(r.blocked).toBe(1)
    expect(failCalls[0]).toMatchObject({ http_status: 403 })
  })
})

describe('解除阻塞', () => {
  beforeEach(() => {
    vi.resetModules()
    fetchMock.mockReset()
  })

  it('带 reason 调 /unblock 并返回解除条数', async () => {
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes('/sync-outbox/unblock')) {
        expect(JSON.parse(String(init?.body || '{}'))).toMatchObject({
          entry_ids: ['e-1'],
          reason: '人工核实'
        })
        return jsonResp({ unblocked: 1 })
      }
      return jsonResp({})
    })

    const { unblockLocalOutbox } = await import('@/api/modules/local')
    expect(await unblockLocalOutbox(['e-1'], '人工核实')).toBe(1)
  })

  it('空列表不发请求（按钮在多选清空时不打引擎）', async () => {
    const { unblockLocalOutbox } = await import('@/api/modules/local')
    expect(await unblockLocalOutbox([])).toBe(0)
    expect(fetchMock).not.toHaveBeenCalled()
  })
})



