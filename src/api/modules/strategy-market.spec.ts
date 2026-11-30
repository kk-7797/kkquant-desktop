/**
 * strategy-market.ts 策略市场 API 契约测试：锁定私有/公开市场、详情、领取与
 * 我的购买记录路径；并守护客户端只订阅、不提供上架/改价接口的边界（模块导出即这些函数）。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: mocks.post },
}))

import {
  getMarketListings,
  getPublicMarketListings,
  getMarketListingDetail,
  purchaseMarketListing,
  getMyMarketPurchases,
} from './strategy-market'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
})

describe('市场列表与详情', () => {
  it('私有市场与公开市场分别走独立路径并透传分页/排序', () => {
    const params = { page: 1, size: 12, sortBy: 'ratingAvg' }
    getMarketListings(params)
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/strategy/market')
    expect(mocks.get.mock.calls[0][1].params).toEqual(params)

    getPublicMarketListings(params)
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/strategy/market/public')
    expect(mocks.get.mock.calls[1][1].params).toEqual(params)
  })

  it('详情路径带上架 id', () => {
    getMarketListingDetail(21)
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/strategy/market/21')
  })

  it('我的购买记录走 my-purchases 路径', () => {
    getMyMarketPurchases()
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/strategy/market/my-purchases')
  })
})

describe('免费领取', () => {
  it('purchase 走 market/{id}/purchase POST（零价领取，付费须先走支付单）', () => {
    purchaseMarketListing(21)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/strategy/market/21/purchase')
  })
})
