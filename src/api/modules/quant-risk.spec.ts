/**
 * quant-risk.ts 风控监控 API 契约测试：锁定各指标路径、params 透传与单机 TCA 分支。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  localJson: vi.fn(),
  user: { isStandalone: false },
}))

vi.mock('@/api/base', () => ({ default: { get: mocks.get } }))
vi.mock('@/api/modules/local/http', () => ({ localJson: mocks.localJson }))
vi.mock('@/stores/user', () => ({ useUserStore: () => mocks.user }))

import {
  getRiskPnl,
  getRiskExposure,
  getRiskDrawdown,
  getRiskAlerts,
  getRiskTca,
} from './quant-risk'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.localJson.mockReset()
  mocks.user.isStandalone = false
})

describe('风控指标路径', () => {
  it('pnl / exposure / drawdown 各走独立 GET 路径', () => {
    getRiskPnl()
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/risk/pnl')
    getRiskExposure()
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/risk/exposure')
    getRiskDrawdown()
    expect(mocks.get.mock.calls[2][0]).toBe('/quant/risk/drawdown')
  })

  it('getRiskAlerts 透传 limit', () => {
    getRiskAlerts({ limit: 30 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/risk/alerts')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ limit: 30 })
  })

  it('getRiskTca 透传实例与时间区间', () => {
    getRiskTca({ instanceId: 'inst-1', startDate: '2024-01-01', endDate: '2024-06-30' })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/risk/tca')
    expect(mocks.get.mock.calls[0][1].params).toEqual({
      instanceId: 'inst-1',
      startDate: '2024-01-01',
      endDate: '2024-06-30',
    })
  })

  it('单机模式 getRiskTca 走本机 /api/risk/tca，不出网', async () => {
    mocks.user.isStandalone = true
    mocks.localJson.mockResolvedValue({ orderCount: 2, totalCost: 12.5, analyses: [] })
    const res = await getRiskTca({ instanceId: 'ignored-in-local' })
    expect(mocks.localJson).toHaveBeenCalledWith('/api/risk/tca')
    expect(mocks.get).not.toHaveBeenCalled()
    expect(res.data.orderCount).toBe(2)
    expect(res.data.totalCost).toBe(12.5)
  })
})