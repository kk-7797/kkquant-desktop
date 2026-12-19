/**
 * 行情监控 API 契约测试：快照接口 symbols 必填，响应按 MarketSnapshotVO 字段归一化。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
const storeMocks = vi.hoisted(() => ({ standalone: false }))
const localMocks = vi.hoisted(() => ({ localJson: vi.fn() }))
vi.mock('@/api/base', () => ({ default: { get: mocks.get, post: mocks.post } }))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ isStandalone: storeMocks.standalone }),
}))
vi.mock('./local/http', () => ({ localJson: localMocks.localJson }))

import {
  extractMarketSnapshotList,
  getMarketSnapshot,
  normalizeMarketSnapshot,
} from './market'

describe('market api', () => {
  beforeEach(() => {
    mocks.get.mockReset().mockResolvedValue({ data: { data: [] } })
    storeMocks.standalone = false
    localMocks.localJson.mockReset().mockResolvedValue({ items: [] })
  })

  it('单机模式 getMarketSnapshot 走本机 /api/market/snapshot 并保持在线同名字段', async () => {
    storeMocks.standalone = true
    localMocks.localJson.mockResolvedValue({
      items: [{
        symbol: 'SH600519', name: '贵州茅台', latestPrice: 1500.5, prevClose: 1490,
        change: 10.5, pctChg: 0.7047, volume: 1000, amount: 1500500,
        turnoverRate: null, ts: 1797647400000, source: 'kkdate',
      }],
    })

    const res = await getMarketSnapshot('SH600519, SZ000858')
    expect(mocks.get).not.toHaveBeenCalled()
    expect(localMocks.localJson).toHaveBeenCalledWith('/api/market/snapshot', {
      method: 'POST',
      body: JSON.stringify({ symbols: ['SH600519', 'SZ000858'] }),
    })
    const list = extractMarketSnapshotList(res)
    expect(list).toHaveLength(1)
    expect(list[0].latestPrice).toBe(1500.5)
    expect(list[0].change).toBe(10.5)
    expect(list[0].pctChg).toBe(0.7047)
    expect(list[0].turnoverRate).toBeUndefined()
    expect(list[0].ts).toBe(1797647400000)
    expect(list[0].source).toBe('kkdate')
  })

  it('getMarketSnapshot 必传 symbols 并放在 query params', async () => {
    await getMarketSnapshot('SH600519,SZ000858')
    expect(mocks.get).toHaveBeenCalledWith('/quant/market/snapshot', {
      params: { symbols: 'SH600519,SZ000858' },
    })
  })

  it('normalizeMarketSnapshot 对齐 MarketSnapshotVO 字段并兼容字符串化 BigDecimal', () => {
    const row = normalizeMarketSnapshot({
      symbol: 'SH600519',
      name: '贵州茅台',
      latestPrice: '1500.50',
      prevClose: 1490,
      pctChg: '0.71',
      change: '10.5',
      volume: 1000,
      amount: '1500500',
      turnoverRate: '0.12',
      ts: 1766123456000,
      source: 'ifind',
    })
    expect(row).toEqual({
      symbol: 'SH600519',
      name: '贵州茅台',
      latestPrice: 1500.5,
      prevClose: 1490,
      pctChg: 0.71,
      change: 10.5,
      volume: 1000,
      amount: 1500500,
      turnoverRate: 0.12,
      ts: 1766123456000,
      source: 'ifind',
    })
  })

  it('normalizeMarketSnapshot 兼容旧字段且缺失保持 undefined 不补 0', () => {
    const row = normalizeMarketSnapshot({ symbol: 'SZ000858', lastPrice: 120, changePercent: -1.2 })
    expect(row.latestPrice).toBe(120)
    expect(row.pctChg).toBe(-1.2)
    expect(row.prevClose).toBeUndefined()
    expect(row.turnoverRate).toBeUndefined()
  })

  it('extractMarketSnapshotList 支持 R<List> 与分页 records', () => {
    const list = extractMarketSnapshotList({
      data: { data: [{ symbol: 'SH600519', latestPrice: 1500, pctChg: 0.5 }] },
    })
    expect(list).toHaveLength(1)
    expect(list[0].latestPrice).toBe(1500)
    expect(list[0].pctChg).toBe(0.5)

    const paged = extractMarketSnapshotList({ data: { records: [{ symbol: 'SZ000858', latestPrice: 120 }] } })
    expect(paged).toHaveLength(1)
    expect(paged[0].symbol).toBe('SZ000858')
    expect(extractMarketSnapshotList({ data: null })).toEqual([])
  })
})