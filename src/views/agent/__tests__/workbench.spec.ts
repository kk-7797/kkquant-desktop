/**
 * 今日工作台「持仓风险」卡片组件测试（W1-4）。
 *
 * 锁两件事：
 * 1. 服务端 `/api/risk/overview` 说「今日盈亏不可用」时，界面必须显示"不可用"
 *    + 原因，**不出现任何金额数字**；
 * 2. 指标接口挂掉时退回前端估算，但 note 必须写明"指标接口不可用"，
 *    不能装作是服务端口径。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const pushMock = vi.fn()
// 会话模式：用带订阅的 setter 对象，赋值时同步到 Vue ref，让 watch(isLive) 能真实触发
const { liveMode } = vi.hoisted(() => {
  let current = false
  const listeners: Array<(v: boolean) => void> = []
  return {
    liveMode: {
      get value() { return current },
      set value(v: boolean) { current = v; listeners.forEach((l) => l(v)) },
      subscribe(fn: (v: boolean) => void) { listeners.push(fn) },
    },
  }
})
// 该套件会经 @/api/base 间接触达 @/router（createRouter 建实例），
// 只 mock useRouter 会让整个文件在收集阶段就报 "No createRouter export"
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ path: '/workbench', query: {} }),
  createRouter: () => ({
    push: vi.fn(),
    beforeEach: vi.fn(),
    afterEach: vi.fn(),
    currentRoute: { value: { path: '/' } },
  }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({}),
}))

vi.mock('element-plus', () => ({ ElMessage: { success: vi.fn(), error: vi.fn() } }))

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ nickname: '测试', username: 't', isPersonalMode: true }),
}))
vi.mock('@/stores/chat', () => ({
  useChatStore: () => ({ setDocked: vi.fn(), injectPrompt: vi.fn() }),
}))
vi.mock('@/stores/trading-mode', async () => {
  const { ref } = await import('vue')
  const live = ref(liveMode.value)
  liveMode.subscribe((v: boolean) => { live.value = v })
  return {
    useTradingModeStore: () => ({
      get isLive() { return live.value },
      get isSim() { return !live.value },
      get mode() { return live.value ? 'LIVE' : 'SIM' },
    }),
  }
})

const listLocalAdvice = vi.fn()
const listLocalStrategies = vi.fn()
const getLocalAdviceStats = vi.fn()
const getLocalTrust = vi.fn()
const getLocalRiskOverview = vi.fn()
const getLocalTraderPosition = vi.fn()
const getLocalPaperSummaryTyped = vi.fn()
const getLocalHealth = vi.fn()
const getLocalChannelAccount = vi.fn()
const decideLocalAdvice = vi.fn()
const reviseLocalAdvice = vi.fn()
const getLocalConfirmState = vi.fn()
const getLocalAdviceReceipt = vi.fn()
const listLocalAlerts = vi.fn()
const ackLocalAlert = vi.fn()
const listLocalRuns = vi.fn()
const listLocalStrategyBacktests = vi.fn()
const listLibraryStrategies = vi.fn()

vi.mock('@/api/modules/local', () => ({
  LocalApiError: class LocalApiError extends Error {},
  listLocalAdvice: (...a: unknown[]) => listLocalAdvice(...a),
  listLocalStrategies: (...a: unknown[]) => listLocalStrategies(...a),
  getLocalAdviceStats: (...a: unknown[]) => getLocalAdviceStats(...a),
  getLocalTrust: (...a: unknown[]) => getLocalTrust(...a),
  getLocalRiskOverview: (...a: unknown[]) => getLocalRiskOverview(...a),
  getLocalTraderPosition: (...a: unknown[]) => getLocalTraderPosition(...a),
  getLocalPaperSummaryTyped: (...a: unknown[]) => getLocalPaperSummaryTyped(...a),
  getLocalHealth: (...a: unknown[]) => getLocalHealth(...a),
  getLocalChannelAccount: (...a: unknown[]) => getLocalChannelAccount(...a),
  decideLocalAdvice: (...a: unknown[]) => decideLocalAdvice(...a),
  reviseLocalAdvice: (...a: unknown[]) => reviseLocalAdvice(...a),
  getLocalConfirmState: (...a: unknown[]) => getLocalConfirmState(...a),
  getLocalAdviceReceipt: (...a: unknown[]) => getLocalAdviceReceipt(...a),
  listLocalAlerts: (...a: unknown[]) => listLocalAlerts(...a),
  ackLocalAlert: (...a: unknown[]) => ackLocalAlert(...a),
  listLocalRuns: (...a: unknown[]) => listLocalRuns(...a),
  listLocalStrategyBacktests: (...a: unknown[]) => listLocalStrategyBacktests(...a),
  // 本机脉搏面板（Workbench 本地分支）在单机模式下会读这两个本机接口
  getLocalPulseEquityCurve: () =>
    Promise.resolve({ hasData: false, points: [], metrics: {} }),
  getLocalPulseOrderDist: () =>
    Promise.resolve({ days: 1, total: 0, bySymbol: [] }),
}))

vi.mock('@/api/modules/strategy-library', () => ({
  listLibraryStrategies: (...a: unknown[]) => listLibraryStrategies(...a),
}))

import Workbench from '@/views/agent/Workbench.vue'
import ConfirmPinDialog from '@/views/agent/components/ConfirmPinDialog.vue'

const stubs = {
  'el-icon': { template: '<span><slot /></span>' },
  'el-button': { template: '<button><slot /></button>' },
  'el-alert': {
    props: ['title', 'description'],
    template: '<div class="stub-alert">{{ title }} {{ description }}</div>',
  },
}

function overview(overrides: Record<string, unknown> = {}) {  return {
    as_of: '2026-11-09T22:44:50',
    source: 'paper',
    position_count: 2,
    concentration: {
      max_symbol: '600519',
      max_weight_pct: 93.15,
      basis: 'cost',
      basis_note: '缺少部分现价，按成本价占比计算（非实时市值）',
      top: [],
    },
    today_pnl: {
      value: null,
      pct: null,
      covered: 0,
      total: 2,
      reason: '行情不可用，无法计算今日盈亏（KKTrade 不可达）',
    },
    daily_quota: {
      dry_run: true,
      cap: null,
      used: 0,
      remaining: null,
      used_pct: null,
      orders: 0,
      note: '未配置日内上限（QD_RISK_DAILY_CAP 为空）',
    },
    quotes: { online: false, error: 'KKTrade 不可达' },
    ...overrides,
  }
}

function fullAdvice() {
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
    evidence: { quote: { price: 1700, time: '2026-11-09T09:30:00' }, backtest: { samples: 240 } },
    status: 'proposed',
    decided_at: null,
    reject_reason: null,
    order_client_id: null,
    source: 'octop',
  }
}

/** 按可见文字找按钮（el-button 在本测试里被 stub 成原生 button） */
function button(wrapper: ReturnType<typeof mount>, label: string) {
  const hit = wrapper.findAll('button').find((b) => b.text().trim() === label)
  if (!hit) throw new Error(`找不到按钮：${label}`)
  return hit
}

