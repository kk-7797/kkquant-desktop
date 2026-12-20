import { describe, expect, it } from 'vitest'
import { accountOverviewOf, type AccountOverviewInput } from '../workbench-overview'

function input(overrides: Partial<AccountOverviewInput> = {}): AccountOverviewInput {
  return {
    isLive: false,
    liveAccount: null,
    liveLoading: false,
    liveError: '',
    liveSnapshotTime: '14:30',
    livePositionsCount: 0,
    heroEquity: null,
    paperSummary: null,
    riskOverviewRaw: null,
    riskFallbackReason: '',
    paperPositionCount: 0,
    ...overrides,
  }
}

describe('accountOverviewOf 首屏资金概览口径', () => {
  it('实盘只读券商快照：缺字段显示不可用，不拿 0 补位', () => {
    const view = accountOverviewOf(input({
      isLive: true,
      liveAccount: {
        ok: true,
        channel: 'fqgate',
        account: {
          totalAsset: 123456.78,
          availableAmount: null,
          marketValue: null,
          dayProfit: null,
          totalProfit: -200,
          positions: [],
          partial: true,
          missingFields: ['availableAmount', 'marketValue'],
          observedAtUtc: '2026-12-20T06:30:00Z',
        },
      } as never,
    }))
    expect(view.totalAsset).toBe(123456.78)
    expect(view.totalAsset).not.toBe(0)
    expect(view.todayText).toBe('不可用')
    expect(view.todayPnl).toBeNull()
    expect(view.totalPnlText).toBe('¥ -200.00')
    expect(view.note).toContain('券商只读快照')
    expect(view.note).toContain('快照字段不完整')
  })

  it('实盘读取中/失败：note 显式说明原因，不做数字推算', () => {
    const loading = accountOverviewOf(input({ isLive: true, liveLoading: true }))
    expect(loading.note).toContain('券商账户读取中')
    expect(loading.totalAsset).toBeNull()
    expect(loading.positionCount).toBeNull()

    const failed = accountOverviewOf(input({ isLive: true, liveError: '通道未登录' }))
    expect(failed.note).toContain('通道未登录')
    expect(failed.note).not.toContain('券商只读快照')
  })

  it('模拟盘缺现价：市值/总资产显示不可用，不按成本冒充；旧引擎无 paper_account 退回 hero 成本口径', () => {
    const incomplete = accountOverviewOf(input({
      paperSummary: {
        initial_cash: 100000,
        cash: 50000,
        positions: {},
        trading_days: 3,
      } as never,
      riskOverviewRaw: {
        paper_account: {
          initial_cash: 100000,
          cash: 50000,
          total_asset: null,
          market_value: null,
          today_pnl: null,
          total_pnl: null,
          quote_complete: false,
          position_count: 2,
          today_pnl_pct: null,
        },
        today_pnl: { value: null, pct: null, covered: 0, total: 2, reason: '行情不可用' },
      } as never,
      paperPositionCount: 2,
    }))
    expect(incomplete.totalAsset).toBeNull()
    expect(incomplete.marketValueText).toBe('不可用')
    expect(incomplete.note).toContain('部分持仓缺现价')
    expect(incomplete.note).toContain('不按成本价冒充')

    const legacy = accountOverviewOf(input({
      paperSummary: { initial_cash: 100000, cash: 80000, positions: {}, trading_days: 1 } as never,
      heroEquity: 95000,
      paperPositionCount: 1,
    }))
    expect(legacy.totalAsset).toBe(95000)
    expect(legacy.totalPnl).toBe(-5000)
    expect(legacy.note).toContain('持仓市值暂不可用')
  })
})