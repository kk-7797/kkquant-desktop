import { describe, expect, it } from 'vitest'
import {
  canViewListingSource,
  formatListingPrice,
  formatMetric,
  isPaidListing,
  isSubscriptionListing,
  marketListingAction,
  marketListingActionLabel,
  priceModelLabel,
  MARKET_CLIENT_SCOPE_HINT
} from './strategy-market'

describe('策略市场展示口径', () => {
  it('MONTHLY 是订阅制，且不允许查看源码', () => {
    const listing = { priceModel: 'MONTHLY' as const, price: 99 }
    expect(isSubscriptionListing(listing)).toBe(true)
    expect(isPaidListing(listing)).toBe(true)
    expect(canViewListingSource(listing)).toBe(false)
    expect(formatListingPrice(listing)).toBe('¥99.00/月')
  })

  it('ONE_TIME 买断策略同样不公开源码', () => {
    const listing = { priceModel: 'ONE_TIME' as const, price: 399 }
    expect(isSubscriptionListing(listing)).toBe(false)
    expect(isPaidListing(listing)).toBe(true)
    expect(canViewListingSource(listing)).toBe(false)
    expect(formatListingPrice(listing)).toBe('¥399.00')
  })

  it('只有免费白盒策略允许查看源码', () => {
    expect(canViewListingSource({ priceModel: 'FREE', price: 0 })).toBe(true)
    expect(canViewListingSource({ priceModel: 'FREE', price: 0, deliveryMode: 'BLACK_BOX' })).toBe(false)
    // 价格兜底：即使没标付费，价格大于 0 也按付费处理
    expect(canViewListingSource({ priceModel: 'FREE', price: 1 })).toBe(false)
  })

  it('价格与指标格式化', () => {
    expect(priceModelLabel('FREE')).toBe('免费')
    expect(priceModelLabel('MONTHLY')).toBe('订阅 · 月付')
    expect(formatListingPrice({ priceModel: 'FREE', price: 0 })).toBe('免费')
    expect(formatMetric(null)).toBe('-')
    expect(formatMetric('0.856')).toBe('0.86')
  })
})

describe('客户端只能订阅，不能上架', () => {
  it('免费白盒才允许客户端直接领取', () => {
    expect(marketListingAction({ id: 1, priceModel: 'FREE', price: 0 })).toBe('claim')
    expect(marketListingActionLabel({ id: 1, priceModel: 'FREE', price: 0 })).toBe('免费领取')
  })

  it('订阅制在客户端只给「订阅」口径，开通仍在管理台', () => {
    expect(marketListingAction({ id: 2, priceModel: 'MONTHLY', price: 99 })).toBe('subscribe')
    expect(marketListingActionLabel({ id: 2, priceModel: 'MONTHLY', price: 99 })).toBe('订阅')
  })

  it('买断与黑盒策略客户端不提供交易动作', () => {
    expect(marketListingAction({ id: 3, priceModel: 'ONE_TIME', price: 399 })).toBe('console')
    expect(marketListingAction({ id: 4, priceModel: 'FREE', price: 0, deliveryMode: 'BLACK_BOX' })).toBe('console')
    // 价格兜底：标免费但价格大于 0，同样不能在客户端自助领取
    expect(marketListingAction({ id: 5, priceModel: 'FREE', price: 1 })).toBe('console')
  })

  it('数据缺失时不给出任何动作', () => {
    expect(marketListingAction(null)).toBe('none')
    expect(marketListingAction({})).toBe('none')
  })

  it('能力边界文案明确指向网页管理台', () => {
    expect(MARKET_CLIENT_SCOPE_HINT).toContain('客户端只提供订阅')
    expect(MARKET_CLIENT_SCOPE_HINT).toContain('上架')
    expect(MARKET_CLIENT_SCOPE_HINT).toContain('网页管理台')
  })
})
