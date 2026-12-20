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
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ sessionMode: 'STANDALONE', isStandalone: true, isOnline: false }),
}))
vi.mock('@/config/echarts', () => ({}))
vi.mock('vue-echarts', () => ({ default: { name: 'VChart', template: '<div class="chart-stub" />' } }))

import RuntimeScreen from '../RuntimeScreen.vue'

describe('RuntimeScreen 读取失败显式提示', () => {
  beforeEach(() => {
    vi.clearAllMocks()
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
})