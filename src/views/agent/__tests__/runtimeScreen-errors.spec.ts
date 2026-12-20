/**
 * 模型运行监控大屏：本机模拟盘账本与运行事件读取失败显式提示并可重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const localApi = vi.hoisted(() => ({
  listLocalRuns: vi.fn(),
  getLocalRunDetail: vi.fn(),
  getLocalPaperSummary: vi.fn(),
}))
const quantApi = vi.hoisted(() => ({ getInstanceList: vi.fn(), getStrategyList: vi.fn() }))
const simApi = vi.hoisted(() => ({ listInstances: vi.fn() }))
vi.mock('@/api/modules/local', () => localApi)
vi.mock('@/api/modules/quant', () => quantApi)
vi.mock('@/api/modules/quant-sim-trading', () => simApi)
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
const userStoreMock = vi.hoisted(() => ({ sessionMode: 'STANDALONE', isStandalone: true, isOnline: false }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userStoreMock }))
vi.mock('@/config/echarts', () => ({}))
vi.mock('vue-echarts', () => ({ default: { name: 'VChart', template: '<div class="chart-stub" />' } }))

import RuntimeScreen from '../RuntimeScreen.vue'

describe('RuntimeScreen 读取失败显式提示', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.clear()
    userStoreMock.sessionMode = 'STANDALONE'
    userStoreMock.isStandalone = true
    userStoreMock.isOnline = false
    localApi.listLocalRuns.mockResolvedValue({
      items: [{ id: 'r1', strategyId: 1, strategyName: '策略A', status: 'running', symbols: ['SH600000'] }],
    })
    localApi.getLocalRunDetail.mockResolvedValue({ events: [] })
    localApi.getLocalPaperSummary.mockResolvedValue({ cash: 100, available_cash: 100, initial_cash: 100, positions: {} })
    quantApi.getInstanceList.mockResolvedValue({ data: { data: { records: [] } } })
    quantApi.getStrategyList.mockResolvedValue({ data: { data: { records: [] } } })
    simApi.listInstances.mockResolvedValue({ data: { data: { records: [] } } })
  })

  it('纸面账本与事件读取失败显式告警，不误报“暂无事件/持仓”，重试后恢复', async () => {
    localApi.getLocalPaperSummary
      .mockRejectedValueOnce(new Error('paper 500'))
      .mockResolvedValueOnce({ cash: 100, available_cash: 100, initial_cash: 100, positions: { SH600000: { qty: 10, avg_cost: 10 } } })
    localApi.getLocalRunDetail
      .mockRejectedValueOnce(new Error('detail 500'))
      .mockResolvedValueOnce({ events: [] })
    const w = mount(RuntimeScreen, { global: { stubs: { VChart: true } } })
    await flushPromises()
    expect(w.text()).toContain('本机模拟盘账本读取失败：paper 500')
    expect(w.text()).toContain('本机运行事件读取失败')
    expect(w.text()).toContain('detail 500')
    expect(w.text()).toContain('持仓数据读取失败')
    expect(w.text()).toContain('事件流读取失败')
    expect(w.text()).not.toContain('暂无事件 · 模型运行时产生的信号')

    await w.findAll('.rs-note-retry')[0].trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('本机模拟盘账本读取失败')
    expect(w.text()).not.toContain('本机运行事件读取失败')
    expect(w.text()).not.toContain('事件流读取失败')
    expect(localApi.getLocalPaperSummary).toHaveBeenCalledTimes(2)
    expect(localApi.getLocalRunDetail).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('在线模式云端策略名称读取失败显式告警，不误报“不在策略库”，重试后恢复名称', async () => {
    userStoreMock.sessionMode = 'ONLINE'
    userStoreMock.isStandalone = false
    userStoreMock.isOnline = true
    quantApi.getInstanceList.mockResolvedValue({ data: { data: { records: [{ instanceId: 'c1', strategyId: 7, status: 'RUNNING', initialCapital: 100000 }] } } })
    quantApi.getStrategyList
      .mockRejectedValueOnce(new Error('names 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ strategyId: 7, strategyName: '趋势策略' }] } } })
    const w = mount(RuntimeScreen, {
      global: {
        stubs: {
          VChart: { props: ['option'], template: '<pre class="chart-option">{{ JSON.stringify(option) }}</pre>' },
        },
      },
    })
    await flushPromises()
    expect(w.text()).toContain('云端策略名称读取失败：names 500')
    expect(w.text()).toContain('策略 #7（名称未加载）')
    expect(w.text()).not.toContain('策略 #7（不在策略库）')

    await w.find('.rs-source-note--warn .rs-note-retry').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('云端策略名称读取失败')
    expect(w.text()).toContain('趋势策略')
    w.unmount()
  })

  it('在线模式云端实盘/模拟仅一侧失败时显式告警，另一侧实例仍展示', async () => {
    userStoreMock.sessionMode = 'ONLINE'
    userStoreMock.isStandalone = false
    userStoreMock.isOnline = true
    quantApi.getInstanceList.mockRejectedValueOnce(new Error('live 500'))
    simApi.listInstances.mockResolvedValue({ data: { data: { records: [{ instanceId: 's1', strategyId: 7, status: 'RUNNING', initialCapital: 50000 }] } } })
    quantApi.getStrategyList.mockResolvedValue({ data: { data: { records: [{ strategyId: 7, strategyName: '趋势策略' }] } } })
    const w = mount(RuntimeScreen, {
      global: {
        stubs: {
          VChart: { props: ['option'], template: '<pre class="chart-option">{{ JSON.stringify(option) }}</pre>' },
        },
      },
    })
    await flushPromises()
    expect(w.text()).toContain('云端实例读取失败：实盘实例：live 500')
    expect(w.text()).toContain('趋势策略')
    w.unmount()
  })
})