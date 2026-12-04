/**
 * 实时净值与委托（LivePulsePanel）双数据源测试。
 *
 * 口径：单机模式只读本机账本，在线模式是本机 + 云端两个区域。
 * 这里锁：
 * 1. source=local 时走本机 /api/local-pulse/*，单机模式下也照常加载；
 * 2. source=cloud 且单机模式时一个请求都不发，明确提示需要在线模式；
 * 3. 在线时本机与云端各发各的，不互相顶替。
 */
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const { standalone } = vi.hoisted(() => ({ standalone: { value: true } }))

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({
    get isStandalone() {
      return standalone.value
    },
  }),
}))

const localCurve = vi.fn()
const localDist = vi.fn()
const cloudCurve = vi.fn()
const cloudDist = vi.fn()

vi.mock('@/api/modules/local', () => ({
  getLocalPulseEquityCurve: (...a: unknown[]) => localCurve(...a),
  getLocalPulseOrderDist: (...a: unknown[]) => localDist(...a),
}))

vi.mock('@/api/modules/workbench', () => ({
  getEquityCurve: (...a: unknown[]) => cloudCurve(...a),
  getOrderDist: (...a: unknown[]) => cloudDist(...a),
}))

import LivePulsePanel from '@/views/agent/components/LivePulsePanel.vue'

const curve = {
  hasData: true,
  source: 'sim',
  baseCapital: 1_000_000,
  tradeCount: 2,
  startDate: '2026-11-28',
  endDate: '2026-11-29',
  points: [
    { date: '2026-11-28', nav: 1 },
    { date: '2026-11-29', nav: 1.0123 },
  ],
  metrics: { cumReturn: 1.23, maxDrawdown: 0.4, pointCount: 2, volatility: null, sharpe: null },
}

const dist = {
  days: 1,
  total: 2,
  buyCount: 1,
  sellCount: 1,
  buyAmount: 10_000,
  sellAmount: 11_000,
  bySymbol: [
    {
      symbol: '600000',
      count: 2,
      buyCount: 1,
      sellCount: 1,
      amount: 21_000,
      buyAmount: 10_000,
      sellAmount: 11_000,
    },
  ],
  updatedAt: '2026-11-29T19:00:00',
}

function mountPanel(source: 'local' | 'cloud') {
  return mount(LivePulsePanel, { props: { source, mode: 'SIM' } })
}

beforeEach(() => {
  vi.clearAllMocks()
  standalone.value = true
  localCurve.mockResolvedValue(curve)
  localDist.mockResolvedValue(dist)
  cloudCurve.mockResolvedValue(curve)
  cloudDist.mockResolvedValue(dist)
})

describe('实时净值与委托 · 双数据源', () => {
  it('单机模式本地面板照常加载本机账本，不发云端请求', async () => {
    const wrapper = mountPanel('local')
    await flushPromises()

    expect(localCurve).toHaveBeenCalledWith('SIM')
    expect(localDist).toHaveBeenCalledWith({ days: 1, limit: 8, mode: 'SIM' })
    expect(cloudCurve).not.toHaveBeenCalled()
    expect(cloudDist).not.toHaveBeenCalled()

    const text = wrapper.text()
    expect(text).toContain('本机')
    expect(text).toContain('600000')
    expect(text).not.toContain('单机模式暂不加载')
    wrapper.unmount()
  })

  it('收益率四舍五入为负零时显示 0.00%，不出现 -0.00%', async () => {
    localCurve.mockResolvedValue({
      ...curve,
      metrics: { ...curve.metrics, cumReturn: -0.001 },
    })
    const wrapper = mountPanel('local')
    await flushPromises()

    expect(wrapper.find('.lp-badge').text()).toBe('0.00%')
    expect(wrapper.text()).not.toContain('-0.00%')
    wrapper.unmount()
  })

  it('归零的收益率不套涨跌色，真实涨跌仍带色', async () => {
    localCurve.mockResolvedValue({
      ...curve,
      metrics: { ...curve.metrics, cumReturn: -0.001 },
    })
    const zero = mountPanel('local')
    await flushPromises()
    expect(zero.find('.lp-badge').classes()).not.toContain('down')
    expect(zero.find('.lp-badge').classes()).not.toContain('up')
    zero.unmount()

    localCurve.mockResolvedValue({
      ...curve,
      metrics: { ...curve.metrics, cumReturn: 0.012 },
    })
    const up = mountPanel('local')
    await flushPromises()
    expect(up.find('.lp-badge').classes()).toContain('up')
    up.unmount()
  })

  it('单机模式云端面板不发请求，提示需要在线模式', async () => {
    const wrapper = mountPanel('cloud')
    await flushPromises()

    expect(cloudCurve).not.toHaveBeenCalled()
    expect(cloudDist).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('单机模式暂不加载云端净值')
    wrapper.unmount()
  })

  it('在线模式本机与云端各走各的接口', async () => {
    standalone.value = false
    const local = mountPanel('local')
    const cloud = mountPanel('cloud')
    await flushPromises()

    expect(localCurve).toHaveBeenCalledTimes(1)
    expect(cloudCurve).toHaveBeenCalledTimes(1)
    expect(local.text()).toContain('来源：本机模拟账本 + 最新持仓估值')
    expect(cloud.text()).toContain('来源：模拟盘成交/已实现盈亏按日聚合')
    local.unmount()
    cloud.unmount()
  })
})
