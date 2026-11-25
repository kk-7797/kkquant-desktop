/**
 * 业务事件上云消费端（P3）回归。
 *
 * 钉四件事：
 * 1. 批号确定性：同一批内容重试 → 同一个 batchId（云端靠它去重，用 now() 就失效）；
 * 2. 整批才算成功：云端只确认了部分时一条都不 ack，宁可下一轮重投；
 * 3. 403 记阻塞、401 不记失败（与成交回执通路同口径）；
 * 4. 没变更时不发请求（空闲在线态每 3 分钟空跑一次不能变成请求风暴）。
 */
import { describe, expect, it, vi, beforeEach } from 'vitest'

const localMock = vi.hoisted(() => ({
  getLocalBusinessPending: vi.fn(),
  ackLocalOutbox: vi.fn(),
  markLocalOutboxFailed: vi.fn()
}))

const pushMock = vi.hoisted(() => vi.fn())

vi.mock('@/api/modules/local', () => ({
  getLocalBusinessPending: localMock.getLocalBusinessPending,
  ackLocalOutbox: localMock.ackLocalOutbox,
  markLocalOutboxFailed: localMock.markLocalOutboxFailed
}))

vi.mock('@/api/modules/mobile-sync', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/modules/mobile-sync')>()
  return { ...actual, pushSyncBatch: pushMock }
})

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ token: 'jwt-test' })
}))

const CHANGES = [
  { id: 'e-2', table: 'advice', rowId: 'adv-1', op: 'upsert', occurredAt: '2026-11-25T10:00:02',
    payloadHash: 'h2', payload: { id: 'adv-1', status: 'approved' } },
  { id: 'e-1', table: 'advice', rowId: 'adv-2', op: 'delete', occurredAt: '2026-11-25T10:00:01',
    payloadHash: 'h1', payload: { _deleted: true } }
]

beforeEach(() => {
  vi.resetModules()
  localMock.getLocalBusinessPending.mockReset()
  localMock.ackLocalOutbox.mockReset().mockResolvedValue(2)
  localMock.markLocalOutboxFailed.mockReset().mockResolvedValue(undefined)
  pushMock.mockReset()
})

describe('业务事件批次推送', () => {
  it('同批内容重试用同一个 batchId（云端按它去重）', async () => {
    localMock.getLocalBusinessPending.mockResolvedValue(CHANGES)
    pushMock.mockResolvedValue({ accepted: 2, duplicated: 0, serverAsOf: null })

    const { pushLocalBusinessChanges } = await import('@/api/modules/business-sync')
    await pushLocalBusinessChanges()
    const first = pushMock.mock.calls[0][0]

    // 模拟"第一次没送达"：下一轮同样这批再推一次
    pushMock.mockClear()
    await pushLocalBusinessChanges()
    const second = pushMock.mock.calls[0][0]

    expect(first.batchId).toBe(second.batchId)
    // asOf 取最早发生时间，不是 now()
    expect(first.asOf).toBe('2026-11-25T10:00:01')
    expect(first.items.map((i: { rowId: string }) => i.rowId)).toEqual(['adv-1', 'adv-2'])
    expect(first.items[1].op).toBe('delete')
  })

  it('全部确认才 ack；只确认一部分时一条都不 ack', async () => {
    localMock.getLocalBusinessPending.mockResolvedValue(CHANGES)
    pushMock.mockResolvedValue({ accepted: 1, duplicated: 0, serverAsOf: null })

    const { pushLocalBusinessChanges } = await import('@/api/modules/business-sync')
    const r = await pushLocalBusinessChanges()

    expect(r.ok).toBe(false)
    expect(localMock.ackLocalOutbox).not.toHaveBeenCalled()
    // 退回退避：下一轮同 batchId 重投，云端幂等
    expect(localMock.markLocalOutboxFailed).toHaveBeenCalledWith(
      ['e-2', 'e-1'], expect.stringContaining('1/2')
    )
  })

  it('accepted+duplicated 覆盖全批即视为成功（重复投递不算失败）', async () => {
    localMock.getLocalBusinessPending.mockResolvedValue(CHANGES)
    pushMock.mockResolvedValue({ accepted: 1, duplicated: 1, serverAsOf: null })

    const { pushLocalBusinessChanges } = await import('@/api/modules/business-sync')
    const r = await pushLocalBusinessChanges()

    expect(r.ok).toBe(true)
    expect(localMock.ackLocalOutbox).toHaveBeenCalledWith(['e-2', 'e-1'])
  })

  it('403 进 blocked、401 不记失败', async () => {
    localMock.getLocalBusinessPending.mockResolvedValue(CHANGES)
    const mobile = await import('@/api/modules/mobile-sync')

    pushMock.mockRejectedValueOnce(new mobile.SyncOwnerMismatchError())
    const { pushLocalBusinessChanges } = await import('@/api/modules/business-sync')
    const blocked = await pushLocalBusinessChanges()
    expect(blocked.blocked).toBe(2)
    expect(localMock.markLocalOutboxFailed).toHaveBeenCalledWith(
      ['e-2', 'e-1'], expect.any(String), { httpStatus: 403, errorCode: 'OWNER_MISMATCH' }
    )

    localMock.markLocalOutboxFailed.mockClear()
    pushMock.mockRejectedValueOnce(new mobile.SyncAuthError())
    const auth = await pushLocalBusinessChanges()
    expect(auth.blocked).toBeUndefined()
    expect(localMock.markLocalOutboxFailed).not.toHaveBeenCalled()
  })

  it('没有变更时不发请求', async () => {
    localMock.getLocalBusinessPending.mockResolvedValue([])
    const { pushLocalBusinessChanges } = await import('@/api/modules/business-sync')
    const r = await pushLocalBusinessChanges()
    expect(r.ok).toBe(true)
    expect(pushMock).not.toHaveBeenCalled()
  })
})
