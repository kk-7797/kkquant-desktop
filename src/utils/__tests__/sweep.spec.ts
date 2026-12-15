import { describe, expect, it } from 'vitest'

import {
  cellNote,
  cellReadable,
  cellStatusLabel,
  paramText,
  sweepCaveat,
  sweepHeadline,
  sweepIncompleteNote,
  type SweepCellLike,
  type SweepSummaryLike,
} from '../sweep'

function cell(patch: Partial<SweepCellLike> = {}): SweepCellLike {
  return { params: { fast: 5, slow: 20 }, status: 'ok', reason: null, return_pct: 1.2, ...patch }
}

function summary(patch: Partial<SweepSummaryLike> = {}): SweepSummaryLike {
  return {
    cells: 9,
    ok: 9,
    invalid: 0,
    error: 0,
    positive_share: 0.5556,
    return_min: -3.2,
    return_max: 8.1,
    complete: true,
    ...patch,
  }
}

describe('参数扫描：怎么读', () => {
  it('参数按传入顺序写，不重排', () => {
    expect(paramText({ slow: 20, fast: 5 })).toBe('slow=20 · fast=5')
  })

  it('三种状态各有说法，invalid 与 error 分开', () => {
    expect(cellStatusLabel(cell())).toBe('跑出')
    expect(cellStatusLabel(cell({ status: 'invalid' }))).toBe('参数不成立')
    expect(cellStatusLabel(cell({ status: 'error' }))).toBe('没跑出来')
  })

  it('不成立的格子不能读数', () => {
    expect(cellReadable(cell())).toBe(true)
    expect(cellReadable(cell({ status: 'invalid', reason: '快线周期不短于慢线' }))).toBe(false)
  })

  it('不成立的格子给原因，不给 0', () => {
    expect(cellNote(cell({ status: 'invalid', reason: '快线周期不短于慢线' })))
      .toBe('快线周期不短于慢线')
    expect(cellNote(cell({ status: 'error' }))).toBe('没跑出来')
    expect(cellNote(cell())).toBe('')
  })

  it('全部跑出时只说整张网格成什么样', () => {
    expect(sweepHeadline(summary())).toBe('9 格全部跑出；5 格为正，收益 -3.20% ~ +8.10%')
  })

  it('有空格时先报缺，再报分布', () => {
    const text = sweepHeadline(summary({ cells: 9, ok: 7, invalid: 1, error: 1, positive_share: 0.5 }))
    expect(text).toContain('9 格里 7 格跑出')
    expect(text).toContain('1 格参数不成立')
    expect(text).toContain('1 格没跑出来')
  })

  it('全是不成立的格子时不编收益区间', () => {
    const text = sweepHeadline(summary({
      ok: 0, invalid: 9, positive_share: null, return_min: null, return_max: null,
    }))
    expect(text).toBe('9 格里 0 格跑出；9 格参数不成立')
  })

  it('空网格直说，不显示 0%', () => {
    expect(sweepHeadline(summary({ cells: 0, ok: 0, positive_share: null, return_min: null, return_max: null })))
      .toBe('这张网格是空的')
  })

  it('网格没跑全时提醒别当成「其余格里没有更好的」', () => {
    expect(sweepIncompleteNote(summary())).toBeNull()
    expect(sweepIncompleteNote(summary({ ok: 8, error: 1, complete: false })))
      .toContain('不完整')
  })

  it('固定提醒里写明不排序、不标最优', () => {
    const caveat = sweepCaveat()
    expect(caveat).toContain('不排序')
    expect(caveat).toContain('过拟合')
  })
})
