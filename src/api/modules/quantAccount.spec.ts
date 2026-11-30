/**
 * quantAccount.ts 资金账户 API 契约测试：锁定路径/方法/body，重点守护 list 的两种
 * 后端返回形态归一（裸数组 → {records,total:length}；分页对象 → 兜底 records/total）。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: mocks.post, put: mocks.put },
}))

import { quantAccountApi } from './quantAccount'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.put.mockReset()
})

describe('账户列表归一化', () => {
  it('默认 params 合并 pageNum=1 / pageSize=50，可被入参覆盖', async () => {
    mocks.get.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    await quantAccountApi.list({ accountType: 'LIVE', pageSize: 20 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/account')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ pageNum: 1, pageSize: 20, accountType: 'LIVE' })
  })

  it('后端返回裸数组时归一为 {records, total=数组长度}', async () => {
    mocks.get.mockResolvedValue({ data: { data: [{ id: 1 }, { id: 2 }] } })
    const page = await quantAccountApi.list()
    expect(page.records).toHaveLength(2)
    expect(page.total).toBe(2)
  })

  it('后端返回分页对象时透传 records/total；缺 total 时按 records 长度兜底', async () => {
    mocks.get.mockResolvedValue({ data: { data: { records: [{ id: 1 }], total: 7 } } })
    const withTotal = await quantAccountApi.list()
    expect(withTotal.total).toBe(7)

    mocks.get.mockResolvedValue({ data: { data: { records: [{ id: 2 }, { id: 3 }] } } })
    const fallback = await quantAccountApi.list()
    expect(fallback.total).toBe(2)
  })
})

describe('账户写操作与认领', () => {
  it('create 发 POST 并透传建账体', async () => {
    mocks.post.mockResolvedValue({ data: { data: { id: 5 } } })
    await quantAccountApi.create({ accountName: '主账户', accountType: 'SIM', initialCapital: 1000000 })
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/account')
    expect(mocks.post.mock.calls[0][1]).toMatchObject({ accountName: '主账户', accountType: 'SIM' })
  })

  it('update 走 PUT /{id}，close 走 POST /{id}/close', async () => {
    mocks.put.mockResolvedValue({ data: { data: {} } })
    mocks.post.mockResolvedValue({ data: { data: {} } })
    await quantAccountApi.update(5, { accountName: '改名', remark: 'r' })
    expect(mocks.put.mock.calls[0][0]).toBe('/quant/account/5')
    expect(mocks.put.mock.calls[0][1]).toEqual({ accountName: '改名', remark: 'r' })

    await quantAccountApi.close(5)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/account/5/close')
  })

  it('positions 路径带账户 id；ensure 走 /ensure 并透传认领键', async () => {
    mocks.get.mockResolvedValue({ data: { data: [] } })
    await quantAccountApi.positions(5)
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/account/5/positions')

    mocks.post.mockResolvedValue({ data: { data: { accountId: 9, created: true } } })
    const ensureBody = { broker: 'relay', accountNo: '888888', slot: '0', originKind: 'LOCAL' as const }
    await quantAccountApi.ensure(ensureBody)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/account/ensure')
    expect(mocks.post.mock.calls[0][1]).toEqual(ensureBody)
  })
})
