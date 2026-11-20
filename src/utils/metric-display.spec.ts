import { describe, expect, it } from 'vitest'
import { formatMetric, hasMissingMetric } from '@/utils/metric-display'

describe('绩效指标空值口径（W5-4）', () => {
  it('null / undefined 显示破折号，不是 0', () => {
    expect(formatMetric(null)).toBe('—')
    expect(formatMetric(undefined)).toBe('—')
    expect(formatMetric(NaN)).toBe('—')
  })

  it('真值照常显示，可带后缀', () => {
    expect(formatMetric(0)).toBe('0')
    expect(formatMetric(0, '%')).toBe('0%')
    expect(formatMetric(1.2345)).toBe('1.2345')
  })

  it('任一项缺值就判定为需要说明口径', () => {
    expect(hasMissingMetric({ annualized_return: 12.3, sharpe_ratio: 1.4, calmar_ratio: 0.8 })).toBe(false)
    expect(hasMissingMetric({ annualized_return: null, sharpe_ratio: 1.4, calmar_ratio: 0.8 })).toBe(true)
    expect(hasMissingMetric({ annualized_return: 0, sharpe_ratio: null, calmar_ratio: null })).toBe(true)
    expect(hasMissingMetric(null)).toBe(false)
  })

  it('0 不算缺值：年化 0% 是真值，不该被当成没算出来', () => {
    expect(hasMissingMetric({ annualized_return: 0, sharpe_ratio: 0, calmar_ratio: 0 })).toBe(false)
  })
})
