import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import type { LocalTradeChannel } from '@/api/modules/local'

const elMsg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
const elBox = vi.hoisted(() => ({ confirm: vi.fn() }))
const userState = vi.hoisted(() => ({ sessionMode: 'ONLINE' }))
const updateUserSettings = vi.hoisted(() => vi.fn())
const getChannels = vi.hoisted(() => vi.fn())
const engineState = vi.hoisted(() => ({
  channels: [] as LocalTradeChannel[],
  lastUpdatedAt: null as number | null,
  engineError: '',
  refreshNow: vi.fn(async () => {}),
  dispose: vi.fn(),
}))

vi.mock('element-plus', () => ({ ElMessage: elMsg, ElMessageBox: elBox }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))
vi.mock('@/api/modules/user', () => ({ updateUserSettings, getUserSettings: vi.fn() }))
vi.mock('@/api/modules/local', () => ({ getLocalTradeChannels: getChannels }))
vi.mock('@/utils/storage', () => ({ secureStorage: { get: () => null, set: vi.fn(), remove: vi.fn() } }))
vi.mock('@/utils/tradingTheme', () => ({ applyTradingModeTheme: vi.fn() }))
vi.mock('@/composables/useEngineStatus', () => ({
  useEngineStatus: () => ({
    channels: { get value() { return engineState.channels } },
    lastUpdatedAt: { get value() { return engineState.lastUpdatedAt } },
    engineError: { get value() { return engineState.engineError } },
    refreshNow: engineState.refreshNow,
    dispose: engineState.dispose,
  }),
}))

import { useTradingModeStore } from '@/stores/trading-mode'
import TradingModeSwitch from '../TradingModeSwitch.vue'

const readyFqgate: LocalTradeChannel = {
  spec: { code: 'kktrade', desktop_supported: true },
  pregate: { status: 'ready' },
  enablement: {},
} as LocalTradeChannel

const blockedFqgate: LocalTradeChannel = {
  spec: { code: 'kktrade', desktop_supported: true },
  pregate: { status: 'login_required' },
  enablement: {},
} as LocalTradeChannel

function mountSwitch(pre?: (store: ReturnType<typeof useTradingModeStore>) => void) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useTradingModeStore()
  pre?.(store)
  return mount(TradingModeSwitch, { global: { plugins: [pinia] } })
}

describe('TradingModeSwitch 模拟/实盘视图开关', () => {
  beforeEach(() => {
    elMsg.success.mockReset()
    elMsg.error.mockReset()
    elBox.confirm.mockReset()
    updateUserSettings.mockReset().mockResolvedValue({ data: { code: 200 } })
    getChannels.mockReset().mockResolvedValue({ ok: true, channels: [] })
    engineState.channels = []
    engineState.lastUpdatedAt = null
    engineState.engineError = ''
    engineState.refreshNow.mockClear()
    engineState.dispose.mockClear()
    userState.sessionMode = 'ONLINE'
  })

  it('模拟盘态：模拟盘按钮选中、实盘未选中，容器无实盘红光，未探测无提示', () => {
    const wrapper = mountSwitch()
    const sim = wrapper.find('.tm-sim')
    const live = wrapper.find('.tm-live')
    expect(sim.classes()).toContain('active')
    expect(sim.attributes('aria-selected')).toBe('true')
    expect(live.classes()).not.toContain('active')
    expect(wrapper.find('.trading-mode-switch').classes()).not.toContain('is-live')
    expect(wrapper.find('.tm-hint').exists()).toBe(false)
    wrapper.unmount()
  })

  it('实盘态：实盘按钮选中，容器带 is-live 样式类', () => {
    const wrapper = mountSwitch((store) => { store.mode = 'LIVE' })
    const live = wrapper.find('.tm-live')
    expect(live.classes()).toContain('active')
    expect(live.attributes('aria-selected')).toBe('true')
    expect(wrapper.find('.trading-mode-switch').classes()).toContain('is-live')
    wrapper.unmount()
  })

  it('保存中两个按钮均禁用', () => {
    const wrapper = mountSwitch((store) => { store.saving = true })
    expect(wrapper.find('.tm-sim').attributes('disabled')).toBeDefined()
    expect(wrapper.find('.tm-live').attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('当前已是模拟盘再点模拟盘：短路不调用保存接口', async () => {
    const wrapper = mountSwitch()
    await wrapper.find('.tm-sim').trigger('click')
    await flushPromises()
    expect(updateUserSettings).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('切到实盘：确认框通过后保存实盘并提示成功', async () => {
    elBox.confirm.mockResolvedValue('confirm')
    const wrapper = mountSwitch()
    await wrapper.find('.tm-live').trigger('click')
    await flushPromises()

    expect(elBox.confirm).toHaveBeenCalledTimes(1)
    expect(updateUserSettings).toHaveBeenCalledTimes(1)
    expect(elMsg.success).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('确认框取消：不保存模式', async () => {
    elBox.confirm.mockRejectedValue(new Error('cancel'))
    const wrapper = mountSwitch()
    await wrapper.find('.tm-live').trigger('click')
    await flushPromises()

    expect(elBox.confirm).toHaveBeenCalledTimes(1)
    expect(updateUserSettings).not.toHaveBeenCalled()
    expect(elMsg.success).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('存在就绪通道：提示通道就绪，实盘按钮标绿点', () => {
    engineState.channels = [readyFqgate]
    engineState.lastUpdatedAt = Date.now()
    const wrapper = mountSwitch()
    expect(wrapper.find('.tm-hint').text()).toContain('KKTrade 就绪')
    expect(wrapper.find('.tm-live').classes()).toContain('dot-ok')
    wrapper.unmount()
  })

  it('无就绪通道：提示暂无就绪通道及首要原因，实盘按钮标黄点', () => {
    engineState.channels = [blockedFqgate]
    engineState.lastUpdatedAt = Date.now()
    const wrapper = mountSwitch()
    expect(wrapper.find('.tm-hint').text()).toContain('暂无就绪通道')
    expect(wrapper.find('.tm-hint').text()).toContain('KKTrade 尚未连接账户')
    expect(wrapper.find('.tm-live').classes()).toContain('dot-warn')
    wrapper.unmount()
  })

  it('卸载时释放引擎状态订阅', () => {
    const wrapper = mountSwitch()
    wrapper.unmount()
    expect(engineState.dispose).toHaveBeenCalledTimes(1)
  })
})

