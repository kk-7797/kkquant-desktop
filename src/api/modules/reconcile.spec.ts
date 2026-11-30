/**
 * reconcile.ts 日终对账 API 契约测试：锁定路径、方法与 params 合并默认值，
 * 并守护"只产出差异、不动台账"的调用形态（run body 为 null）。unwrapApi 为纯函数，使用真实实现。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: mocks.post },
}))

import { reconcileApi } from './reconcile'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.post.mockResolvedValue({ data: { code: 200, data: {} } })
  mocks.get.mockResolvedValue({ data: { code: 200, data: [] } })
})

describe('对账执行', () => {
  it('run 传 tradeDate 时把日期放进 params，body 为 null', async () => {
    await reconcileApi.run('2024-06-30')
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/reconcile/run')
    expect(mocks.post.mock.calls[0][1]).toBeNull()
    expect(mocks.post.mock.calls[0][2].params).toEqual({ tradeDate: '2024-06-30' })
  })

  it('run 不传日期时 params 为空对象（默认当天）', async () => {
    await reconcileApi.run()
    expect(mocks.post.mock.calls[0][2].params).toEqual({})
  })
})

describe('差异查询与确认', () => {
  it('diffs 合并默认 limit=50，再覆盖传入筛选', async () => {
    await reconcileApi.diffs({ status: 'OPEN', severity: 'WARN', limit: 20 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/reconcile/diffs')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ limit: 20, status: 'OPEN', severity: 'WARN' })
  })

  it('diffs 不传参时保留默认 limit=50', async () => {
    await reconcileApi.diffs()
    expect(mocks.get.mock.calls[0][1].params).toEqual({ limit: 50 })
  })

  it('ack 走 diffs/{id}/ack POST', async () => {
    await reconcileApi.ack(17)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/reconcile/diffs/17/ack')
  })
})
