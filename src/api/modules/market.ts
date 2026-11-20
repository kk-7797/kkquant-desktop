/**
 * 行情健康 / 快照 / 入库统计 API
 * 后端: MarketHealthController (/quant/market)
 * 权限: monitor:realtime-quote:get
 */
import request from '@/api/base'

export interface MarketSourceHealth {
  source?: string
  name?: string
  connected?: boolean
  status?: string
  circuitBreaker?: string
  rateLimited?: boolean
  lastCheckTime?: string
  [k: string]: unknown
}

export interface MarketSnapshotItem {
  symbol?: string
  lastPrice?: number
  changePercent?: number
  volume?: number
  [k: string]: unknown
}

export interface MarketIngestStat {
  ingested?: number
  failed?: number
  pending?: number
  syncStatus?: string
  [k: string]: unknown
}

/** 各行情源连接 / 熔断 / 限流总览 */
export const getMarketHealth = () => request.get('/quant/market/health')

/** 行情快照（可按 symbols 过滤，逗号分隔） */
export const getMarketSnapshot = (symbols?: string) =>
  request.get('/quant/market/snapshot', { params: { symbols } })

/** 行情入库统计（按日期） */
export const getMarketIngestStats = (date?: string) =>
  request.get('/quant/market/ingest-stats', { params: { date } })

/** 触发一次行情同步 */
export const triggerMarketSync = () => request.post('/quant/market/trigger-sync')
