import { describe, expect, it } from 'vitest'
import {
  fmtPct,
  fromCloudBacktestMetrics,
  fromLocalBacktest,
  pctToRatio,
} from '../backtestMetrics'

describe('backtestMetrics 口径', () => {
  it('本机回测字段本身就是百分数，不做换算', () => {
    const m = fromLocalBacktest({
      return_pct: 12.34,
      annualized_return: 15.2,
      max_drawdown_pct: 8.5,
      sharpe_ratio: 1.23,
      bars: 480,
      trades: { total: 36, win_rate: 55.56 },
    })!
    expect(m.totalReturnPct).toBe(12.34)
    expect(m.annualReturnPct).toBe(15.2)
    expect(m.maxDrawdownPct).toBe(8.5)
    expect(m.winRatePct).toBe(55.56)
    expect(m.source).toBe('local')
    expect(m.rawUnit).toBe('pct')
  })

  it('云端 resultMetrics 是比率，统一折成百分数', () => {
    const m = fromCloudBacktestMetrics(
      JSON.stringify({ totalReturn: 0.1234, annualReturn: 0.2, maxDrawdown: 0.085, winRate: 0.556 })
    )!
    expect(m.totalReturnPct).toBeCloseTo(12.34, 4)
    expect(m.annualReturnPct).toBeCloseTo(20, 4)
    expect(m.maxDrawdownPct).toBeCloseTo(8.5, 4)
    expect(m.winRatePct).toBeCloseTo(55.6, 4)
    expect(m.source).toBe('cloud')
  })

  it('云端已显式写 *Pct 时不重复 ×100', () => {
    const m = fromCloudBacktestMetrics({ totalReturnPct: 12.34, maxDrawdownPct: 8.5 })!
    expect(m.totalReturnPct).toBe(12.34)
    expect(m.maxDrawdownPct).toBe(8.5)
  })

  it('不靠"小于 1 就当比率"猜单位：0.8% 必须是 0.8', () => {
    const m = fromCloudBacktestMetrics({ totalReturnPct: 0.8 })!
    expect(m.totalReturnPct).toBe(0.8)
  })

  it('坏数据返回 null，不抛异常', () => {
    expect(fromCloudBacktestMetrics('')).toBeNull()
    expect(fromCloudBacktestMetrics('not-json')).toBeNull()
    expect(fromLocalBacktest(null)).toBeNull()
  })

  it('比率换算与展示只走一处', () => {
    expect(pctToRatio(12.34)).toBeCloseTo(0.1234, 6)
    expect(pctToRatio(null)).toBe(0)
    expect(fmtPct(12.34)).toBe('12.34%')
    expect(fmtPct(null)).toBe('—')
  })
})
