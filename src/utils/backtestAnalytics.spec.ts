import { describe, expect, it } from 'vitest'
import {
  buildCostStats,
  buildMonthlyReturns,
  fmtPct,
  fmtWan,
  normalizeCostStats,
  toWan,
  type FillLike,
} from './backtestAnalytics'

describe('buildMonthlyReturns', () => {
  it('按月末净值链式算月度收益，首月留空而不是 0', () => {
    const rows = buildMonthlyReturns([
      { date: '2024-01-31', value: 100000 },
      { date: '2024-02-29', value: 110000 },
      { date: '2024-03-29', value: 99000 },
      { date: '2024-12-31', value: 120000 },
      { date: '2025-01-31', value: 126000 },
    ])
    expect(rows.map((r) => r.year)).toEqual([2024, 2025])
    expect(rows[0].months).toHaveLength(12)
    expect(rows[0].months[0]).toBeNull()
    expect(rows[0].months[1]).toBe(10)
    expect(rows[0].months[2]).toBe(-10)
    // 3 月 → 12 月：(120000 / 99000 - 1) * 100
    expect(rows[0].months[11]).toBeCloseTo(21.21, 2)
    expect(rows[1].months[0]).toBe(5)
    expect(rows[1].months[1]).toBeNull()
  })

  it('同月多点只保留月末值', () => {
    const rows = buildMonthlyReturns([
      { date: '2024-01-05', value: 100000 },
      { date: '2024-01-31', value: 102000 },
      { date: '2024-02-29', value: 104040 },
    ])
    expect(rows[0].months[0]).toBeNull()
    // 用 1 月末 102000 做基数，而不是 1 月 5 日的 100000
    expect(rows[0].months[1]).toBeCloseTo(2, 2)
  })

  it('兼容网页控制台的 equity 字段；不足两个月返回空', () => {
    expect(buildMonthlyReturns([{ date: '2024-01-31', equity: 10000 }])).toEqual([])
    const rows = buildMonthlyReturns([
      { date: '2024-01-31', equity: 10000 },
      { date: '2024-02-29', equity: 10500 },
    ])
    expect(rows[0].months[1]).toBeCloseTo(5, 2)
  })
})

