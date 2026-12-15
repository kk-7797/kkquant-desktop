/**
 * 前复权对账文案：结论要说清「校验了多少组」，三种不一致分别可读。
 */
import { describe, expect, it } from 'vitest'

import { adjustCaveat, adjustHeadline, adjustStatusLabel, jumpKindLabel, jumpText } from '../adjust-check'
import type { AdjustCheck } from '@/api/modules/data-capability'

const consistent: AdjustCheck = {
  status: 'consistent',
  days: 250,
  checked: 249,
  jumps: [],
  maxDeviationPct: 0.02,
  tolerancePct: 0.5,
  note: ''
}

const differs: AdjustCheck = {
  status: 'differs',
  days: 250,
  checked: 249,
  jumpCount: 3,
  jumps: [
    { date: '2026-06-12', prevDate: '2026-06-11', kind: 'price_only', priceRatio: 1.13, factorRatio: 1, deviationPct: 13 },
    { date: '2026-07-01', prevDate: '2026-06-30', kind: 'factor_only', priceRatio: 1, factorRatio: 1.02, deviationPct: -1.96 },
    { date: '2026-08-05', prevDate: '2026-08-04', kind: 'mismatch', priceRatio: 1.05, factorRatio: 1.118, deviationPct: -6.08 }
  ],
  maxDeviationPct: 13,
  tolerancePct: 0.5,
  note: ''
}

describe('前复权对账文案', () => {
  it('一致时给组数与容差，不夸大成「完全正确」', () => {
    const text = adjustHeadline(consistent, 'USHA600519')
    expect(text).toContain('USHA600519')
    expect(text).toContain('249 组')
    expect(text).toContain('容差 0.5%')
    expect(text).toContain('未发现')
  })

  it('对不上时给处数与最大偏差', () => {
    const text = adjustHeadline(differs, 'USHA600519')
    expect(text).toContain('3 处')
    expect(text).toContain('13%')
  })

  it('数据不够时直接说原因，不报 0 处不一致', () => {
    const text = adjustHeadline(
      { ...consistent, status: 'insufficient', checked: 0, reason: '原始价与前复权价没有足够的同日交集' },
      'USHA600519'
    )
    expect(text).toContain('交集')
    expect(text).not.toContain('未发现')
  })

  it('没有结果时不假装校验过', () => {
    expect(adjustHeadline(null)).toBe('还没校验')
  })

  it('三种不一致各有一句人话', () => {
    expect(jumpKindLabel('price_only')).toContain('因子表没记')
    expect(jumpKindLabel('factor_only')).toContain('没体现')
    expect(jumpKindLabel('mismatch')).toContain('幅度不同')
    expect(adjustStatusLabel('differs')).toBe('对不上')
    expect(adjustStatusLabel('consistent')).toBe('一致')
  })

  it('明细行带日期、原因与带符号偏差', () => {
    expect(jumpText(differs.jumps[1])).toBe(
      '2026-07-01 因子表记了除权，前复权价没体现（-1.96%）'
    )
    expect(jumpText(differs.jumps[0])).toContain('+13%')
  })

  it('口径提示不把「对不上」说成「算错」', () => {
    expect(adjustCaveat()).toContain('不等于算错')
  })
})