beforeEach(() => {
  vi.clearAllMocks()
  liveMode.value = false
  pushMock.mockReturnValue(Promise.resolve())
  getLocalHealth.mockResolvedValue({
    ok: true,
    market: { online: false, error: 'KKTrade 不可达' },
    trader: { online: false, sessions: [] },
    risk: {
      dry_run: true,
      allowed_symbols: [],
      max_order_value: 200_000,
      max_qty: 1000,
      daily_cap: null,
      used_value: 0,
      orders: 0,
    },
  })
  getLocalPaperSummaryTyped.mockResolvedValue({
    initial_cash: 1_000_000,
    cash: 1_000_000,
    positions: {},
    trades: 0,
    trading_days: 0,
    started_at: '2026-11-09T09:00:00',
  })
  listLocalAdvice.mockResolvedValue({ count: 0, items: [] })
  listLocalStrategies.mockResolvedValue({ count: 0, items: [] })
  listLibraryStrategies.mockResolvedValue({ items: [], localCount: 0, sharedCount: 0, errors: [] })
  listLocalAlerts.mockResolvedValue({ count: 0, items: [] })
  ackLocalAlert.mockResolvedValue({ acked: true })
  listLocalRuns.mockResolvedValue({ count: 0, items: [] })
  listLocalStrategyBacktests.mockResolvedValue({ count: 0, items: [] })
  getLocalChannelAccount.mockResolvedValue({
    ok: true,
    channel: 'kktrade',
    account: { loggedIn: true, totalAsset: 1_000_000, availableAmount: 1_000_000, positions: [] },
  })
  getLocalAdviceStats.mockResolvedValue({
    period: 'week', total: 0, accepted: 0, rejected: 0, executed: 0,
    expired: 0, settled: 0, win_rate: 0, avg_pnl_pct: 0, accept_rate: 0,
  })
  getLocalTrust.mockResolvedValue({
    current_level: 'L2', target_level: 'L3', dry_run: true, days_elapsed: 0,
    days_needed: 14, win_rate: 0, win_rate_needed: 55, samples: 0,
    samples_needed: 20, incidents: 0, can_upgrade: false,
    blockers: ['运行时长 0 天，需 ≥ 14 天'],
  })
})

