import { describe, expect, it } from 'vitest'

import {
  costDragCaveats,
  costDragHeadline,
  costDragHeadlineOrReason,
  costDragPairs,
  estimateLine,
  type CostDragLike,
} from '../cost-drag'

function result(patch: Partial<CostDragLike> = {}): CostDragLike {
  return {
    actual: { return_pct: 8.42, fee: 1240.5, trades: 12 },
    cost_free: { return_pct: 8.71, trades: 12 },
    commission_drag: { return_pct: 0.29, amount: 2900 },
    estimated_only: { stamp_tax: 860.2, slippage: 430.1, total: 1290.3, pct_of_cash: 0.129 },
    trades_differ: false,
    ...patch,
  }
}

describe('佣金吃掉多少：怎么读', () => {
  it('结论说「佣金」，不说「成本」', () => {
    const text = costDragHeadline(result())
    expect(text).toContain('佣金吃掉')
    expect(text).not.toContain('成本吃掉')
  })

  it('百分点与金额都写出来', () => {
    expect(costDragHeadline(result())).toContain('0.29 个百分点')
    expect(costDragHeadline(result())).toContain('2,900')
  })

  it('没有对照时直说，不编 0', () => {
    expect(costDragHeadline({})).toBe('这次没有对照')
    expect(costDragHeadlineOrReason({}, '不计佣金那次仍扣了 3.00 的佣金，对照不成立'))
      .toContain('对照不成立')
  })

  it('估算项单列并标「未进净值」', () => {
    const line = estimateLine(result())
    expect(line).toContain('未进净值')
    expect(line).toContain('印花税')
    expect(line).toContain('滑点')
    expect(line).toContain('占期初')
  })

  it('没有估算项就不出这一行', () => {
    expect(estimateLine({})).toBe('')
  })

  it('笔数不同要提醒；口径边界固定提醒一次', () => {
    expect(costDragCaveats(result())).toEqual(['不计佣金那次不代表能做到的收益：现实里没有零成本。'])
    const withDiff = costDragCaveats(result({ trades_differ: true }))
    expect(withDiff[0]).toContain('整手取整')
    expect(withDiff).toHaveLength(2)
  })

  it('两行收益与佣金合计并列给出', () => {
    const pairs = costDragPairs(result())
    expect(pairs.map((p) => p.label)).toEqual(['实际（含佣金）', '不计佣金', '佣金合计'])
    expect(pairs[2].value).toContain('1,240')
  })
})
