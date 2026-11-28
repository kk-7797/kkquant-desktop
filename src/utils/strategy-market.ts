/**
 * 策略市场的客户端展示口径。
 *
 * 这里只决定「能不能展示源码」和「怎么显示」，不决定权限：
 * 真正的源码保护在服务端——市场视图不下发源码，黑盒副本 source_custody=1 且
 * strategy_source=null。客户端规则故意和后端一致：只要不是免费白盒，就不请求、
 * 不渲染源码，即使接口意外下发了字段也不能漏出。
 */
import type { MarketListing } from '@/api/modules/strategy-market'

/**
 * 客户端能力边界（产品裁决）：桌面端只能「订阅」，不能上架。
 * 策略与模型的上架、定价、审核都只发生在网页管理台；客户端不提供任何上架入口，
 * 也不发起创建/修改市场条目的请求。
 */
export const MARKET_CLIENT_SCOPE_HINT = '客户端只提供订阅；上架策略或模型请到网页管理台'

/** MONTHLY = 订阅制（月付） */
export function isSubscriptionListing(listing?: Pick<MarketListing, 'priceModel'> | null): boolean {
  return listing?.priceModel === 'MONTHLY'
}

/**
 * 客户端对某条上架能做哪一步：
 * - claim：免费白盒，客户端可直接领取
 * - subscribe：订阅制，客户端只展示「订阅」口径，开通/支付在网页管理台完成
 * - console：买断/黑盒等其余形态，客户端不提供任何交易action，只指到管理台
 * - none：数据缺失
 */
export type MarketListingAction = 'claim' | 'subscribe' | 'console' | 'none'

export function marketListingAction(listing?: MarketListing | null): MarketListingAction {
  if (!listing || listing.id == null) return 'none'
  if (listing.priceModel === 'MONTHLY') return 'subscribe'
  if (listing.priceModel === 'ONE_TIME') return 'console'
  if (listing.deliveryMode === 'BLACK_BOX') return 'console'
  return isPaidListing(listing) ? 'console' : 'claim'
}

export function marketListingActionLabel(listing?: MarketListing | null): string {
  switch (marketListingAction(listing)) {
    case 'claim': return '免费领取'
    case 'subscribe': return '订阅'
    case 'console': return '网页管理台办理'
    default: return '-'
  }
}

/** 付费 = 订阅或买断，或价格大于 0（价格字段兜底） */
export function isPaidListing(listing?: MarketListing | null): boolean {
  if (!listing) return false
  if (listing.priceModel === 'MONTHLY' || listing.priceModel === 'ONE_TIME') return true
  const price = Number(listing.price ?? 0)
  return Number.isFinite(price) && price > 0
}

/**
 * 是否允许展示源码：仅免费 + 非黑盒交付。
 * 订阅/买断策略、deliveryMode=BLACK_BOX 的策略一律 false。
 */
export function canViewListingSource(listing?: MarketListing | null): boolean {
  if (!listing) return false
  if (listing.deliveryMode === 'BLACK_BOX') return false
  return !isPaidListing(listing)
}

export function priceModelLabel(model?: string): string {
  switch (model) {
    case 'FREE': return '免费'
    case 'MONTHLY': return '订阅 · 月付'
    case 'ONE_TIME': return '买断'
    default: return model || '-'
  }
}

export function priceModelTagType(model?: string): 'success' | 'warning' | 'primary' | 'info' {
  switch (model) {
    case 'FREE': return 'success'
    case 'MONTHLY': return 'warning'
    case 'ONE_TIME': return 'primary'
    default: return 'info'
  }
}

export function formatListingPrice(listing?: MarketListing | null): string {
  if (!listing) return '-'
  const price = Number(listing.price ?? 0)
  const amount = Number.isFinite(price) && price > 0 ? price : 0
  if (isSubscriptionListing(listing)) {
    return amount > 0 ? `¥${amount.toFixed(2)}/月` : '订阅'
  }
  if (listing.priceModel === 'ONE_TIME') {
    return amount > 0 ? `¥${amount.toFixed(2)}` : '买断'
  }
  return amount > 0 ? `¥${amount.toFixed(2)}` : '免费'
}

/** 后端指标可能为 null / 字符串数字，统一格式化成展示文本 */
export function formatMetric(value?: number | string | null, digits = 2): string {
  if (value === null || value === undefined || value === '') return '-'
  const n = Number(value)
  return Number.isFinite(n) ? n.toFixed(digits) : '-'
}