describe('Workbench 持仓风险', () => {
  it('切到实盘后 hero 与持仓卡换成券商快照口径', async () => {
    liveMode.value = true
    getLocalChannelAccount.mockResolvedValue({
      ok: true,
      channel: 'kktrade',
      account: {
        loggedIn: true,
        totalAsset: 1_006_240,
        availableAmount: 802_140,
        marketValue: 204_100,
        dayProfit: 3_860,
        positions: [{ symbol: '600519', qty: 40, avgCost: 1_742 }],
      },
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const text = wrapper.text()

    expect(getLocalChannelAccount).toHaveBeenCalledWith('kktrade')
    expect(text).toContain('实盘')
    expect(text).toContain('¥ 1,006,240.00')
    expect(text).toContain('600519')
    // 实盘下不再出现「模拟盘当前空仓」这种明显错口径的文案
    expect(text).not.toContain('模拟盘当前空仓')
    wrapper.unmount()
  })

  it('实盘跑在 guling 通道时，账户快照读的是 guling 而不是写死 kktrade', async () => {
    liveMode.value = true
    listLocalRuns.mockResolvedValue({
      count: 1,
      items: [{ id: 'run-guling', mode: 'live', status: 'running', channel: 'guling' }],
    })
    getLocalChannelAccount.mockResolvedValue({
      ok: true,
      channel: 'guling',
      account: {
        loggedIn: true,
        availableAmount: 1_000_000,
        positions: [{ symbol: '600519', quantity: 100, avg_cost: 1_700 }],
      },
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const text = wrapper.text()

    expect(getLocalChannelAccount).toHaveBeenCalledWith('guling')
    expect(text).toContain('guling-trader')
    expect(text).toContain('600519')
    wrapper.unmount()
  })

  it('今日盈亏不可用时显示"不可用"与原因，且不出现金额数字', async () => {
    getLocalRiskOverview.mockResolvedValue(overview())

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('不可用')
    expect(text).toContain('行情不可用，无法计算今日盈亏')
    expect(text).toContain('93.2%')
    expect(text).toContain('成本价')
    expect(text).not.toMatch(/[+-]\d[\d,]*\.\d{2}\s*元/)
    wrapper.unmount()
  })

  it('风险卡收益色按 A 股口径：亏损 tone-down（绿），盈利 tone-up（红），不落成 danger', async () => {
    getLocalRiskOverview.mockResolvedValue(overview({
      today_pnl: { value: -460, pct: -0.54, covered: 1, total: 1, reason: null },
    }))
    const loss = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const lossMetric = loss
      .findAll('.wb-metric')
      .find((m) => m.text().includes('今日盈亏'))!
    const lossValue = lossMetric.find('.wb-metric-value')
    expect(lossValue.text()).toContain('-460.00')
    expect(lossValue.classes()).toContain('tone-down')
    expect(lossValue.classes()).not.toContain('tone-error')
    loss.unmount()

    getLocalRiskOverview.mockResolvedValue(overview({
      today_pnl: { value: 460, pct: 0.54, covered: 1, total: 1, reason: null },
    }))
    const gain = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const gainValue = gain
      .findAll('.wb-metric')
      .find((m) => m.text().includes('今日盈亏'))!
      .find('.wb-metric-value')
    expect(gainValue.classes()).toContain('tone-up')
    gain.unmount()
  })

  it('今日盈亏剔除了停牌/陈旧报价时，首屏必须说清剔了几只', async () => {
    getLocalRiskOverview.mockResolvedValue(overview({
      today_pnl: {
        value: 460,
        pct: 0.54,
        covered: 2,
        total: 3,
        excluded_stale: 1,
        reason: '按 2/3 只有现价与昨收的持仓计算；1 只停牌/报价陈旧已排除',
      },
    }))
    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('2/3')
    expect(text).toContain('已排除')
    wrapper.unmount()
  })

  it('指标接口不可用时退回估算，并写明接口不可用', async () => {
    getLocalRiskOverview.mockRejectedValue(new Error('本机量化引擎（quant-desk）未连接'))
    getLocalTraderPosition.mockRejectedValue(new Error('没有在线的 guling-trader 受控端'))
    getLocalPaperSummaryTyped.mockResolvedValue({
      initial_cash: 1_000_000,
      cash: 880_000,
      positions: { '600519': { qty: 100, avg_cost: 1700, available: 100 } },
      trades: 1,
      trading_days: 1,
      started_at: '2026-11-09T09:00:00',
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('指标接口不可用')
    expect(text).toContain('前端估算')
    // 退回路径也保持口径：模拟盘按成本价
    expect(text).toContain('成本价')
    wrapper.unmount()
  })

  it('五要素缺字段时降级为"信息不足，无法确认"，并点名缺什么', async () => {
    listLocalAdvice.mockResolvedValue({
      count: 1,
      items: [{
        id: 'a1',
        created_at: '2026-11-09T09:31:00',
        trade_date: '2026-11-09',
        symbol: '600519',
        market: 'USHA',
        side: 'buy',
        qty: 100,
        price_ref: null,
        stop_loss: null,
        position_pct: null,
        thesis: '',
        confidence: 'medium',
        evidence: {},
        status: 'proposed',
        decided_at: null,
        order_client_id: null,
        source: 'octop',
      }],
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('信息不足，无法确认')
    expect(text).toContain('当前价')
    expect(text).toContain('止损位（买入必填）')
    expect(text).toContain('证据链')
    // 算不出的东西要明说算不出，而不是给一个仓位数字
    expect(text).toContain('算不出占比与确认后仓位')
    expect(text).toContain('信息不足，无法确认：缺 当前价、理由、证据链、止损位（买入必填）')
    wrapper.unmount()
  })

  it('拒绝必须先选原因，三种原因各带原因码', async () => {
    listLocalAdvice.mockResolvedValue({ count: 1, items: [fullAdvice()] })
    decideLocalAdvice.mockResolvedValue({ ...fullAdvice(), status: 'rejected' })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    // 原因行默认收起；点"拒绝"才展开
    expect(wrapper.text()).not.toContain('拒绝原因')
    await button(wrapper, '拒绝').trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('拒绝原因')
    expect(wrapper.text()).toContain('太贵')
    expect(wrapper.text()).toContain('不同意逻辑')
    expect(wrapper.text()).toContain('已自己买')

    await button(wrapper, '太贵').trigger('click')
    await flushPromises()
    expect(decideLocalAdvice).toHaveBeenCalledWith('a1', 'reject', 'too_expensive')
    wrapper.unmount()
  })

  it('改量先过 PIN 弹层，再带 nonce+pin 调 revise，且不改本地 advice', async () => {
    listLocalAdvice.mockResolvedValue({ count: 1, items: [fullAdvice()] })
    reviseLocalAdvice.mockResolvedValue({ ...fullAdvice(), id: 'a1-new', qty: 200 })
    getLocalConfirmState.mockResolvedValue({ pin_set: true, nonce_ttl_secs: 60 })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    await button(wrapper, '改量').trigger('click')
    await flushPromises()
    const input = wrapper.find('input.wb-inline-input')
    expect(input.exists()).toBe(true)
    expect((input.element as HTMLInputElement).value).toBe('100')

    await input.setValue('200')
    await button(wrapper, '提交改量').trigger('click')
    await flushPromises()

    // 改量不再直连接口：先弹出 PIN 确认
    expect(reviseLocalAdvice).not.toHaveBeenCalled()
    expect(getLocalConfirmState).toHaveBeenCalled()

    const dialog = wrapper.findComponent(ConfirmPinDialog)
    dialog.vm.$emit('submit', { nonce: 'n-1', pin: '246810' })
    await flushPromises()
    expect(reviseLocalAdvice).toHaveBeenCalledWith('a1', 200, 1600, {
      nonce: 'n-1',
      pin: '246810',
    })
    wrapper.unmount()
  })

  it('确认不直连接口：先弹 PIN 弹层，提交后才带 nonce+pin 调 decide', async () => {
    listLocalAdvice.mockResolvedValue({ count: 1, items: [fullAdvice()] })
    decideLocalAdvice.mockResolvedValue({ ...fullAdvice(), status: 'accepted' })
    getLocalConfirmState.mockResolvedValue({ pin_set: true, nonce_ttl_secs: 60 })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    await button(wrapper, '确认').trigger('click')
    await flushPromises()

    expect(decideLocalAdvice).not.toHaveBeenCalled()
    const dialog = wrapper.findComponent(ConfirmPinDialog)
    expect(dialog.exists()).toBe(true)
    expect(dialog.props('mode')).toBe('verify')

    dialog.vm.$emit('submit', { nonce: 'n-2', pin: '246810' })
    await flushPromises()
    expect(decideLocalAdvice).toHaveBeenCalledWith('a1', 'accept', undefined, {
      nonce: 'n-2',
      pin: '246810',
    })
    wrapper.unmount()
  })

  it('尚未设置 PIN 时弹层进入设置模式', async () => {
    listLocalAdvice.mockResolvedValue({ count: 1, items: [fullAdvice()] })
    getLocalConfirmState.mockResolvedValue({ pin_set: false, nonce_ttl_secs: 60 })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    await button(wrapper, '确认').trigger('click')
    await flushPromises()

    expect(wrapper.findComponent(ConfirmPinDialog).props('mode')).toBe('setup')
    expect(decideLocalAdvice).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('确认成功后拉回执：结果不明时只给"查询委托"，不给重新下单（W2-4）', async () => {
    listLocalAdvice.mockResolvedValue({ count: 1, items: [fullAdvice()] })
    decideLocalAdvice.mockResolvedValue({ ...fullAdvice(), status: 'accepted' })
    getLocalConfirmState.mockResolvedValue({ pin_set: true, nonce_ttl_secs: 60 })
    getLocalAdviceReceipt.mockResolvedValue({
      advice_id: 'a1',
      symbol: '600519',
      side: 'buy',
      qty: 100,
      client_order_id: 'coid-1',
      state: 'submitted_unconfirmed',
      state_text: '结果不明：可能已成交，也可能没送到',
      order: null,
      position: null,
      review: null,
      actions: [{ key: 'query_order', label: '查询委托' }],
      can_place_again: false,
      notes: ['这一笔可能已成交，先查询委托；换新单号重发会造成重复下单'],
      as_of: '2026-11-10T10:00:00',
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    await button(wrapper, '确认').trigger('click')
    await flushPromises()
    wrapper.findComponent(ConfirmPinDialog).vm.$emit('submit', { nonce: 'n-3', pin: '246810' })
    await flushPromises()

    expect(getLocalAdviceReceipt).toHaveBeenCalledWith('a1')
    const text = wrapper.text()
    expect(text).toContain('结果不明')
    expect(text).toContain('查询委托')
    expect(text).not.toContain('重新下单')
    wrapper.unmount()
  })

  it('拒绝记录按原因筛出（W2-2 台账可筛）', async () => {
    const today = '2026-11-09T10:05:00'
    listLocalAdvice.mockImplementation((params: { reject_reason?: string }) => {
      const all = [
        { ...fullAdvice(), id: 'r1', status: 'rejected', reject_reason: 'too_expensive', decided_at: today },
        { ...fullAdvice(), id: 'r2', status: 'rejected', reject_reason: 'disagree_logic', decided_at: today },
      ]
      const items = params.reject_reason
        ? all.filter((a) => a.reject_reason === params.reject_reason)
        : all
      return Promise.resolve({ count: items.length, items })
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    const rows = () => wrapper.find('.wb-rejected-list').text()
    expect(rows()).toContain('太贵')
    expect(rows()).toContain('不同意逻辑')
    expect(rows()).toContain('10:05')

    const chip = wrapper.findAll('button.wb-chip').find((b) => b.text().trim() === '太贵')!
    await chip.trigger('click')
    await flushPromises()

    const lastCall = listLocalAdvice.mock.calls.at(-1)?.[0] as { reject_reason?: string }
    expect(lastCall.reject_reason).toBe('too_expensive')
    expect(rows()).toContain('太贵')
    expect(rows()).not.toContain('不同意逻辑')
    wrapper.unmount()
  })
})

describe('Workbench 模拟/实盘互斥视图', () => {
  it('实盘视图不请求模拟数据，也不显示模拟建议和回测收益', async () => {
    liveMode.value = true
    getLocalChannelAccount.mockResolvedValue({
      ok: true,
      channel: 'kktrade',
      account: {
        loggedIn: true,
        totalAsset: 268_410,
        availableAmount: 96_820,
        marketValue: 171_590,
        dayProfit: -1_024,
        positions: [{ symbol: '600519', qty: 20, avgCost: 1_700 }],
      },
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const text = wrapper.text()

    expect(text).toContain('实盘视图')
    expect(text).toContain('¥ 268,410.00')
    expect(text).toContain('600519')
    expect(text).not.toContain('模拟盘当前空仓')
    expect(text).not.toContain('待你处理')
    // 实盘有"实时净值曲线"（按成交聚合的真实口径），要挡的是 demo 的「回测净值曲线 + 回测收益」
    expect(text).toContain('实时净值曲线')
    expect(text).not.toContain('回测概览')
    expect(text).not.toContain('去回测页看明细')
    expect(text).not.toContain('最近回测')
    expect(text).not.toContain('信任 L2')
    expect(wrapper.findAll('button').some((b) => b.text().trim() === '确认')).toBe(false)

    expect(getLocalChannelAccount).toHaveBeenCalledWith('kktrade')
    expect(text).not.toContain('策略库')
    expect(listLocalAdvice).not.toHaveBeenCalled()
    expect(getLocalAdviceStats).not.toHaveBeenCalled()
    // getLocalTrust 由全局引擎单例自行刷新，这里只断言工作台自己的模拟数据入口没被调
    expect(getLocalPaperSummaryTyped).not.toHaveBeenCalled()
    expect(listLocalStrategyBacktests).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('模拟视图不读取券商账户，也不渲染实盘操作入口', async () => {
    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const text = wrapper.text()

    expect(text).toContain('当前只展示模拟盘数据')
    expect(text).toContain('模拟盘当前空仓')
    expect(text).not.toContain('实盘视图')
    expect(text).not.toContain('券商持仓')
    expect(text).not.toContain('实盘操作入口')
    expect(getLocalChannelAccount).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('模拟资金概览直接给出余额、持仓市值与今日浮动，且不再展示回测数据', async () => {
    getLocalRiskOverview.mockResolvedValue(overview({
      position_count: 1,
      paper_account: {
        cash: 880_000,
        initial_cash: 1_000_000,
        position_cost: 170_000,
        market_value: 175_000,
        total_asset: 1_055_000,
        total_pnl: 55_000,
        today_pnl: 1_000,
        today_pnl_pct: 0.57,
        quote_complete: true,
        position_count: 1,
      },
    }))
    getLocalPaperSummaryTyped.mockResolvedValue({
      initial_cash: 1_000_000,
      cash: 880_000,
      positions: { '600519': { qty: 100, avg_cost: 1_700 } },
      trades: 1,
      trading_days: 1,
      started_at: '2026-11-09T09:00:00',
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    const values = wrapper.findAll('.wb-account .wb-metric-value').map((v) => v.text())
    expect(values).toEqual([
      '¥ 1,055,000.00',
      '¥ 880,000.00',
      '¥ 175,000.00',
      '¥ 1,000.00',
      '¥ 55,000.00',
      '1',
    ])
    // hero 与资金概览必须同一个总资产口径，不能一个市值、一个成本价
    expect(wrapper.find('.wb-hero-kpi').text()).toBe('¥ 1,055,000.00')
    expect(wrapper.find('.wb-account .wb-metric-value.up').text()).toBe('¥ 1,000.00')
    expect(wrapper.text()).not.toContain('回测概览')
    expect(wrapper.text()).not.toContain('最近回测')
    expect(wrapper.text()).not.toContain('去回测页看明细')
    wrapper.unmount()
  })

  it('模拟持仓缺现价时 hero 与资金概览一起显示「—」，不回退成本价', async () => {
    getLocalRiskOverview.mockResolvedValue(overview({
      paper_account: {
        cash: 880_000,
        initial_cash: 1_000_000,
        position_cost: 170_000,
        market_value: null,
        total_asset: null,
        total_pnl: null,
        today_pnl: null,
        today_pnl_pct: null,
        quote_complete: false,
        position_count: 1,
      },
    }))
    getLocalPaperSummaryTyped.mockResolvedValue({
      initial_cash: 1_000_000,
      cash: 880_000,
      positions: { '600519': { qty: 100, avg_cost: 1_700 } },
      trades: 1,
      trading_days: 1,
      started_at: '2026-11-09T09:00:00',
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    expect(wrapper.find('.wb-hero-kpi').text()).toBe('—')
    expect(wrapper.findAll('.wb-account .wb-metric-value')[0].text()).toBe('—')
    expect(wrapper.text()).toContain('持仓市值不可用，总资产暂不可计算')
    wrapper.unmount()
  })

  it('行情缺现价后自动重试，恢复后补上总资产', async () => {
    vi.useFakeTimers()
    try {
      getLocalRiskOverview
        .mockResolvedValueOnce(overview({
          paper_account: {
            cash: 880_000,
            initial_cash: 1_000_000,
            position_cost: 170_000,
            market_value: null,
            total_asset: null,
            total_pnl: null,
            today_pnl: null,
            today_pnl_pct: null,
            quote_complete: false,
            position_count: 1,
          },
        }))
        .mockResolvedValueOnce(overview({
          paper_account: {
            cash: 880_000,
            initial_cash: 1_000_000,
            position_cost: 170_000,
            market_value: 175_000,
            total_asset: 1_055_000,
            total_pnl: 55_000,
            today_pnl: 1_000,
            today_pnl_pct: 0.57,
            quote_complete: true,
            position_count: 1,
          },
        }))
      getLocalPaperSummaryTyped.mockResolvedValue({
        initial_cash: 1_000_000,
        cash: 880_000,
        positions: { '600519': { qty: 100, avg_cost: 1_700 } },
        trades: 1,
        trading_days: 1,
        started_at: '2026-11-09T09:00:00',
      })

      const wrapper = mount(Workbench, { global: { stubs } })
      await flushPromises()
      expect(wrapper.find('.wb-hero-kpi').text()).toBe('—')
      expect(wrapper.text()).toContain('行情恢复中，正在自动重试')

      await vi.advanceTimersByTimeAsync(10_000)
      await flushPromises()

      expect(wrapper.find('.wb-hero-kpi').text()).toBe('¥ 1,055,000.00')
      expect(wrapper.text()).not.toContain('行情恢复中')
      wrapper.unmount()
    } finally {
      vi.useRealTimers()
    }
  })

  it('实盘风险遇到服务端回退到模拟口径时显示不可用，不显示模拟数字', async () => {
    liveMode.value = true
    getLocalRiskOverview.mockResolvedValue(overview())

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const text = wrapper.text()

    expect(text).toContain('券商快照不可用')
    expect(text).not.toContain('93.2%')
    expect(text).not.toContain('模拟盘持仓')
    wrapper.unmount()
  })

  it('实盘视图即使模拟建议读到了也不渲染', async () => {
    liveMode.value = true
    listLocalAdvice.mockResolvedValue({ count: 1, items: [fullAdvice()] })
    getLocalTrust.mockResolvedValue({
      current_level: 'L2', target_level: 'L3', dry_run: true, days_elapsed: 0,
      days_needed: 14, win_rate: 0, win_rate_needed: 55, samples: 0,
      samples_needed: 20, incidents: 0, can_upgrade: false, blockers: [],
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const text = wrapper.text()

    expect(text).toContain('实盘视图')
    expect(text).not.toContain('待你处理')
    expect(text).not.toContain('最近复盘')
    expect(text).not.toContain('信任 L2')
    expect(wrapper.findAll('button').some((b) => b.text().trim() === '确认')).toBe(false)
    wrapper.unmount()
  })

  it('切模式后旧模拟请求才返回，慢响应不把模拟建议串进实盘视图', async () => {
    // 模拟态首个 listLocalAdvice 挂起，模拟"慢响应"
    let resolveAdvice!: (v: unknown) => void
    const slowAdvice = new Promise((res) => { resolveAdvice = res })
    listLocalAdvice.mockImplementation(() => slowAdvice as never)

    getLocalChannelAccount.mockResolvedValue({
      ok: true,
      channel: 'kktrade',
      account: { loggedIn: true, totalAsset: 100, availableAmount: 100, marketValue: 0, positions: [] },
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises() // 首轮 loadSimData 卡在 slowAdvice

    // 尚未 resolve 就切到实盘：watch 触发新一轮 load（generation 自增）
    liveMode.value = true
    await flushPromises()

    // 旧请求此时才返回一条模拟建议，过期代次必须丢弃
    resolveAdvice({ count: 1, items: [fullAdvice()] })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('实盘视图')
    expect(text).not.toContain('待你处理')
    expect(text).not.toContain('全平') // 模拟建议卡没有串进来
    wrapper.unmount()
  })
})

describe('B3-4-2 加载分支安全网', () => {
  it('策略库某一库失败时，错误文案与本机/共享计数如实展示，不整体崩空', async () => {
    listLibraryStrategies.mockResolvedValue({
      items: [
        { key: 'local:s1', name: '双均线', status: 'draft', version: 1, origin: 'local' },
      ],
      localCount: 1,
      sharedCount: 0,
      errors: ['共享库读取失败：MCP 超时'],
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()
    const text = wrapper.text()

    expect(text).toContain('本机 1')
    expect(text).toContain('共享库读取失败：MCP 超时')
    wrapper.unmount()
  })

  it('建议统计接口失败时，复盘卡落到错误态，不崩也不显示旧数字', async () => {
    getLocalAdviceStats.mockRejectedValue(new Error('统计接口不可用'))

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('统计接口不可用')
    wrapper.unmount()
  })

  it('待办建议接口失败时，建议卡落到 todoError 错误态并展示原因，不崩', async () => {
    listLocalAdvice.mockRejectedValue(new Error('待办建议接口不可用'))

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('待办建议接口不可用')
    wrapper.unmount()
  })

  it('P0 横幅点「确认」按单条归档调用 ack 接口', async () => {
    listLocalAlerts.mockResolvedValue({
      count: 1,
      items: [{
        id: 'al1',
        rule_id: 'r1',
        symbol: '600519',
        level: 'P0',
        message: '行情网关离线',
        triggered_at: '2026-11-09T09:00:00',
        trigger_value: '',
        delivered_channels: '',
        ack_at: null,
        repeat_count: 1,
      }],
    })

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    expect(wrapper.text()).toContain('行情网关离线')
    await button(wrapper, '确认').trigger('click')
    await flushPromises()
    expect(ackLocalAlert).toHaveBeenCalledWith('al1')
    wrapper.unmount()
  })

  it('健康接口拒绝时，行情口径落「不可用」，不显示 kkdate 在线', async () => {
    getLocalHealth.mockRejectedValue(new Error('本机引擎未响应'))

    const wrapper = mount(Workbench, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).not.toContain('kkdate 在线')
    expect(text).toContain('不可用')
    wrapper.unmount()
  })
})
