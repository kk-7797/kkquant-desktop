import { beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { mount } from '@vue/test-utils'

const mocks = vi.hoisted(() => ({
  setThemeMode: vi.fn(),
}))

const app = reactive({ themeMode: 'dark', setThemeMode: mocks.setThemeMode })
const user = reactive({ isStandalone: true })
const settingsStore = reactive({
  status: 'local',
  statusText: '本机生效',
  syncedAt: null as string | null,
  dirty: false,
  saving: false,
  isOn: () => false,
  get: () => '180',
})

vi.mock('@/stores/app', () => ({ useAppStore: () => app }))
vi.mock('@/stores/user', () => ({ useUserStore: () => user }))
vi.mock('@/stores/settings', () => ({ useSettingsStore: () => settingsStore }))

import SettingsPreferencesCards from '../SettingsPreferencesCards.vue'

const stubs = {
  'el-radio-group': {
    name: 'ElRadioGroup',
    props: ['modelValue'],
    emits: ['change'],
    template: '<div class="radio-group"><slot /></div>',
  },
  'el-radio-button': { template: '<span><slot /></span>' },
  'el-switch': {
    props: ['modelValue'],
    emits: ['change'],
    template: '<button class="switch-stub" @click="$emit(\'change\', true)" />',
  },
  'el-input-number': {
    props: ['modelValue'],
    emits: ['change'],
    template: '<button class="num-stub" @click="$emit(\'change\', 300)" />',
  },
  'el-button': {
    emits: ['click'],
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

describe('SettingsPreferencesCards 外观与同步提醒卡', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    user.isStandalone = true
    settingsStore.dirty = false
    settingsStore.syncedAt = null
  })

  it('主题切换走 app store，开关/周期/恢复默认事件透传', async () => {
    const toggleSetting = vi.fn()
    const changeInterval = vi.fn()
    const retrySettingSync = vi.fn()
    const restoreDefaultSettings = vi.fn()
    const wrapper = mount(SettingsPreferencesCards, {
      props: { toggleSetting, changeInterval, retrySettingSync, restoreDefaultSettings },
      global: { stubs },
    })
    wrapper.findComponent({ name: 'ElRadioGroup' }).vm.$emit('change', 'light')
    expect(mocks.setThemeMode).toHaveBeenCalledWith('light')

    const switches = wrapper.findAll('.switch-stub')
    expect(switches).toHaveLength(4)
    for (const sw of switches) await sw.trigger('click')
    expect(toggleSetting.mock.calls.map((c) => c[0])).toEqual([
      'notify.advice',
      'notify.alert',
      'sync.memory',
      'sync.auto',
    ])

    await wrapper.find('.num-stub').trigger('click')
    expect(changeInterval).toHaveBeenCalledWith(300)

    const restore = wrapper.findAll('.btn-stub').find((b) => b.text() === '恢复默认')
    await restore!.trigger('click')
    expect(restoreDefaultSettings).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('单机模式不显示最近同步与立即重试；在线脏态才显示重试', async () => {
    const props = {
      toggleSetting: vi.fn(),
      changeInterval: vi.fn(),
      retrySettingSync: vi.fn(),
      restoreDefaultSettings: vi.fn(),
    }
    const standalone = mount(SettingsPreferencesCards, { props, global: { stubs } })
    expect(standalone.text()).not.toContain('最近同步')
    expect(standalone.text()).not.toContain('立即重试')
    standalone.unmount()

    user.isStandalone = false
    settingsStore.dirty = true
    settingsStore.syncedAt = '2026-12-20T09:30:00'
    const online = mount(SettingsPreferencesCards, { props, global: { stubs } })
    expect(online.text()).toContain('最近同步 2026-12-20 09:30')
    const retry = online.findAll('.btn-stub').find((b) => b.text() === '立即重试')
    await retry!.trigger('click')
    expect(props.retrySettingSync).toHaveBeenCalledTimes(1)
    online.unmount()
  })
})