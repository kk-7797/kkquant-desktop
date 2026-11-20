import { describe, it, expect } from 'vitest'
import { strategySymbol } from '../strategy-symbol'

describe('策略自带标的解析（B1）', () => {
  it('读 params.assumptions.symbol，与引擎口径一致', () => {
    expect(strategySymbol({ params: { assumptions: { symbol: '600519' } } })).toBe('600519')
  })

  it('兼容 params.symbol / params.code 兜底', () => {
    expect(strategySymbol({ params: { symbol: '000001' } })).toBe('000001')
    expect(strategySymbol({ params: { code: 'AAPL' } })).toBe('AAPL')
  })

  it('没有自带标的时返回空串，供前置校验拦截', () => {
    expect(strategySymbol({ params: { assumptions: {} } })).toBe('')
    expect(strategySymbol({})).toBe('')
    expect(strategySymbol(null)).toBe('')
  })

  it('去掉首尾空白', () => {
    expect(strategySymbol({ params: { assumptions: { symbol: '  600519  ' } } })).toBe('600519')
  })
})
