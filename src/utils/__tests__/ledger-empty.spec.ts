import { describe, expect, it } from 'vitest'

import { hasLedgerFilters, ledgerEmptyAction, ledgerEmptyText } from '@/utils/ledger-empty'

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
})
