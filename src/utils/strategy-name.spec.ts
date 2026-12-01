// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import {
  cachedStrategyName,
  clearStrategyNameCache,
  rememberStrategyNames,
  strategyDisplayName,
} from './strategy-name'

describe('strategy-name', () => {
  beforeEach(() => {
    localStorage.clear()
    vi.restoreAllMocks()
  })

  it('行内名称优先', () => {
    expect(strategyDisplayName(74, 'AI 量价突破策略')).toBe('AI 量价突破策略')
  })

  it('行内名称缺失时用缓存', () => {
    rememberStrategyNames([{ strategyId: 74, strategyName: 'AI 量价突破策略' }])
    expect(cachedStrategyName(74)).toBe('AI 量价突破策略')
    expect(strategyDisplayName(74)).toBe('AI 量价突破策略')
  })

  it('缓存与行内都缺失时写「策略 #id」，不把裸 ID 当名称', () => {
    expect(strategyDisplayName(9403)).toBe('策略 #9403')
    expect(strategyDisplayName('9403', '9403')).toBe('策略 #9403')
    expect(strategyDisplayName(58, '', '不在策略库')).toBe('策略 #58（不在策略库）')
  })

  it('空名称不覆盖已有缓存', () => {
    rememberStrategyNames([{ strategyId: 7, strategyName: '双均线' }])
    rememberStrategyNames([{ strategyId: 7, strategyName: '' }, { strategyId: 7, strategyName: '7' }])
    expect(cachedStrategyName(7)).toBe('双均线')
  })

  it('字符串与数字 id 命中同一份缓存', () => {
    rememberStrategyNames([{ strategyId: '74', strategyName: 'AI 量价突破策略' }])
    expect(strategyDisplayName(74)).toBe('AI 量价突破策略')
  })

  it('无 id 且无名称时返回破折号', () => {
    expect(strategyDisplayName(null, '')).toBe('—')
  })

  it('清空缓存后回落到 ID 兜底', () => {
    rememberStrategyNames([{ strategyId: 9, strategyName: '网格' }])
    clearStrategyNameCache()
    expect(strategyDisplayName(9)).toBe('策略 #9')
  })
})
