import { describe, expect, it } from 'vitest'
import {
  buildReturnSeries,
  excessReturn,
  formatPct,
  lastFinite,
  toCumulativeReturns,
} from '@/utils/backtest-returns'

describe('回测收益率换算', () => {
  it('按各自起点归一化：账户权益（元）与基准（指数点位）不再混着比', () => {
    const r = toCumulativeReturns([100000, 101000, 99000])
    expect(r[0]).toBeCloseTo(0, 6)
    expect(r[1]).toBeCloseTo(1, 6)
    expect(r[2]).toBeCloseTo(-1, 6)
  })

  it('起点为 0 或全非法时返回空数组，不给出假的 0% 曲线', () => {
    expect(toCumulativeReturns([0, 0, 0])).toEqual([])
    expect(toCumulativeReturns([Number.NaN, Number.NaN])).toEqual([])
    expect(toCumulativeReturns([])).toEqual([])
  })

  it('序列里的 0 值不参与定基（避免除以 0 变 Infinity）', () => {
    const r = toCumulativeReturns([0, 50, 100])
    expect(r[1]).toBeCloseTo(0, 6)
    expect(r[2]).toBeCloseTo(100, 6)
  })

  it('把权益与基准一起换成百分比序列，并标出有没有基准', () => {
    const series = buildReturnSeries([
      { date: '2026-01-02', equity: 100000, benchmark: 10000 },
      { date: '2026-01-03', equity: 105000, benchmark: 10200 },
    ])
    expect(series.strategy[1]).toBeCloseTo(5, 6)
    expect(series.benchmark[1]).toBeCloseTo(2, 6)
    expect(series.hasBenchmark).toBe(true)

    const noBench = buildReturnSeries([{ date: '2026-01-02', equity: 100000, benchmark: Number.NaN }])
    expect(noBench.hasBenchmark).toBe(false)
  })

  it('超额 = 策略末值 − 基准末值；缺一侧时返回 null 而不是 0', () => {
    const series = buildReturnSeries([
      { date: 'd1', equity: 100000, benchmark: 10000 },
      { date: 'd2', equity: 110000, benchmark: 10300 },
    ])
    expect(excessReturn(series)).toBeCloseTo(7, 6)
    expect(excessReturn({ strategy: series.strategy, benchmark: [], hasBenchmark: false })).toBeNull()
  })

  it('末值取最后一个有限值（尾部 NaN 不影响结论）', () => {
    expect(lastFinite([1, 2, Number.NaN])).toBe(2)
    expect(lastFinite([Number.NaN])).toBeNull()
  })

  it('百分比文案带正负号，缺失给破折号', () => {
    expect(formatPct(3.456)).toBe('+3.46%')
    expect(formatPct(-1.2)).toBe('-1.20%')
    expect(formatPct(0)).toBe('0.00%')
    expect(formatPct(null)).toBe('—')
  })
})
