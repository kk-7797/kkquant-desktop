/**
 * 首页（B3-9）：资金、风控事件、实例读取失败不再静默显示成 0/空态，显式提示并可重试
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getInstanceList: vi.fn(), getInstanceTrace: vi.fn(), getMonitorPortfolio: vi.fn(),
  getMonitorRiskEvents: vi.fn(), pauseInstance: vi.fn(),
}))

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ isLogin: true, nickname: '测试', username: 'tester' }),
}))
vi.mock('@/composables/core/usePolling', () => ({ usePolling: vi.fn() }))
vi.mock('@/api/modules/quant', () => api)

import Home from '../Home.vue'

const stubs = {
  TermBubble: { template: '<span><slot /></span>' },
  StatCard: { props: ['label', 'value', 'unit'], template: '<div class="stat" :data-label="label">{{ label }}:{{ value }}{{ unit }}</div>' },
  'el-icon': { template: '<span><slot /></span>' },
  'el-skeleton': true,
}

describe('B3-9 首页读取失败态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.getInstanceList.mockResolvedValue([])
    api.getInstanceTrace.mockResolvedValue([])
    api.getMonitorPortfolio.mockResolvedValue({ totalAsset: 1000, available: 500, balance: 900, marginRatio: 20 })
    api.getMonitorRiskEvents.mockResolvedValue({ rejectedToday: 2 })
  })

  it('资金与风控事件失败显式提示，不再显示假 0；重试后恢复', async () => {
    api.getMonitorPortfolio.mockRejectedValue(new Error('pf 500'))
    api.getMonitorRiskEvents.mockRejectedValue(new Error('risk 500'))
    const w = mount(Home, { global: { stubs } })
    await flushPromises()
    const text = w.text()
    expect(text).toContain('资金读取失败：pf 500')
    expect(text).toContain('风控事件读取失败：risk 500')
    expect(text).not.toContain('0 条预警')
    expect(text).toContain('— 条预警')
    expect(text).not.toContain('¥ 0.00')

    api.getMonitorPortfolio.mockResolvedValue({ totalAsset: 1000, available: 500, balance: 900, marginRatio: 20 })
    api.getMonitorRiskEvents.mockResolvedValue({ rejectedToday: 2 })
    for (const btn of w.findAll('.card-error .card-retry')) await btn.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('资金读取失败')
    expect(w.text()).not.toContain('风控事件读取失败')
    expect(w.text()).toContain('2 条预警')
    w.unmount()
  })

  it('实例读取失败显示失败文案并可重试', async () => {
    api.getInstanceList.mockRejectedValue(new Error('inst 500'))
    const w = mount(Home, { global: { stubs } })
    await flushPromises()
    expect(w.text()).toContain('实例读取失败')
    expect(w.text()).not.toContain('全部正常')

    api.getInstanceList.mockResolvedValue([])
    const retry = w.findAll('.card-error .card-retry').find((b) => b.text() === '重试')
    await retry!.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('实例读取失败')
    w.unmount()
  })
})