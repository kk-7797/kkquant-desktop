import { describe, expect, it } from 'vitest'
import {
  annotateText,
  buildPool,
  collectNumbers,
  extractNumbers,
  isExemptNumber,
  scanNumbers,
} from '../numberFidelity'

function poolOf(...entries: unknown[]) {
  return buildPool(entries)
}

describe('scanNumbers / extractNumbers', () => {
  it('识别带量级和百分号的数字', () => {
    const tokens = scanNumbers('夏普 1.82，回撤 -12.5%，成交 1.2 亿元')
    expect(tokens.map((t) => [t.raw, t.unit])).toEqual([
      ['1.82', ''],
      ['-12.5', '%'],
      ['1.2', '亿'],
    ])
    expect(tokens[2].base).toBeCloseTo(1.2e8)
  })

  it('千分位按一个数字处理', () => {
    const [token] = scanNumbers('市值 12,000 万元')
    expect(token.value).toBe(12000)
    expect(token.unit).toBe('万')
    expect(token.base).toBe(1.2e8)
  })

  it('去掉日期、年份、股票代码和小计数', () => {
    const text = '2026-12-14 收盘，600519 涨 2%，持仓 3 只，9:30 开盘，第 4 条'
    const tokens = extractNumbers(text)
    expect(tokens.map((t) => t.raw)).toEqual(['2'])
  })

  it('小数与小数刻度不算豁免', () => {
    const tokens = extractNumbers('换手率 3.5%，量比 1.02')
    expect(tokens.map((t) => t.raw)).toEqual(['3.5', '1.02'])
  })
})

describe('isExemptNumber', () => {
  it('负号开头的裸整数不因邻接符号被误豁免', () => {
    const text = '相对基准 -15'
    const [token] = scanNumbers(text)
    expect(isExemptNumber(token, text)).toBe(false)
  })
})

describe('collectNumbers / buildPool', () => {
  it('递归收集对象、数组、数字字符串', () => {
    const values = collectNumbers({ a: { b: [1.5, '2.5', '3.5%'] }, c: '12.34' })
    expect(values).toContain(1.5)
    expect(values).toContain(2.5)
    expect(values).toContain(0.035)
    expect(values).toContain(12.34)
  })

  it('工具 JSON 文本里的数字也能进池', () => {
    const pool = poolOf('{"sharpe":1.82,"max_drawdown":-0.125}')
    expect(pool.values).toContain(1.82)
    expect(pool.values).toContain(-0.125)
  })
})

describe('annotateText', () => {
  it('能在证据池找到的数字不标注', () => {
    const report = annotateText('夏普 1.82，最大回撤 -12.5%', poolOf({ sharpe: 1.82, mdd: -0.125 }))
    expect(report.total).toBe(2)
    expect(report.issues).toHaveLength(0)
    expect(report.annotated).toBe('夏普 1.82，最大回撤 -12.5%')
  })

  it('找不到出处的数字就地标注，正文其它内容不动', () => {
    const report = annotateText('夏普 1.82，回撤 -12.5%', poolOf({ sharpe: 1.82 }))
    expect(report.issues.map((i) => i.raw)).toEqual(['-12.5'])
    expect(report.annotated).toBe('夏普 1.82，回撤 -12.5%（未核实）')
  })

  it('多个未核实数字按原文顺序标注', () => {
    const report = annotateText('夏普 1.9，回撤 -8.8%，胜率 61%', poolOf({ sharpe: 1.82 }))
    expect(report.annotated).toBe('夏普 1.9（未核实），回撤 -8.8%（未核实），胜率 61%（未核实）')
    expect(report.matched).toBe(0)
  })

  it('量级一致时按单位换算后算命中', () => {
    const report = annotateText('成交额 1.2 亿元', poolOf({ amount: 120000000 }))
    expect(report.issues).toHaveLength(0)
  })

  it('量级不匹配时给出 magnitude 原因', () => {
    const report = annotateText('成交额 1.2 亿元', poolOf({ amount: 12000 }))
    expect(report.issues).toHaveLength(1)
    expect(report.issues[0].reason).toBe('magnitude')
  })

  it('百分数在库里是小数也能命中', () => {
    const report = annotateText('年化 12.34%', poolOf({ annual: 0.1234 }))
    expect(report.issues).toHaveLength(0)
  })

  it('展示层四舍五入在容差内', () => {
    const report = annotateText('盈亏比 37.40 倍', poolOf({ ratio: 37.3977 }))
    expect(report.issues).toHaveLength(0)
  })

  it('证据池为空时全部待核实', () => {
    const report = annotateText('持仓 35 只，浮盈 12800 元', poolOf())
    expect(report.total).toBe(2)
    expect(report.issues).toHaveLength(2)
    expect(report.annotated).toContain('35（未核实）')
    expect(report.annotated).toContain('12800 元（未核实）')
  })

  it('上下文片段带前后文，方便在详情里定位', () => {
    const report = annotateText('今日盈亏 12800 元，主要来自茅台', poolOf())
    expect(report.issues[0].context).toContain('今日盈亏')
    expect(report.issues[0].context).toContain('主要来自')
  })

  it('空正文不报错', () => {
    const report = annotateText('', poolOf({ a: 1 }))
    expect(report.total).toBe(0)
    expect(report.annotated).toBe('')
  })
})
