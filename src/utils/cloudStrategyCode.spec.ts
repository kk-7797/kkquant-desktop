import { describe, expect, it } from 'vitest'
import { toCloudStrategyCode, isCloudDialectError, smaCrossCloudCode } from '@/utils/cloudStrategyCode'

describe('toCloudStrategyCode 模板转写', () => {
  it('入参为 null/undefined 返回 null', () => {
    expect(toCloudStrategyCode(null)).toBeNull()
    expect(toCloudStrategyCode(undefined)).toBeNull()
  })

  it('非 sma_cross 模板返回 null', () => {
    expect(toCloudStrategyCode({ template: 'rsi' })).toBeNull()
    expect(toCloudStrategyCode({ template: 'MACD' })).toBeNull()
    expect(toCloudStrategyCode({ template: '' })).toBeNull()
    expect(toCloudStrategyCode({})).toBeNull()
  })

  it('sma_cross 缺省参数回退默认 5/20', () => {
    const code = toCloudStrategyCode({ template: 'sma_cross' })
    expect(code).not.toBeNull()
    expect(code).toContain('class DualMaCloud')
    expect(code).toContain('fast = 5')
    expect(code).toContain('slow = 20')
  })

  it('自定义参数注入代码', () => {
    const code = toCloudStrategyCode({ template: 'sma_cross', fast: 10, slow: 30 })
    expect(code).toContain('fast = 10')
    expect(code).toContain('slow = 30')
  })

  it('非法/非正周期回退默认；slow 小于 fast 时抬到 fast+1', () => {
    const code = toCloudStrategyCode({ template: 'sma_cross', fast: 'abc', slow: -3 })
    expect(code).toContain('fast = 5')
    expect(code).toContain('slow = 20')

    const clamped = toCloudStrategyCode({ template: 'sma_cross', fast: 20, slow: 5 })
    expect(clamped).toContain('fast = 20')
    expect(clamped).toContain('slow = 21')
  })
})

describe('smaCrossCloudCode 直接生成', () => {
  it('按传入快慢周期注入类属性', () => {
    const code = smaCrossCloudCode(8, 25)
    expect(code).toContain('fast = 8')
    expect(code).toContain('slow = 25')
  })
})

describe('isCloudDialectError 方言错误归类', () => {
  it('命中三类 backtrader 方言错误', () => {
    expect(isCloudDialectError("name 'bt' is not defined")).toBe(true)
    expect(isCloudDialectError('沙箱禁止导入模块 backtrader')).toBe(true)
    expect(isCloudDialectError("No module named 'backtrader'")).toBe(true)
  })

  it('空串或无关报错返回 false', () => {
    expect(isCloudDialectError('')).toBe(false)
    expect(isCloudDialectError('网络超时，请重试')).toBe(false)
    expect(isCloudDialectError('策略参数不合法')).toBe(false)
  })
})
