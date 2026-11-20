/**
 * 确认卡五要素（W2-1）单测。
 *
 * 锁的是"缺一不可"这条产品硬规则：任一要素缺字段都不能 ready，
 * 而且要能说清楚缺哪几项；风控会拒的条件单独进 blockers。
 */
import { describe, expect, it } from 'vitest'
import type { LocalAdvice, LocalTrust } from '@/api/modules/local'
import { confirmCardView, type ConfirmCardContext } from '../confirm-card'

function advice(partial: Partial<LocalAdvice> = {}): LocalAdvice {
  return {
    id: 'a1',
    created_at: '2026-11-09T09:31:00',
    trade_date: '2026-11-09',
    symbol: '600519',
    market: 'USHA',
    side: 'buy',
    qty: 100,
    price_ref: 1700,
    stop_loss: 1600,
    position_pct: 20,
    thesis: '均线金叉，且回测近一年胜率 58%',
    confidence: 'high',
    evidence: { quote: { price: 1700, time: '2026-11-09T09:30:00' }, backtest: { samples: 240 } },
    status: 'proposed',
    decided_at: null,
    reject_reason: null,
    order_client_id: null,
    source: 'octop',
    ...partial,
  }
}

function trust(): LocalTrust {
  return {
    current_level: 'L2',
    target_level: 'L3',
    dry_run: true,
    days_elapsed: 3,
    days_needed: 14,
    win_rate: 60,
    win_rate_needed: 55,
    samples: 5,
    samples_needed: 20,
    incidents: 0,
    can_upgrade: false,
    blockers: ['运行时长 3 天，需 ≥ 14 天'],
  }
}

function ctx(partial: Partial<ConfirmCardContext> = {}): ConfirmCardContext {
  return {
    account: {
      source: 'paper',
      cash: 500_000,
      total_value: 500_000,
      holding_qty: 0,
      holding_avg_cost: null,
    },
    trust: trust(),
    limits: {
      max_order_value: 200_000,
      max_qty: 1000,
      daily_cap: 500_000,
      daily_used: 0,
      allowed_symbols: [],
      dry_run: true,
      trader_online: false,
    },
    ...partial,
  }
}

describe('confirmCardView', () => {
  it('五要素齐备时 ready，并给最坏金额与确认后仓位', () => {
    const v = confirmCardView(advice(), ctx())
    expect(v.ready).toBe(true)
    expect(v.missing).toEqual([])
    expect(v.elements.map((e) => e.key)).toEqual(['target', 'size', 'why', 'downside', 'approval'])
    const downside = v.elements.find((e) => e.key === 'downside')!
    // (1700 - 1600) * 100 = 10000
    expect(downside.hint).toContain('1.00 万元')
    const size = v.elements.find((e) => e.key === 'size')!
    expect(size.hint).toContain('占可用资金 34.0%')
    expect(size.hint).toContain('确认后仓位 34.0%')
  })

  it('缺当前价时不 ready，降级为信息不足并点名缺什么', () => {
    const v = confirmCardView(advice({ price_ref: null, evidence: {} }), ctx())
    expect(v.ready).toBe(false)
    expect(v.missing).toContain('当前价')
    expect(v.note).toContain('信息不足，无法确认')
    expect(v.note).toContain('当前价')
  })

  it('买入缺止损位时不 ready（止损位买入必填）', () => {
    const v = confirmCardView(advice({ stop_loss: null }), ctx())
    expect(v.ready).toBe(false)
    expect(v.missing).toContain('止损位（买入必填）')
  })

  it('止损高于现价时不 ready，且不编一个"最坏金额"', () => {
    const v = confirmCardView(advice({ stop_loss: 1750 }), ctx())
    expect(v.ready).toBe(false)
    expect(v.missing.join()).toContain('有效止损位')
    const downside = v.elements.find((e) => e.key === 'downside')!
    expect(downside.value).toContain('无效')
    expect(downside.value).not.toContain('最坏')
    expect(downside.hint).toContain('算不出最坏亏损')
  })

  it('缺证据链时不 ready（理由不能只有一句话）', () => {
    const v = confirmCardView(advice({ evidence: {} }), ctx())
    expect(v.ready).toBe(false)
    expect(v.missing).toContain('证据链')
  })

  it('没有账户信息时不 ready，不用 0 补可用资金', () => {
    const v = confirmCardView(advice(), ctx({ account: null }))
    expect(v.ready).toBe(false)
    expect(v.missing).toContain('账户可用资金')
    const approval = v.elements.find((e) => e.key === 'approval')!
    expect(approval.value).toBe('—')
    expect(approval.hint).toContain('可用资金未知')
  })

  it('缺信任等级与风控配置时不 ready', () => {
    const v = confirmCardView(advice(), ctx({ trust: null, limits: null }))
    expect(v.ready).toBe(false)
    expect(v.missing).toContain('信任等级')
    expect(v.missing).toContain('风控闸门配置')
  })

  it('超单笔上限时进 blockers（即便五要素齐备也不让点确认）', () => {
    const v = confirmCardView(advice(), ctx({
      limits: {
        max_order_value: 100_000,
        max_qty: 1000,
        daily_cap: 500_000,
        daily_used: 0,
        allowed_symbols: [],
        dry_run: true,
        trader_online: false,
      },
    }))
    expect(v.ready).toBe(true)
    expect(v.blockers[0]).toContain('超单笔上限')
  })

  it('非白名单标的进 blockers', () => {
    const v = confirmCardView(advice(), ctx({
      limits: { ...ctx().limits!, allowed_symbols: ['000001'] },
    }))
    expect(v.blockers.join()).toContain('不在风控白名单')
  })

  it('卖出建议没有止损位也可 ready，但要说明止损不适用', () => {
    const v = confirmCardView(advice({ side: 'sell', stop_loss: null }), ctx())
    expect(v.ready).toBe(true)
    const downside = v.elements.find((e) => e.key === 'downside')!
    expect(downside.value).toBe('卖出建议')
    expect(downside.hint).toContain('不适用买入止损位')
  })

  it('dry_run 与通道离线必须写在"谁批准"里', () => {
    const v = confirmCardView(advice(), ctx())
    const approval = v.elements.find((e) => e.key === 'approval')!
    expect(approval.hint).toContain('dry_run')
    expect(approval.hint).toContain('执行通道离线')
  })

  it('风控三个上限都没配时明说没配，不假装已校验', () => {
    const v = confirmCardView(advice(), ctx({
      limits: {
        max_order_value: null,
        max_qty: null,
        daily_cap: null,
        daily_used: 0,
        allowed_symbols: [],
        dry_run: true,
        trader_online: false,
      },
    }))
    const approval = v.elements.find((e) => e.key === 'approval')!
    expect(approval.hint).toContain('风控未配置单笔/日额度/数量上限')
  })
})
