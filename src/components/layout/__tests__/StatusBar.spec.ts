import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const desktopState = vi.hoisted(() => ({ offline: false }))
const userState = vi.hoisted(() => ({ isStandalone: false }))
const relayStatus = vi.hoisted(() => vi.fn())
const portfolio = vi.hoisted(() => vi.fn())
const paperSummary = vi.hoisted(() => vi.fn())

vi.mock('@/stores/desktop', () => ({ useDesktopStore: () => desktopState }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))
vi.mock('@/composables/useAppVersion', () => ({
  useAppVersion: () => ({ version: '1.0.0', loadVersion: vi.fn() }),
}))
vi.mock('@/api/modules/quant', () => ({ getMonitorRelayStatus: relayStatus, getMonitorPortfolio: portfolio }))
vi.mock('@/api/modules/local', () => ({ getLocalPaperSummaryTyped: paperSummary }))
vi.mock('@/utils/storage', () => ({ secureStorage: { get: () => null, set: vi.fn(), remove: vi.fn() } }))
vi.mock('@/utils/tradingTheme', () => ({ applyTradingModeTheme: vi.fn() }))

import { useTradingModeStore } from '@/stores/trading-mode'
import StatusBar from '../StatusBar.vue'

const stubs = {
  TradingModeSwitch: { template: '<span class="switch-stub" />' },
  TradeTapeMarquee: { template: '<span class="tape-stub" />' },
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
}

function mountBar(pre?: (store: ReturnType<typeof useTradingModeStore>) => void) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useTradingModeStore()
  pre?.(store)
  return mount(StatusBar, { global: { plugins: [pinia], stubs } })
}

describe('StatusBar 底部状态栏', () => {
  beforeEach(() => {
    desktopState.offline = false
    userState.isStandalone = false
    relayStatus.mockReset().mockResolvedValue({ data: { latencyMs: 12 } })
    portfolio.mockReset().mockResolvedValue({ data: { totalAsset: 10000 } })
    paperSummary.mockReset().mockResolvedValue({ cash: 10000 })
  })

  it('在线模拟盘：显示模拟盘态、在线模式、模拟余额与版本号', async () => {
    const wrapper = mountBar()
    await flushPromises()
    const text = wrapper.text()
    expect(text).toContain('当前：模拟盘')
    expect(text).toContain('在线模式')
    expect(text).toContain('模拟余额')
    expect(text).toContain('v1.0.0')
    expect(wrapper.find('.statusbar').classes()).not.toContain('is-live')
    wrapper.unmount()
  })

  it('实盘态：显示实盘真实资金提示、带 is-live 样式，且不渲染模拟余额', async () => {
    const wrapper = mountBar((store) => { store.mode = 'LIVE' })
    await flushPromises()
    const text = wrapper.text()
    expect(text).toContain('当前：实盘（真实资金）')
    expect(wrapper.find('.statusbar').classes()).toContain('is-live')
    expect(text).not.toContain('模拟余额')
    wrapper.unmount()
  })

  it('单机模式：提示本机运行，并从本机账本读模拟余额', async () => {
    userState.isStandalone = true
    paperSummary.mockResolvedValue({ cash: 2048.5 })
    const wrapper = mountBar()
    await flushPromises()
    expect(wrapper.text()).toContain('单机模式（本机运行）')
    expect(paperSummary).toHaveBeenCalledTimes(1)
    expect(portfolio).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('在线但离线：提示离线模式已启用', async () => {
    desktopState.offline = true
    const wrapper = mountBar()
    await flushPromises()
    expect(wrapper.text()).toContain('离线模式已启用')
    wrapper.unmount()
  })

  it('行情延时：有 latencyMs 显示毫秒，断开时显示断开', async () => {
    relayStatus.mockResolvedValue({ data: { latencyMs: 35 } })
    const wrapper = mountBar()
    await flushPromises()
    expect(wrapper.text()).toContain('35ms')

    relayStatus.mockResolvedValue({ data: { connected: false } })
    const wrapper2 = mountBar()
    await flushPromises()
    expect(wrapper2.text()).toContain('断开')
    wrapper.unmount()
    wrapper2.unmount()
  })

  it('模拟余额按两位小数与千分位格式化', async () => {
    portfolio.mockResolvedValue({ data: { totalAsset: 12345.6 } })
    const wrapper = mountBar()
    await flushPromises()
    expect(wrapper.text()).toContain('12,345.60')
    wrapper.unmount()
  })

  it('实盘态不读取模拟余额接口', async () => {
    const wrapper = mountBar((store) => { store.mode = 'LIVE' })
    await flushPromises()
    expect(portfolio).not.toHaveBeenCalled()
    expect(paperSummary).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
