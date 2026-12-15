import { describe, expect, it } from 'vitest'

import { pnlCoverageNote } from '../pnl-coverage'

describe('pnlCoverageNote', () => {
  it('全部覆盖时不啰嗦', () => {
    expect(
      pnlCoverageNote({ value: 120, pct: 0.3, covered: 3, total: 3, excluded_stale: 0 })
    ).toBeNull()
  })

  it('剔除了停牌/陈旧报价要说清剔了几只', () => {
    const note = pnlCoverageNote({
      value: 120,
      pct: 0.3,
      covered: 4,
      total: 5,
      excluded_stale: 1
    })
    expect(note).toContain('4/5')
    expect(note).toContain('1 只')
    expect(note).toContain('停牌')
  })

  it('有多只被剔除时逐一点数，不说「若干」', () => {
    const note = pnlCoverageNote({
      value: -80,
      pct: -0.2,
      covered: 3,
      total: 6,
      excluded_stale: 3
    })
    expect(note).toContain('3/6')
    expect(note).toContain('3 只')
  })

  it('没有剔除但覆盖不全时说明是缺现价/昨收', () => {
    const note = pnlCoverageNote({ value: 10, covered: 1, total: 3, excluded_stale: 0 })
    expect(note).toContain('1/3')
    expect(note).toContain('缺现价或昨收')
  })

  it('后端没给 excluded_stale 的老字段也能判覆盖', () => {
    const note = pnlCoverageNote({ value: 10, covered: 2, total: 4 })
    expect(note).toContain('2/4')
    expect(note).not.toContain('停牌')
  })

  it('值不可用时这里不解释——那是「不可用」与 reason 的事', () => {
    expect(
      pnlCoverageNote({
        value: null,
        covered: 0,
        total: 3,
        excluded_stale: 3,
        reason: '3 只持仓报价停牌/陈旧，今日盈亏不可用'
      })
    ).toBeNull()
  })

  it('没有数据源时返回 null，不渲染半句话', () => {
    expect(pnlCoverageNote(null)).toBeNull()
    expect(pnlCoverageNote(undefined)).toBeNull()
  })

  it('没有持仓（total 为 0）时也不生成说明', () => {
    expect(pnlCoverageNote({ value: 0, covered: 0, total: 0 })).toBeNull()
  })
})
