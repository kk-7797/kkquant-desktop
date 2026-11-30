import { describe, expect, it } from 'vitest'
import { fuzzyMatch } from './useCommandPalette'

describe('fuzzyMatch 命令模糊匹配', () => {
  it('空查询返回零分空索引', () => {
    expect(fuzzyMatch('', '策略管理')).toEqual({ score: 0, indices: [] })
  })

  it('完全不匹配返回负分', () => {
    expect(fuzzyMatch('zzz', '策略管理').score).toBe(-1)
  })

  it('大小写不敏感命中并返回命中索引', () => {
    const hit = fuzzyMatch('STR', 'Strategy')
    expect(hit.score).toBeGreaterThanOrEqual(0)
    expect(hit.indices).toEqual([0, 1, 2])
  })

  it('词首边界命中得分高于普通命中', () => {
    const boundary = fuzzyMatch('rs', 'rsi 指标')
    const middle = fuzzyMatch('rs', 'bars 指标')
    expect(boundary.score).toBeGreaterThan(middle.score)
  })

  it('空文本返回负分', () => {
    expect(fuzzyMatch('a', '').score).toBe(-1)
  })
})
