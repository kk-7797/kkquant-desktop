/**
 * 在线工作台首屏（OnlineWorkbench）测试。
 *
 * 锁这次样式重做的三条口径：
 * 1. 没有资金账户时不能摆一个 0.00，要显示"—"并给出去建账的引导；
 * 2. 删掉与右侧统计重复的"X 个账户 · Y 个运行中实例 · Z 个策略"；
 * 3. 三个统计块各自的零值弱化（"—" + 小字），有数据时按真实口径显示。
 */
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ path: '/workbench', query: {} }),
  // 依赖链会经 api/base 触发 @/router 的 createRouter()
  createRouter: () => ({
    push: pushMock,
    beforeEach: vi.fn(),
    afterEach: vi.fn(),
    currentRoute: { value: { path: '/' } },
  }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({}),
}))

const acctList = vi.fn()
const getInstanceList = vi.fn()
const getStrategyList = vi.fn()
const getDashboard = vi.fn()
const listInstances = vi.fn()
const getTape = vi.fn()

vi.mock('@/api/modules/quantAccount', () => ({
  quantAccountApi: { list: (...a: unknown[]) => acctList(...a) },
}))
vi.mock('@/api/modules/quant', () => ({
  getDashboard: (...a: unknown[]) => getDashboard(...a),
  getInstanceList: (...a: unknown[]) => getInstanceList(...a),
  getStrategyList: (...a: unknown[]) => getStrategyList(...a),
}))
vi.mock('@/api/modules/quant-sim-trading', () => ({
  listInstances: (...a: unknown[]) => listInstances(...a),
}))
vi.mock('@/api/modules/workbench', () => ({
  getTape: (...a: unknown[]) => getTape(...a),
}))

import OnlineWorkbench from '@/views/agent/components/OnlineWorkbench.vue'

