/**
 * 账户设置页主题选择器测试（D9）。
 *
 * 锁住两件事：
 * 1. 主题选项与个人端 `agent/Settings.vue` 对齐，暴露 黑金(ink) / 跟随系统(system) / 暗色(dark) / 亮色(light) 四态；
 * 2. 切换走 `app.setThemeMode`（而不是旧的只接受 light/dark 的 `setTheme`），ink/system 选了也生效。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const deviceApi = vi.hoisted(() => ({ getDeviceFingerprint: vi.fn() }))
const licenseApi = vi.hoisted(() => ({ getLicenseStatus: vi.fn(), installLicense: vi.fn() }))
const serverApi = vi.hoisted(() => ({
  isTauriEnv: vi.fn(() => false),
  getApiBaseUrl: vi.fn(() => ''),
  setApiBaseUrl: vi.fn(),
}))
const policyApi = vi.hoisted(() => ({ isLicenseEnforcementEnabled: vi.fn(() => false) }))
const clipboardApi = vi.hoisted(() => ({
  useClipboard: vi.fn(() => ({ write: vi.fn(), read: vi.fn(), writeStructured: vi.fn() })),
}))

vi.mock('@/api/modules/device', () => deviceApi)
vi.mock('@/api/modules/license', () => licenseApi)
vi.mock('@/config/server', () => serverApi)
vi.mock('@/license/policy', () => policyApi)
vi.mock('@/composables/useClipboard', () => clipboardApi)
vi.mock('@tauri-apps/api/core', () => ({ invoke: vi.fn(() => Promise.resolve(null)) }))

// 页面只读取这三个 store 的展示态；用替身避免拉起后端/路由级联，app store 保留真实实现以断言主题写入。
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ username: '', nickname: '', userId: '', tenantId: '', permissions: [], sessionMode: 'STANDALONE' }),
}))
vi.mock('@/stores/ui-mode', () => ({ useUiModeStore: () => ({ mode: 'STANDARD' }) }))
vi.mock('@/stores/trading-mode', () => ({
  useTradingModeStore: () => ({ mode: 'SIM', saving: false, isLive: false, setMode: vi.fn() }),
}))

import AccountSettings from '../index.vue'
import { useAppStore } from '@/stores/app'

const stubs = {
  TitleArea: { template: '<header class="title-stub" />' },
  PreferencesDialog: { template: '<div class="prefs-stub" />' },
  'el-card': { template: '<div class="card-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div class="form-item"><slot /></div>' },
  'el-row': { template: '<div><slot /></div>' },
  'el-col': { template: '<div><slot /></div>' },
  'el-divider': { template: '<hr />' },
  'el-input': { template: '<input />' },
  'el-button': { template: '<button><slot /></button>' },
  'el-tag': { template: '<span><slot /></span>' },
  'el-icon': { template: '<span><slot /></span>' },
  'el-switch': { template: '<span />' },
  'el-radio-group': {
    name: 'ElRadioGroup',
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<div class="radio-group-stub"><slot /></div>',
  },
  'el-radio-button': {
    name: 'ElRadioButton',
    props: ['value'],
    template: '<label class="radio-btn" :data-value="value"><slot /></label>',
  },
}

function mountPage() {
  return mount(AccountSettings, { global: { stubs } })
}

describe('账户设置页：主题四态对齐（D9）', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    setActivePinia(createPinia())
    deviceApi.getDeviceFingerprint.mockResolvedValue(null)
    licenseApi.getLicenseStatus.mockResolvedValue(null)
  })

  it('渲染 黑金 / 跟随系统 / 暗色 / 亮色 四个主题选项，顺序与个人端设置一致', () => {
    const wrapper = mountPage()
    // 页面有三个 radio-group（主题 / 界面模式 / 交易模式），主题组是第一个
    const groups = wrapper.findAllComponents({ name: 'ElRadioGroup' })
    expect(groups.length).toBe(3)
    const buttons = groups[0].findAll('.radio-btn')
    expect(buttons.map((b) => b.attributes('data-value'))).toEqual(['ink', 'system', 'dark', 'light'])
    expect(groups[0].text()).toContain('黑金')
    expect(groups[0].text()).toContain('跟随系统')
    wrapper.unmount()
  })

  it('设备指纹与许可状态读取失败不再卡在读取中或抛未处理异常，显式显示失败原因', async () => {
    deviceApi.getDeviceFingerprint.mockRejectedValueOnce(new Error('fp500'))
    licenseApi.getLicenseStatus.mockRejectedValueOnce(new Error('lic500'))
    const wrapper = mountPage()
    await flushPromises()
    expect(wrapper.text()).toContain('读取失败：fp500')
    expect(wrapper.text()).toContain('许可状态读取失败：lic500')
    expect(wrapper.text()).not.toContain('读取中…')
    wrapper.unmount()
  })

  it.each([
    ['ink', '黑金'],
    ['system', '跟随系统'],
    ['dark', '暗色'],
    ['light', '亮色'],
  ] as const)('切换 %s 走 setThemeMode(%s)', async (mode, _label) => {
    const wrapper = mountPage()
    const app = useAppStore()
    const spy = vi.spyOn(app, 'setThemeMode')

    const groups = wrapper.findAllComponents({ name: 'ElRadioGroup' })
    groups[0].vm.$emit('update:modelValue', mode)
    await flushPromises()

    expect(spy).toHaveBeenCalledWith(mode)
    wrapper.unmount()
  })
})
