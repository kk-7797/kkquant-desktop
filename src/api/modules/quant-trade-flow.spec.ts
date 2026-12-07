/**
 * quant-trade-flow.ts 交易流水 API 契约测试。
 * 这组接口是审计视图的唯一数据来源：路径、方法、筛选参数一旦漂移，
 * 委托/成交的账户性质（SIM/LIVE/UNCLASSIFIED）就会和真实链路对不上。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: vi.fn() },
}))

import { listOrderLogs, listFillLogs } from './quant-trade-flow'

beforeEach(() => {
  mocks.get.mockReset()
})

describe('委托流水列表', () => {
  it('走 GET /quant/trade-flow/order/list 并原样透传分页筛选', async () => {
    const params = {
      instanceId: 'sim-1',
      symbol: '600000',
      action: 'BUY',
      market: 'LIVE' as const,
      accountId: 7,
      startTime: '2026-12-01 09:30:00',
      endTime: '2026-12-01 15:00:00',
      pageNum: 2,
      pageSize: 20,
    }
    await listOrderLogs(params)

    expect(mocks.get).toHaveBeenCalledTimes(1)
    expect(mocks.get).toHaveBeenCalledWith('/quant/trade-flow/order/list', { params })
  })

  it('不带 market 时不补默认值，避免把“未分类”记录过滤掉', async () => {
    await listOrderLogs({ pageNum: 1, pageSize: 20 })

    const [url, config] = mocks.get.mock.calls[0]
    expect(url).toBe('/quant/trade-flow/order/list')
    expect(config.params).toEqual({ pageNum: 1, pageSize: 20 })
    expect('market' in config.params).toBe(false)
  })
})

describe('成交记录列表', () => {
  it('走 GET /quant/trade-flow/fill/list 并可按下单流水号收敛', async () => {
    await listFillLogs({ orderLogId: 'OL-20261201-0001', pageNum: 1, pageSize: 20 })

    expect(mocks.get).toHaveBeenCalledWith('/quant/trade-flow/fill/list', {
      params: { orderLogId: 'OL-20261201-0001', pageNum: 1, pageSize: 20 },
    })
  })

  it('两个列表互不复用缓存键：同一 URL 不同查询各发一次请求', async () => {
    await listFillLogs({ pageNum: 1, pageSize: 20 })
    await listFillLogs({ pageNum: 1, pageSize: 20, symbol: '000001' })

    expect(mocks.get).toHaveBeenCalledTimes(2)
    expect(mocks.get.mock.calls[1][1].params.symbol).toBe('000001')
  })
})
