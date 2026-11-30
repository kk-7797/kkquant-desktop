import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const elMsg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
const userState = vi.hoisted(() => ({ sessionMode: 'ONLINE' }))
const updateUserSettings = vi.hoisted(() => vi.fn())

vi.mock('element-plus', () => ({ ElMessage: elMsg }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))
vi.mock('@/api/modules/user', () => ({ updateUserSettings, getUserSettings: vi.fn() }))
vi.mock('@/utils/storage', () => ({ secureStorage: { get: () => null, set: vi.fn(), remove: vi.fn() } }))
vi.mock('@/utils/tradingTheme', () => ({ applyTradingModeTheme: vi.fn() }))

import { useTradingModeStore } from '@/stores/trading-mode'
import LiveTradingBanner from '../LiveTradingBanner.vue'

function mountBanner(pre?: (store: ReturnType<typeof useTradingModeStore>) => void) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useTradingModeStore()
  pre?.(store)
  return mount(LiveTradingBanner, { global: { plugins: [pinia] } })
}

describe('LiveTradingBanner 实盘警示条', () => {
  beforeEach(() => {
    elMsg.success.mockReset()
    elMsg.error.mockReset()
    userState.sessionMode = 'ONLINE'
    updateUserSettings.mockReset().mockResolvedValue({ data: { code: 200 } })
  })

  it('模拟盘模式不渲染警示条', () => {
    const wrapper = mountBanner()
    expect(wrapper.find('[data-testid="live-trading-banner"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('实盘模式渲染红色警示条，标明真实资金', () => {
    const wrapper = mountBanner((store) => { store.mode = 'LIVE' })
    const banner = wrapper.find('[data-testid="live-trading-banner"]')
    expect(banner.exists()).toBe(true)
    expect(banner.text()).toContain('实盘')
    expect(banner.text()).toContain('真实资金')
    wrapper.unmount()
  })

  it('在线模式切回模拟盘：同步成功并提示虚拟资金', async () => {
    const wrapper = mountBanner((store) => { store.mode = 'LIVE' })
    await wrapper.find('.lb-action').trigger('click')
    await flushPromises()

    expect(updateUserSettings).toHaveBeenCalledTimes(1)
    expect(elMsg.success).toHaveBeenCalledWith('已切回模拟盘（虚拟资金）')
    expect(elMsg.error).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('单机模式切回模拟盘：仅落本地，提示仅本机生效', async () => {
    userState.sessionMode = 'STANDALONE'
    const wrapper = mountBanner((store) => { store.mode = 'LIVE' })
    await wrapper.find('.lb-action').trigger('click')
    await flushPromises()

    expect(updateUserSettings).not.toHaveBeenCalled()
    expect(elMsg.success).toHaveBeenCalledWith('已切回模拟盘（仅本机生效）')
    wrapper.unmount()
  })

  it('保存中按钮禁用，且不重复触发切回', async () => {
    const wrapper = mountBanner((store) => { store.mode = 'LIVE'; store.saving = true })
    const btn = wrapper.find('.lb-action')
    expect(btn.attributes('disabled')).toBeDefined()
    await btn.trigger('click')
    await flushPromises()
    expect(updateUserSettings).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('切回保存失败：弹出错误提示', async () => {
    updateUserSettings.mockRejectedValue(new Error('网络异常'))
    const wrapper = mountBanner((store) => { store.mode = 'LIVE' })
    await wrapper.find('.lb-action').trigger('click')
    await flushPromises()

    expect(elMsg.error).toHaveBeenCalledTimes(1)
    expect(elMsg.error.mock.calls[0]?.[0]).toContain('网络异常')
    wrapper.unmount()
  })
})
