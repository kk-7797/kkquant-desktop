/**
 * 公共研究源 API 契约：路径、查询参数与默认缓存优先的语义。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  localJson: vi.fn((_path: string, _init?: unknown) => Promise.resolve({}))
}))

vi.mock('@/api/modules/local', () => ({ localJson: mocks.localJson }))

import { fetchResearch, getDataCalendar, getResearchSummary } from './data-capability'

beforeEach(() => mocks.localJson.mockClear())

describe('公共研究源端点', () => {
  it('summary 是只读 GET，不带任何参数', () => {
    getResearchSummary()
    expect(mocks.localJson.mock.calls[0][0]).toBe('/api/data/research/summary')
  })

  it('按需抓取只带 symbol：默认走本地落库', () => {
    fetchResearch('fundamental.report', '600519')
    expect(mocks.localJson.mock.calls[0][0]).toBe(
      '/api/data/research/fundamental.report?symbol=600519'
    )
  })

  it('refresh 与 limit 才出网参数', () => {
    fetchResearch('valuation.history', 'USHA600519', { refresh: true, limit: 8 })
    expect(mocks.localJson.mock.calls[0][0]).toBe(
      '/api/data/research/valuation.history?symbol=USHA600519&refresh=1&limit=8'
    )
  })
})

describe('交易日历快照', () => {
  it('默认只读本地：不带 refresh 参数', () => {
    getDataCalendar()
    expect(mocks.localJson.mock.calls[0][0]).toBe('/api/data/calendar')
  })

  it('显式刷新才带 refresh=1', () => {
    getDataCalendar(true)
    expect(mocks.localJson.mock.calls[0][0]).toBe('/api/data/calendar?refresh=1')
  })
})
