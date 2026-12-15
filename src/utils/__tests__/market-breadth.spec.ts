import { describe, expect, it } from 'vitest'

import {
  breadthHeadline,
  breadthSegments,
  formatAmount,
  limitHeadline,
  marketCaveat,
  turnoverLine
} from '../market-breadth'
import type { MarketBreadthSummary, TurnoverRow } from '@/api/modules/data-capability'

const summary: MarketBreadthSummary = {
  total: 3951,
  up: 1132,
  down: 2693,
  flat: 126,
  limitUp: 30,
  limitDown: 3,
  upShare: 0.2865
}

describe('市场宽度文案', () => {
  it('三段占比按家数算，加起来接近 100', () => {
    const segments = breadthSegments(summary)
    expect(segments.map((s) => s.key)).toEqual(['up', 'flat', 'down'])
    expect(segments.reduce((sum, s) => sum + s.count, 0)).toBe(3951)
    const totalPct = segments.reduce((sum, s) => sum + s.pct, 0)
    expect(Math.abs(totalPct - 100)).toBeLessThan(0.3)
  })

  it('没有快照时三段都是 0，不画假比例', () => {
    const segments = breadthSegments(null)
    expect(segments.every((s) => s.pct === 0)).toBe(true)
    expect(breadthHeadline(null)).toContain('还没有')
  })

  it('涨跌一句话带总数与上涨占比', () => {
    const text = breadthHeadline(summary)
    expect(text).toContain('上涨 1132')
    expect(text).toContain('下跌 2693')
    expect(text).toContain('共 3951 只')
    expect(text).toContain('28.6%')
  })

  it('涨停跌停单独给一行，没有数据时留空而不是「0/0」', () => {
    expect(limitHeadline(summary)).toBe('涨停 30 · 跌停 3')
    expect(limitHeadline({ ...summary, total: 0 })).toBe('')
  })

  it('金额按亿/万缩放，缺值给破折号', () => {
    expect(formatAmount(7453815305)).toBe('74.54 亿')
    expect(formatAmount(12345678)).toBe('1234.57 万')
    expect(formatAmount(900)).toBe('900 元')
    expect(formatAmount(null)).toBe('—')
  })

  it('榜单行没有涨跌幅就不带符号', () => {
    const row: TurnoverRow = {
      asOf: '2026-12-15', symbol: '300502', name: '新易盛', price: 186.41,
      changePct: null, amount: 7453815305, turnoverRate: 3.22, tickTime: '11:30:00'
    }
    expect(turnoverLine(row)).toBe('新易盛 74.54 亿')
    expect(turnoverLine({ ...row, changePct: -1.2 })).toBe('新易盛 74.54 亿 -1.20%')
  })

  it('口径提示说清两家不可拼', () => {
    expect(marketCaveat()).toContain('不能拼')
  })
})


