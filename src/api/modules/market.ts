/**
 * 行情健康 / 快照 / 入库统计 API
 * 后端: MarketHealthController (/quant/market)
 * 权限: monitor:realtime-quote:get
 */
import request from '@/api/base'
import { useUserStore } from '@/stores/user'
import { localJson } from './local/http'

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

/** 行情快照（与后端 MarketSnapshotVO 字段对齐） */
export interface MarketSnapshotItem {
  symbol?: string
  /** 标的名称 */
  name?: string
  /** 最新价 */
  latestPrice?: number
  /** 昨收 */
  prevClose?: number
  /** 涨跌幅(%) */
  pctChg?: number
  /** 涨跌额 */
  change?: number
  /** 成交量 */
  volume?: number
  /** 成交额 */
  amount?: number
  /** 换手率(%) */
  turnoverRate?: number
  /** 数据时间戳（毫秒） */
  ts?: number
  /** 数据来源 */
  source?: string
  [k: string]: unknown
}

function pickNumber(row: Record<string, unknown>, keys: string[]): number | undefined {
  for (const key of keys) {
    const raw = row[key]
    if (typeof raw === 'number' && Number.isFinite(raw)) return raw
    if (typeof raw === 'string' && raw.trim() !== '') {
      const num = Number(raw)
      if (Number.isFinite(num)) return num
    }
  }
  return undefined
}

function pickString(row: Record<string, unknown>, keys: string[]): string | undefined {
  for (const key of keys) {
    const raw = row[key]
    if (typeof raw === 'string' && raw.trim() !== '') return raw
  }
  return undefined
}

/** 把后端快照（含字符串化 BigDecimal 与历史别名）归一化为 MarketSnapshotItem；缺字段保持 undefined，不补 0。 */
export function normalizeMarketSnapshot(input: unknown): MarketSnapshotItem {
  const row = input && typeof input === 'object' ? (input as Record<string, unknown>) : {}
  return {
    symbol: pickString(row, ['symbol']),
    name: pickString(row, ['name']),
    latestPrice: pickNumber(row, ['latestPrice', 'lastPrice']),
    prevClose: pickNumber(row, ['prevClose']),
    pctChg: pickNumber(row, ['pctChg', 'changePercent']),
    change: pickNumber(row, ['change']),
    volume: pickNumber(row, ['volume']),
    amount: pickNumber(row, ['amount']),
    turnoverRate: pickNumber(row, ['turnoverRate']),
    ts: pickNumber(row, ['ts']),
    source: pickString(row, ['source']),
  }
}

/** 解包 axios 响应并归一化快照列表；支持数组、R<List>、分页 records 三种形态。 */
export function extractMarketSnapshotList(response: unknown): MarketSnapshotItem[] {
  const body = response as { data?: unknown } | null
  let payload: unknown = body?.data
  if (payload && typeof payload === 'object' && !Array.isArray(payload)) {
    const inner = payload as { data?: unknown; records?: unknown }
    if (inner.data !== undefined) payload = inner.data
    else if (Array.isArray(inner.records)) payload = inner.records
  }
  if (Array.isArray(payload)) return payload.map(normalizeMarketSnapshot)
  return []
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

/** 本机行情快照：quant-desk `/api/market/snapshot` 输出与在线 MarketSnapshotVO 同名字段。 */
export async function getLocalMarketSnapshot(symbols: string) {
  const list = symbols
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean)
  if (!list.length) return { data: { data: [] as MarketSnapshotItem[] } }
  const resp = await localJson<{ items?: unknown[] }>('/api/market/snapshot', {
    method: 'POST',
    body: JSON.stringify({ symbols: list }),
  })
  return { data: { data: (resp?.items || []).map(normalizeMarketSnapshot) } }
}

/**
 * 行情快照。在线模式走 `GET /quant/market/snapshot`（symbols 必填，逗号分隔，
 * 如 SH600519,SZ000858）；单机模式直连本机 quant-desk `/api/market/snapshot`。
 */
export const getMarketSnapshot = async (symbols: string) => {
  let standalone = false
  try {
    standalone = Boolean(useUserStore().isStandalone)
  } catch {
    standalone = false
  }
  if (standalone) return getLocalMarketSnapshot(symbols)
  return request.get('/quant/market/snapshot', { params: { symbols } })
}

/** 行情入库统计（按日期） */
export const getMarketIngestStats = (date?: string) =>
  request.get('/quant/market/ingest-stats', { params: { date } })

/** 触发一次行情同步 */
export const triggerMarketSync = () => request.post('/quant/market/trigger-sync')