function mountPage() {
  return mount(OnlineWorkbench, {
    global: { plugins: [ElementPlus], stubs: { LivePulsePanel: true } },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  acctList.mockResolvedValue({ records: [] })
  getInstanceList.mockResolvedValue({ data: { records: [] } })
  getStrategyList.mockResolvedValue({ data: { data: { records: [] } } })
  getDashboard.mockResolvedValue({ data: { data: { accountCount: 0 } } })
  listInstances.mockResolvedValue({ data: { records: [] } })
  getTape.mockResolvedValue({ items: [] })
})

describe('在线工作台 · 首屏', () => {
  it('无账户时不显示 0.00，改为弱化占位 + 引导建账', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const equity = wrapper.find('.ow-equity-value')
    expect(equity.text()).toBe('—')
    expect(equity.classes()).toContain('is-empty')
    expect(wrapper.find('.ow-equity-sub').text()).toContain('还没有资金账户')
    expect(wrapper.text()).not.toContain('0.00')
    wrapper.unmount()
  })

  it('不再输出与统计块重复的那句汇总', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const text = wrapper.text()
    expect(text).not.toContain('个账户 ·')
    expect(text).not.toContain('个运行中实例 ·')
    wrapper.unmount()
  })

  it('三个统计块零值弱化，并给出可读的空态小字', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const values = wrapper.findAll('.ow-stat b').map((b) => b.text())
    expect(values).toEqual(['—', '—', '—'])
    for (const b of wrapper.findAll('.ow-stat b')) expect(b.classes()).toContain('is-zero')

    const notes = wrapper.findAll('.ow-stat em').map((e) => e.text())
    expect(notes).toEqual(['当前没有运行', '还没有策略', '暂无委托'])
    wrapper.unmount()
  })

  it('有数据时按真实口径显示，运行中拆分实盘/模拟', async () => {
    acctList.mockResolvedValue({
      records: [
        { id: 1, accountName: '主账户', accountType: 'LIVE', totalAsset: 100000 },
        { id: 2, accountName: '备用账户', accountType: 'SIM', totalAsset: 50000 },
        // 已销户账户不计入总资产（2026-11-26 口径统一：与账户页「服务端资金汇总」一致）
        { id: 3, accountName: '已销户账户', accountType: 'SIM', status: 'CLOSED', totalAsset: 88888 },
      ],
    })
    getInstanceList.mockResolvedValue({
      data: {
        records: [
          { instanceId: 'L1', strategyId: 11, status: 'RUNNING' },
          { instanceId: 'L2', strategyId: 12, status: 'STOPPED' },
        ],
      },
    })
    listInstances.mockResolvedValue({
      data: { records: [{ instanceId: 'S1', strategyId: 21, status: 'RUNNING' }] },
    })
    getStrategyList.mockResolvedValue({
      data: { data: { records: [{ strategyId: 1 }, { strategyId: 2 }, { strategyId: 3 }] } },
    })
    getTape.mockResolvedValue({
      items: [{ symbol: '600519' }, { symbol: '000001' }, { symbol: '600000' }, { symbol: '601318' }],
    })

    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.find('.ow-equity-value').text()).toBe('150,000.00')
    expect(wrapper.find('.ow-equity-value').classes()).not.toContain('is-empty')
    const sub = wrapper.find('.ow-equity-sub').text()
    expect(sub).toContain('2 个在用账户')
    expect(sub).toContain('实盘 100,000.00')
    expect(sub).toContain('模拟 50,000.00')
    expect(sub).toContain('已销户 1 个不计入')

    const values = wrapper.findAll('.ow-stat b').map((b) => b.text())
    expect(values).toEqual(['2', '3', '4'])
    expect(wrapper.findAll('.ow-stat em').map((e) => e.text())).toEqual(['实盘 1 · 模拟 1'])
    wrapper.unmount()
  })

  it('统计块里的数字不再被 0 值撑成主角（有数据时去掉 is-zero）', async () => {
    getTape.mockResolvedValue({ items: [{ symbol: '600519' }] })
    const wrapper = mountPage()
    await flushPromises()

    const tapeValue = wrapper.findAll('.ow-stat b')[2]
    expect(tapeValue.text()).toBe('1')
    expect(tapeValue.classes()).not.toContain('is-zero')
    wrapper.unmount()
  })

  it('首屏资金概览直接给出可用、持仓市值、今日浮动与累计盈亏', async () => {
    acctList.mockResolvedValue({
      records: [
        {
          id: 1, accountName: '主账户', accountType: 'LIVE', totalAsset: 200000,
          cashAvailable: 120000, cashFrozen: 5000, marketValue: 75000,
        },
        {
          id: 2, accountName: '模拟账户', accountType: 'SIM', totalAsset: 50000,
          cashAvailable: 48000, cashFrozen: 0, marketValue: 2000,
        },
      ],
    })
    getDashboard.mockImplementation((mode: 'LIVE' | 'SIM') => Promise.resolve({
      data: {
        data: mode === 'LIVE'
          ? { accountCount: 1, todayFloatPnl: 1200, totalPnl: 5000, positionCount: 3 }
          : { accountCount: 1, todayFloatPnl: -300, totalPnl: 1000, positionCount: 2 },
      },
    }))

    const wrapper = mountPage()
    await flushPromises()

    const values = wrapper.findAll('.ow-money-item b').map((b) => b.text())
    expect(values).toEqual(['168,000.00', '77,000.00', '+900.00', '+6,000.00', '5'])
    expect(wrapper.find('.ow-money-item.up').text()).toContain('实盘 +1,200.00')
    expect(wrapper.find('.ow-money-item.up').text()).toContain('模拟 -300.00')
    wrapper.unmount()
  })

  it('看板读取失败显式记入错误区，不静默弱化成空', async () => {
    getDashboard.mockImplementationOnce(() => Promise.reject(new Error('dash 500')))
    getDashboard.mockRejectedValueOnce(new Error('sim dash 500'))
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.find('.ow-error-block').exists()).toBe(true)
    expect(wrapper.text()).toContain('LIVE 看板读取失败：dash 500')
    expect(wrapper.text()).toContain('SIM 看板读取失败：sim dash 500')
    wrapper.unmount()
  })

  it('拆成本机账本 + 云端台账两个区域，单机/云端各自取数', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const panels = wrapper.findAll('live-pulse-panel-stub')
    expect(panels.map((p) => p.attributes('source'))).toEqual(['local', 'cloud'])
    expect(wrapper.text()).toContain('本机账本')
    expect(wrapper.text()).toContain('云端台账')
    wrapper.unmount()
  })
})
