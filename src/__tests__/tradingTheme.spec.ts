/**
 * 实盘 / 模拟的主题色区分（2026-11-22）。
 *
 * 用户要求：切换实盘与模拟时给不同主题色，警示"现在动的是谁的钱"。
 * 这里锁三件事：
 *  1. store 切换后会把 data-trading-mode 写到 <html>（tokens.scss 靠它转红）；
 *  2. 实盘时窗口顶部有常驻警示条，模拟时不显示；
 *  3. 警示条上的「切回模拟盘」真的走 store 保存逻辑，并切回 SIM 配色。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const updateUserSettings = vi.fn()
const getUserSettings = vi.fn()

vi.mock('@/api/modules/user', () => ({
  updateUserSettings: (...args: unknown[]) => updateUserSettings(...args),
  getUserSettings: (...args: unknown[]) => getUserSettings(...args)
}))

const storage = new Map<string, string>()
vi.mock('@/utils/storage', () => ({
  secureStorage: {
    get: (k: string) => storage.get(k) ?? null,
    set: (k: string, v: string) => {
      storage.set(k, v)
    },
    remove: (k: string) => {
      storage.delete(k)
    }
  }
}))

import LiveTradingBanner from '@/components/layout/LiveTradingBanner.vue'
import { useTradingModeStore } from '@/stores/trading-mode'
import { readTradingModeTheme, TRADING_MODE_ATTR } from '@/utils/tradingTheme'

function attrOf(el: Element | null) {
  return el?.getAttribute(TRADING_MODE_ATTR) ?? null
}

describe('交易模式主题色', () => {
  beforeEach(() => {
    storage.clear()
    updateUserSettings.mockReset()
    setActivePinia(createPinia())
    document.documentElement.removeAttribute(TRADING_MODE_ATTR)
    document.body.removeAttribute(TRADING_MODE_ATTR)
  })

  it('切到实盘：html 与 body 都挂 LIVE；切回模拟恢复 SIM', async () => {
    const store = useTradingModeStore()
    await store.setMode('LIVE', { localOnly: true })
    expect(attrOf(document.documentElement)).toBe('LIVE')
    expect(attrOf(document.body)).toBe('LIVE')
    expect(readTradingModeTheme()).toBe('LIVE')

    await store.setMode('SIM', { localOnly: true })
    expect(attrOf(document.documentElement)).toBe('SIM')
    expect(readTradingModeTheme()).toBe('SIM')
  })

  it('登出/重置后回到 SIM，不留着实盘红', () => {
    const store = useTradingModeStore()
    void store.setMode('LIVE', { localOnly: true })
    store.resetTradingMode()
    expect(store.mode).toBe('SIM')
    expect(attrOf(document.documentElement)).toBe('SIM')
    expect(storage.has('quant_trading_mode')).toBe(false)
  })
})

function mountBanner() {
  return mount(LiveTradingBanner, { global: { stubs: { 'el-icon': true } } })
}

describe('LiveTradingBanner', () => {
  beforeEach(() => {
    storage.clear()
    updateUserSettings.mockReset()
    setActivePinia(createPinia())
  })

  it('模拟盘不渲染警示条，实盘渲染并写明真实资金', async () => {
    const store = useTradingModeStore()
    const wrapper = mountBanner()
    expect(wrapper.find('[data-testid="live-trading-banner"]').exists()).toBe(false)

    await store.setMode('LIVE', { localOnly: true })
    await flushPromises()
    const banner = wrapper.find('[data-testid="live-trading-banner"]')
    expect(banner.exists()).toBe(true)
    expect(banner.text()).toContain('真实资金')
  })

  it('警示条上的「切回模拟盘」走 store，并同步主题属性', async () => {
    updateUserSettings.mockResolvedValue({ data: { code: 200 } })
    const store = useTradingModeStore()
    const wrapper = mountBanner()
    await store.setMode('LIVE', { localOnly: true })
    await flushPromises()

    const btn = wrapper.find('button.lb-action')
    expect(btn.exists()).toBe(true)
    await btn.trigger('click')
    await flushPromises()

    expect(store.mode).toBe('SIM')
    expect(attrOf(document.documentElement)).toBe('SIM')
  })
})

