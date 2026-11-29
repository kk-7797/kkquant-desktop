import { describe, expect, it } from 'vitest'

import {
  clearedLedgerFilters,
  extraFilterCount,
  hasLedgerFilters,
  ledgerEmptyAction,
  ledgerEmptyText,
  moreFiltersToggleLabel,
} from '@/utils/ledger-empty'

const blank = { date: '', status: '', symbol: '', rejectReason: '' }

describe('复盘台账空表口径', () => {
  it('四类条件任一非空才算筛过（空格的标的不算）', () => {
    expect(hasLedgerFilters(blank)).toBe(false)
    expect(hasLedgerFilters({ ...blank, symbol: '   ' })).toBe(false)
    expect(hasLedgerFilters({ ...blank, date: '2026-11-01' })).toBe(true)
    expect(hasLedgerFilters({ ...blank, rejectReason: 'too_expensive' })).toBe(true)
  })

  it('筛空与真没有给不同的话', () => {
    expect(ledgerEmptyText(true)).toContain('清掉筛选')
    expect(ledgerEmptyText(false)).toContain('还没有任何建议记录')
  })

  it('出口跟着情况走：筛空就地清，真没有去工作台', () => {
    expect(ledgerEmptyAction(true)).toBe('clear')
    expect(ledgerEmptyAction(false)).toBe('workbench')
  })

  it('清空后四类条件都归零，不会再被判成「筛过」', () => {
    const cleared = clearedLedgerFilters()
    expect(cleared).toEqual(blank)
    expect(hasLedgerFilters(cleared)).toBe(false)
    expect(ledgerEmptyAction(hasLedgerFilters(cleared))).toBe('workbench')
  })

  it('每次清空给出的是新对象，不会把上次的筛选原样带回来', () => {
    const a = clearedLedgerFilters()
    a.status = 'rejected'
    const b = clearedLedgerFilters()
    expect(b.status).toBe('')
    expect(a).not.toBe(b)
  })

  it('收起面板时只数额外条件：日期不算，空白标的不算', () => {
    expect(extraFilterCount(blank)).toBe(0)
    expect(extraFilterCount({ ...blank, date: '2026-11-01' })).toBe(0)
    expect(extraFilterCount({ ...blank, symbol: '  ' })).toBe(0)
    expect(extraFilterCount({ ...blank, status: 'rejected' })).toBe(1)
    expect(
      extraFilterCount({ date: '2026-11-01', status: 'rejected', symbol: '600519', rejectReason: 'too_expensive' }),
    ).toBe(3)
  })

  it('面板展开时只说「收起筛选」，收起时把生效条件数写在按钮上', () => {
    expect(moreFiltersToggleLabel(true, 0)).toBe('收起筛选')
    expect(moreFiltersToggleLabel(true, 2)).toBe('收起筛选')
    expect(moreFiltersToggleLabel(false, 0)).toBe('更多筛选')
    expect(moreFiltersToggleLabel(false, 2)).toBe('更多筛选（2）')
  })
})