describe('buildCostStats', () => {
  it('没有逐笔成交时只给净利与毛利，并明确提示不可拆', () => {
    const stats = buildCostStats({
      equity: [
        { date: '2024-01-31', value: 10000 },
        { date: '2024-12-31', value: 12000 },
      ],
      initialCash: 10000,
    })!
    expect(stats.netProfit).toBe(2000)
    expect(stats.grossProfit).toBe(2000)
    expect(stats.fee).toBe(0)
    expect(stats.costTotal).toBe(0)
    expect(stats.costRatio).toBe(0)
    expect(stats.trades).toBe(0)
    expect(stats.notes[0]).toContain('没有逐笔成交明细')
  })

  it('有逐笔成交时佣金按真实扣费、印花税按卖出侧日期分段、滑点按成交额估算', () => {
    const fills: FillLike[] = [
      { status: 'completed', is_buy: true, date: '2023-05-10', value: 50000, commission: 7.5 },
      { status: 'completed', is_buy: false, date: '2023-05-20', value: 55000, commission: 8.25 },
      { status: 'completed', is_buy: false, date: '2024-03-01', value: 60000, commission: 9 },
      { status: 'rejected', is_buy: true, date: '2024-04-01', value: 99999, commission: 999 },
    ]
    const stats = buildCostStats({
      equity: [
        { date: '2023-12-29', value: 104000 },
        { date: '2024-12-31', value: 110000 },
      ],
      initialCash: 100000,
      finalValue: 110000,
      fills,
    })!

    expect(stats.fee).toBeCloseTo(24.75, 2)
    expect(stats.turnover).toBeCloseTo(165000, 2)
    // 2023-05-20 在 2023-08-28 之前按千分之一，2024 那笔按万分之五
    expect(stats.stampTax).toBeCloseTo(55 + 30, 2)
    expect(stats.slippage).toBeCloseTo(82.5, 2)
    expect(stats.costTotal).toBeCloseTo(192.25, 2)
    expect(stats.netProfit).toBe(10000)
    expect(stats.grossProfit).toBeCloseTo(10024.75, 2)
    expect(stats.costRatio).toBeCloseTo(1.92, 2)
    expect(stats.trades).toBe(3)

    expect(stats.byYear.map((r) => r.year)).toEqual([2023, 2024])
    expect(stats.byYear[0].net).toBe(4000)
    expect(stats.byYear[0].fee).toBeCloseTo(15.75, 2)
    expect(stats.byYear[0].feeRatio).toBeCloseTo(0.39, 2)
    expect(stats.byYear[0].trades).toBe(2)
    expect(stats.byYear[1].net).toBe(6000)
    expect(stats.byYear[1].fee).toBeCloseTo(9, 2)

    const sum = stats.breakdown.reduce((acc, b) => acc + b.ratio, 0)
    expect(sum).toBeGreaterThan(99.9)
    expect(sum).toBeLessThan(100.1)
    // 冲击成本没建模，必须固定 0 且标记 model
    const impact = stats.breakdown.find((b) => b.key === 'impact')!
    expect(impact.amount).toBe(0)
    expect(impact.source).toBe('model')
    expect(stats.breakdown.find((b) => b.key === 'commission')!.source).toBe('broker')
  })

  it('毛利为负时费用占比给 null，不写 0 骗人', () => {
    const stats = buildCostStats({
      equity: [{ date: '2024-12-31', value: 90000 }],
      initialCash: 100000,
      finalValue: 90000,
      fills: [{ status: 'completed', is_buy: true, date: '2024-06-03', value: 50000, commission: 10 }],
    })!
    expect(stats.fee).toBe(10)
    expect(stats.netProfit).toBe(-10000)
    expect(stats.grossProfit).toBe(-9990)
    expect(stats.costRatio).toBeNull()
    expect(stats.byYear.at(-1)!.feeRatio).toBeNull()
  })

  it('初始资金缺失且净值为空时返回 null', () => {
    expect(buildCostStats({ equity: [] })).toBeNull()
  })
})

describe('normalizeCostStats', () => {
  it('把后端 snake_case 转成前端结构，缺字段给安全默认', () => {
    const stats = normalizeCostStats({
      initial_cash: 100000,
      final_value: 105000,
      net_profit: 5000,
      fee: 100,
      gross_profit: 5100,
      stamp_tax: 60,
      slippage: 80,
      cost_total: 240,
      cost_ratio: 4.71,
      turnover: 160000,
      trades: 2,
      by_year: [{ year: 2024, net: 5000, fee: 100, gross: 5100, fee_ratio: 1.96, trades: 2 }],
      breakdown: [{ key: 'commission', label: '佣金', amount: 100, ratio: 41.67, source: 'broker' }],
      notes: ['口径一'],
    })!
    expect(stats.netProfit).toBe(5000)
    expect(stats.costTotal).toBe(240)
    expect(stats.costRatio).toBe(4.71)
    expect(stats.byYear[0].feeRatio).toBeCloseTo(1.96, 2)
    expect(stats.breakdown[0].source).toBe('broker')
    expect(stats.notes).toEqual(['口径一'])
  })

  it('未知的 source 一律当估算；空输入返回 null', () => {
    const stats = normalizeCostStats({
      breakdown: [{ key: 'x', amount: 1, source: 'bogus' }],
    })!
    expect(stats.breakdown[0].source).toBe('model')
    expect(stats.costRatio).toBeNull()
    expect(stats.notes).toEqual([])
    expect(normalizeCostStats(null)).toBeNull()
  })
})

describe('格式化', () => {
  it('万元与百分比统一口径', () => {
    expect(toWan(3879200)).toBe(387.92)
    expect(fmtWan(3879200)).toBe('387.92 万')
    expect(fmtWan(-6649.46)).toBe('-0.66 万')
    expect(fmtPct(16.2, 1)).toBe('16.2%')
    expect(fmtPct(null)).toBe('—')
    expect(fmtWan(Number.NaN)).toBe('—')
  })
})
