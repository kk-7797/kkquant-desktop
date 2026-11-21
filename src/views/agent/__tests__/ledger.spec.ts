/**
 * 台账页（W3-1）测试。锁三条：
 * 1. 没有结算结果必须显示「待结算」，不能显示 0.00% 或空白；
 * 2. 筛选条件要真的带到请求里（日期 / 状态 / 标的 / 拒绝原因 + withOutcome）；
 * 3. 下钻打开详情，证据链缺失时明说"未附证据链"，不装作有。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const listLocalAdvice = vi.fn()
const getLocalAdviceDetail = vi.fn()
const getLocalDailyReview = vi.fn()
const getLocalWeeklyReview = vi.fn()

vi.mock('@/api/modules/local', () => ({
  LocalApiError: class LocalApiError extends Error {},
  listLocalAdvice: (...a: unknown[]) => listLocalAdvice(...a),
  getLocalAdviceDetail: (...a: unknown[]) => getLocalAdviceDetail(...a),
  getLocalDailyReview: (...a: unknown[]) => getLocalDailyReview(...a),
  getLocalWeeklyReview: (...a: unknown[]) => getLocalWeeklyReview(...a),
}))

import LedgerView from '@/views/agent/LedgerView.vue'

// LedgerView 在 setup 里取 useUserStore()，必须给一个激活的 Pinia
function mountLedger() {
  return mount(LedgerView, { global: { plugins: [createPinia()] } })
}

function advice(overrides: Record<string, unknown> = {}) {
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
    thesis: '均线金叉，回测样本 240',
    confidence: 'high',
    evidence: { quote: { price: 1700, time: '2026-11-09T09:30:00' } },
    status: 'executed',
    decided_at: '2026-11-09T09:35:00',
    reject_reason: null,
    order_client_id: 'coid-1',
    source: 'octop',
    outcome: null,
    ...overrides,
  }
}

beforeEach(() => {
  vi.clearAllMocks()
  listLocalAdvice.mockResolvedValue({ count: 0, items: [] })
  getLocalDailyReview.mockResolvedValue({
    date: '2026-11-10',
    generated_at: '2026-11-10T15:10:00',
    status: 'ok',
    errors: [],
    headline: '今天 0 条建议：确认 0、拒绝 0、待处理 0',
    counts: { proposed: 0, accepted: 0, rejected: 0, executed: 0, expired: 0, total: 0 },
    settled: 0,
    notes: ['今天没有产生建议。'],
    rows: [],
    schedule: { at: '15:10', mode: 'on_demand', note: '本机按需计算' },
  })
  getLocalWeeklyReview.mockResolvedValue({
    week: { from: '2026-11-09', to: '2026-11-15' },
    generated_at: '2026-11-10T15:10:00',
    status: 'ok',
    errors: [],
    headline: '本周说过 0 条，真下单 0 条',
    said: { total: 0, buy: 0, sell: 0, accepted: 0, rejected: 0, proposed: 0, expired: 0 },
    did: { ordered: 0, executed: 0, accepted_not_ordered: 0 },
    gaps: [],
    rejects: {},
    settled: 0,
    win_rate: null,
    avg_pnl_pct: null,
    notes: [],
    rows: [],
  })
})

describe('Ledger 台账', () => {
  it('缺结算时显示"待结算"，且不出现 0.00%', async () => {
    listLocalAdvice.mockResolvedValue({
      count: 2,
      items: [
        advice({ id: 'a1', outcome: null }),
        advice({
          id: 'a2',
          outcome: {
            advice_id: 'a2', settle_date: '2026-11-16', horizon_days: 5,
            price_at_settle: 1740, pnl_pct: 2.35, hit_stop: false, outcome: 'win',
          },
        }),
      ],
    })

    const wrapper = mountLedger()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('待结算')
    expect(text).toContain('+2.35%')
    expect(text).toContain('对')
    expect(text).not.toContain('0.00%')
    // 汇总：1 条已结算、1 条待结算
    expect(text).toMatch(/已结算\s*1/)
    expect(text).toMatch(/待结算\s*1/)
    wrapper.unmount()
  })

  it('筛选条件带到请求：日期 / 状态 / 标的 / 拒绝原因 + withOutcome', async () => {
    const wrapper = mountLedger()
    await flushPromises()

    expect(listLocalAdvice.mock.calls[0][0]).toEqual({ withOutcome: true })

    // 状态 / 标的 / 拒绝原因是「更多筛选」里的次级条件，先展开
    const moreBtn = wrapper.findAll('button').find((b) => b.text() === '更多筛选')
    expect(moreBtn, '要有「更多筛选」开关').toBeTruthy()
    await moreBtn!.trigger('click')

    await wrapper.find('input.ld-date').setValue('2026-11-09')
    await wrapper.find('input.ld-date').trigger('change')
    await flushPromises()
    expect(listLocalAdvice.mock.calls.at(-1)?.[0]).toMatchObject({ date: '2026-11-09' })

    await wrapper.find('select.ld-status').setValue('rejected')
    await flushPromises()
    expect(listLocalAdvice.mock.calls.at(-1)?.[0]).toMatchObject({
      date: '2026-11-09', status: 'rejected',
    })

    // 拒绝原因只在状态=rejected 时出现，选了要带到请求
    const reason = wrapper.find('select.ld-reason')
    expect(reason.exists()).toBe(true)
    await reason.setValue('too_expensive')
    await flushPromises()
    expect(listLocalAdvice.mock.calls.at(-1)?.[0]).toMatchObject({
      status: 'rejected', reject_reason: 'too_expensive',
    })

    await wrapper.find('input.ld-symbol').setValue('600519')
    await wrapper.find('button.ld-btn').trigger('click')
    await flushPromises()
    expect(listLocalAdvice.mock.calls.at(-1)?.[0]).toMatchObject({ symbol: '600519' })
    wrapper.unmount()
  })

  it('下钻：详情带证据链与结算；证据为空时明说未附', async () => {
    listLocalAdvice.mockResolvedValue({ count: 1, items: [advice({ outcome: null })] })
    getLocalAdviceDetail.mockResolvedValue({
      advice: advice({ evidence: {} }),
      outcome: null,
    })

    const wrapper = mountLedger()
    await flushPromises()

    await wrapper.find('tr.ld-row').trigger('click')
    await flushPromises()

    expect(getLocalAdviceDetail).toHaveBeenCalledWith('a1')
    const text = wrapper.find('.ld-detail').text()
    expect(text).toContain('600519 · 买入 100 股')
    expect(text).toContain('未附证据链')
    expect(text).toContain('待结算：T+5 收盘后才有结果')
    expect(text).toContain('coid-1')
    wrapper.unmount()
  })

  it('引擎离线时显示错误与重试，不显示空表格', async () => {
    listLocalAdvice.mockRejectedValue(new Error('本机量化引擎（quant-desk）未连接'))

    const wrapper = mountLedger()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('读不到台账')
    expect(text).toContain('未连接')
    expect(wrapper.find('table.ld-table').exists()).toBe(false)
    expect(wrapper.find('button.ld-btn-ghost').exists()).toBe(true)
    wrapper.unmount()
  })
})


