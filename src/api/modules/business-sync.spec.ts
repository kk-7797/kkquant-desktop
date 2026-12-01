// @vitest-environment jsdom
/**
 * business-sync.ts 上云推送编排测试：空批次短路、整批 ack 口径（全量才 ack、部分一条不 ack）、
 * 错误分级（401 不记失败 / 403 记 blocked / 429 带 retryAfter / 其余退避）、并发去重、设备 ID 归一。
 * local 出箱通道与云端推送整体替身；错误类保留真实实现以支持 instanceof 分级判定。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  pending: vi.fn(),
  ack: vi.fn(),
  failed: vi.fn(),
  createBatch: vi.fn(),
  push: vi.fn(),
}))

vi.mock('@/api/modules/local', () => ({
  getLocalBusinessPending: mocks.pending,
  ackLocalOutbox: mocks.ack,
  markLocalOutboxFailed: mocks.failed,
}))

vi.mock('@/api/modules/mobile-sync', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./mobile-sync')>()
  return { ...actual, createSyncBatch: mocks.createBatch, pushSyncBatch: mocks.push }
})

import { SyncAuthError, SyncOwnerMismatchError, SyncRateLimitedError } from './mobile-sync'

async function loadSync() {
  vi.resetModules()
  return await import('./business-sync')
}

function makeChanges() {
  return [
    { id: 1, table: 'advice', rowId: 'r1', op: 'delete', payloadHash: 'h1', payload: { a: 1 }, occurredAt: '2026-11-30T02:00:00Z' },
    { id: 2, table: 'alert', rowId: 'r2', op: 'upsert', payloadHash: 'h2', payload: { b: 2 }, occurredAt: '2026-11-30T01:00:00Z' },
  ]
}

beforeEach(() => {
  mocks.pending.mockReset()
  mocks.ack.mockReset()
  mocks.failed.mockReset()
  mocks.createBatch.mockReset()
  mocks.push.mockReset()
  mocks.createBatch.mockImplementation((input) => ({ batchId: 'b1', ...input }))
  mocks.ack.mockResolvedValue(undefined)
  mocks.failed.mockResolvedValue(undefined)
})

describe('空批次短路', () => {
  it('本机无待推变更时直接返回成功，不发云端请求', async () => {
    mocks.pending.mockResolvedValue([])
    const { pushLocalBusinessChanges } = await loadSync()
    const result = await pushLocalBusinessChanges()
    expect(result).toEqual({ ok: true, pushed: 0, accepted: 0, duplicated: 0, pendingLeft: 0 })
    expect(mocks.push).not.toHaveBeenCalled()
  })
})

describe('整批 ack 口径', () => {
  it('全量确认后才 ack 本机行；asOf 取最早发生时间，op 归一为 delete/upsert', async () => {
    mocks.pending.mockResolvedValue(makeChanges())
    mocks.push.mockResolvedValue({ accepted: 2, duplicated: 0, serverAsOf: null })
    const { pushLocalBusinessChanges } = await loadSync()

    const result = await pushLocalBusinessChanges()

    expect(result).toMatchObject({ ok: true, pushed: 2, accepted: 2, duplicated: 0, pendingLeft: 0 })
    expect(mocks.ack).toHaveBeenCalledWith([1, 2])
    expect(mocks.failed).not.toHaveBeenCalled()

    const batchArg = mocks.createBatch.mock.calls[0][0]
    expect(batchArg.asOf).toBe('2026-11-30T01:00:00Z')
    expect(batchArg.items).toEqual([
      { table: 'advice', rowId: 'r1', op: 'delete', payloadHash: 'h1', payload: { a: 1 }, occurredAt: '2026-11-30T02:00:00Z' },
      { table: 'alert', rowId: 'r2', op: 'upsert', payloadHash: 'h2', payload: { b: 2 }, occurredAt: '2026-11-30T01:00:00Z' },
    ])
  })

  it('部分确认时一条都不 ack，整批标记失败留给下一轮重投', async () => {
    mocks.pending.mockResolvedValue(makeChanges())
    mocks.push.mockResolvedValue({ accepted: 1, duplicated: 0, serverAsOf: null })
    const { pushLocalBusinessChanges } = await loadSync()

    const result = await pushLocalBusinessChanges()

    expect(result).toMatchObject({ ok: false, pushed: 2, accepted: 1, duplicated: 0, pendingLeft: 2, error: '云端未全部确认' })
    expect(mocks.ack).not.toHaveBeenCalled()
    expect(mocks.failed).toHaveBeenCalledWith([1, 2], '云端只确认 1/2 条业务变更')
  })
})

describe('错误分级', () => {
  it('401 登录态失效不记失败，等待重新登录后自然重投', async () => {
    mocks.pending.mockResolvedValue(makeChanges())
    mocks.push.mockRejectedValue(new SyncAuthError('登录态失效'))
    const { pushLocalBusinessChanges } = await loadSync()

    const result = await pushLocalBusinessChanges()

    expect(result).toMatchObject({ ok: false, pushed: 2, accepted: 0, duplicated: 0, pendingLeft: 2, error: '登录态失效' })
    expect(mocks.failed).not.toHaveBeenCalled()
    expect(mocks.ack).not.toHaveBeenCalled()
  })

  it('403 归属错配记 blocked，并带 httpStatus 与 errorCode', async () => {
    mocks.pending.mockResolvedValue(makeChanges())
    mocks.push.mockRejectedValue(new SyncOwnerMismatchError('归属不一致', 'OWNER_MISMATCH'))
    const { pushLocalBusinessChanges } = await loadSync()

    const result = await pushLocalBusinessChanges()

    expect(result.blocked).toBe(2)
    expect(mocks.failed).toHaveBeenCalledWith([1, 2], '归属不一致', { httpStatus: 403, errorCode: 'OWNER_MISMATCH' })
  })

  it('429/503 限流记失败并回写 retryAfter', async () => {
    mocks.pending.mockResolvedValue(makeChanges())
    mocks.push.mockRejectedValue(new SyncRateLimitedError('限流', 30))
    const { pushLocalBusinessChanges } = await loadSync()

    const result = await pushLocalBusinessChanges()

    expect(result.pendingLeft).toBe(2)
    expect(mocks.failed).toHaveBeenCalledWith([1, 2], '限流', { httpStatus: 429, retryAfter: 30 })
  })

  it('其余错误按退避处理，消息取 Error.message', async () => {
    mocks.pending.mockResolvedValue(makeChanges())
    mocks.push.mockRejectedValue(new Error('network down'))
    const { pushLocalBusinessChanges } = await loadSync()

    const result = await pushLocalBusinessChanges()

    expect(result).toMatchObject({ ok: false, pendingLeft: 2, error: 'network down' })
    expect(mocks.failed).toHaveBeenCalledWith([1, 2], 'network down')
  })
})

describe('并发去重', () => {
  it('定时器与手动触发共用同一次在途推送，不重复拉取', async () => {
    let resolvePending: (v: unknown[]) => void = () => undefined
    mocks.pending.mockReturnValue(new Promise((r) => { resolvePending = r }))
    const { pushLocalBusinessChanges } = await loadSync()

    const p1 = pushLocalBusinessChanges()
    const p2 = pushLocalBusinessChanges()
    expect(mocks.pending).toHaveBeenCalledTimes(1)

    resolvePending([])
    const [r1, r2] = await Promise.all([p1, p2])
    expect(r1).toEqual(r2)
  })
})

describe('getDeviceId 设备标识', () => {
  it('首次生成并写入 localStorage，二次命中读缓存', async () => {
    localStorage.clear()
    const { getDeviceId } = await loadSync()
    const first = getDeviceId()
    expect(first).toBeTruthy()
    expect(localStorage.getItem('kk.deviceId')).toBe(first)
    expect(getDeviceId()).toBe(first)
  })

  it('存储不可用时退化为会话内临时 id（dev-ephemeral- 前缀）', async () => {
    const spy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('denied') })
    try {
      const { getDeviceId } = await loadSync()
      expect(getDeviceId()).toMatch(/^dev-ephemeral-/)
    } finally {
      spy.mockRestore()
    }
  })
})
