/**
 * 策略市场 API
 *
 * 后端: kk-quant-strategy / StrategyMarketController
 *  - GET  /quant/strategy/market            企业私有市场（按租户过滤）
 *  - GET  /quant/strategy/market/public     社区市场（跨租户、脱敏白名单）
 *  - GET  /quant/strategy/market/{id}       上架详情
 *  - POST /quant/strategy/market/{id}/purchase  零价/免费领取（付费必须走支付单）
 *
 * 安全约定：市场列表与详情接口是脱敏视图，不返回 strategy_source；
 * 订阅/买断（黑盒）策略的源码由服务端托管，客户端任何情况下都不请求、不展示。
 *
 * 能力边界（产品裁决）：客户端只能订阅，不能上架。策略与模型的上架、定价、审核
 * 只发生在网页管理台，所以本模块**故意不提供**创建/修改/下架市场条目的接口；
 * 新增这类接口等于把上架能力放进客户端，必须先改产品口径。
 */
import request from '../base'

export type PriceModel = 'FREE' | 'MONTHLY' | 'ONE_TIME'
export type ListingStatus = 'DRAFT' | 'PENDING_REVIEW' | 'PUBLISHED' | 'REJECTED'
export type DeliveryMode = 'WHITE_BOX' | 'BLACK_BOX'

export interface MarketListing {
  id?: number
  strategyId?: number
  authorUserId?: number
  title?: string
  description?: string
  priceModel?: PriceModel | string
  price?: number
  status?: ListingStatus | string
  ratingAvg?: number
  sharpeRatio?: number | null
  sortinoRatio?: number | null
  calmarRatio?: number | null
  annualizedReturn?: number | null
  maxDrawdown?: number | null
  salesCount?: number
  createTime?: string
  /** 后端当前视图不下发该字段；保留是为了兼容后续补字段，客户端仍以服务端为准 */
  deliveryMode?: DeliveryMode | string
  /** 服务端下发的源码字段（脱敏视图通常为空），仅免费白盒副本可见 */
  strategySource?: string
}

export interface MarketPage {
  total: number
  page: number
  size: number
  spaceId?: string
  records: MarketListing[]
}

export interface MarketPurchaseResult {
  purchaseId?: number
  listingId?: number
  /** 买家名下的策略副本 id：免费白盒副本含源码，可凭此读自己的策略详情 */
  strategyId?: number
  pricePaid?: number
  paymentOrderId?: string
  licenseScopes?: string[]
}

/** GET /my-purchases 的条目（后端视图不含 strategyId） */
export interface MarketPurchaseView {
  id?: number
  listingId?: number
  status?: string
  pricePaid?: number
  createTime?: string
  resolvedAt?: string
}

export interface MarketListParams {
  page: number
  size: number
  sortBy: string
}

/** 企业私有市场 */
export const getMarketListings = (params: MarketListParams) =>
  request.get('/quant/strategy/market', { params })

/** 社区公开市场（跨租户脱敏） */
export const getPublicMarketListings = (params: MarketListParams) =>
  request.get('/quant/strategy/market/public', { params })

export const getMarketListingDetail = (listingId: number) =>
  request.get(`/quant/strategy/market/${listingId}`)

/** 仅用于零价策略；付费策略后端会要求先走支付单 */
export const purchaseMarketListing = (listingId: number) =>
  request.post(`/quant/strategy/market/${listingId}/purchase`)

/** 我的购买记录：用于识别已领取的策略，避免重复点击「免费领取」 */
export const getMyMarketPurchases = () =>
  request.get('/quant/strategy/market/my-purchases')
