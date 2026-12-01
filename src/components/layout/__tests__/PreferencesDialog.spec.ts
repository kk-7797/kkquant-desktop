import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { nextTick } from 'vue'

const appState = vi.hoisted(() => ({
  theme: 'dark' as 'light' | 'dark',
  sidebarCollapsed: false,
  setTheme: vi.fn(),
  toggleSidebar: vi.fn(),
}))
const env = vi.hoisted(() => ({ tauri: true }))
const server = vi.hoisted(() => ({
  base: 'http://192.168.1.8:9999',
  set: vi.fn(),
}))
const msg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))

vi.mock('@/stores/app', () => ({ useAppStore: () => appState }))
vi.mock('@/composables/useTauri', () => ({ isTauri: () => env.tauri }))
vi.mock('@/config/server', () => ({
  getApiBaseUrl: () => server.base,
  setApiBaseUrl: server.set,
  DEFAULT_API_BASE_URL: 'http://localhost:9999',
}))
vi.mock('element-plus', () => ({ ElMessage: msg }))

import PreferencesDialog from '../PreferencesDialog.vue'

const stubs = {
  'el-dialog': {
    name: 'ElDialog',
    props: ['modelValue', 'title'],
    template: '<div class="dialog-stub" :data-open="String(modelValue)"><slot /></div>',
  },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': {
    props: ['label'],
    template: '<div class="form-item"><span class="form-label">{{ label }}</span><slot /></div>',
  },
  'el-radio-group': {
    emits: ['update:modelValue'],
    template: `
      <div class="radios">
        <button class="theme-light" @click="$emit('update:modelValue', 'light')">亮色</button>
        <button class="theme-dark" @click="$emit('update:modelValue', 'dark')">暗色</button>
        <button class="theme-ink" @click="$emit('update:modelValue', 'ink')">黑金</button>
      </div>
    `,
  },
  'el-radio-button': { props: ['value'], template: '<span><slot /></span>' },
  'el-switch': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<button class="switch-stub" @click="$emit(\'update:modelValue\', !modelValue)" />',
  },
  'el-input': {
    props: ['modelValue', 'disabled'],
    emits: ['update:modelValue'],
    template:
      '<div class="input-stub"><input class="url-input" :value="modelValue" :disabled="disabled" @input="$emit(\'update:modelValue\', $event.target.value)" /><slot name="append" /></div>',
  },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
}

function mountDialog() {
  return mount(PreferencesDialog, { global: { stubs } })
}

function open(wrapper: ReturnType<typeof mountDialog>) {
  return (wrapper.vm as unknown as { open: () => void }).open()
}

describe('PreferencesDialog 偏好设置弹窗', () => {
  beforeEach(() => {
    appState.theme = 'dark'
    appState.sidebarCollapsed = false
    appState.setTheme.mockReset()
    appState.toggleSidebar.mockReset()
    env.tauri = true
    server.base = 'http://192.168.1.8:9999'
    server.set.mockReset().mockResolvedValue(undefined)
    msg.success.mockReset()
    msg.error.mockReset()
  })

  it('open 后展示偏好项，Tauri 环境回填当前网关地址', async () => {
    const wrapper = mountDialog()
    expect(wrapper.findComponent({ name: 'ElDialog' }).props('modelValue')).toBe(false)

    open(wrapper)
    await nextTick()

    expect(wrapper.findComponent({ name: 'ElDialog' }).props('modelValue')).toBe(true)
    const input = wrapper.find('.url-input').element as HTMLInputElement
    expect(input.value).toBe('http://192.168.1.8:9999')
    expect(input.disabled).toBe(false)
    expect(wrapper.text()).toContain('主题')
    expect(wrapper.text()).toContain('侧边栏')
    wrapper.unmount()
  })

  it('非 Tauri 环境：输入框禁用、回填默认地址并提示仅桌面端可配置', async () => {
    env.tauri = false
    const wrapper = mountDialog()
    open(wrapper)
    await nextTick()

    const input = wrapper.find('.url-input').element as HTMLInputElement
    expect(input.value).toBe('http://localhost:9999')
    expect(input.disabled).toBe(true)
    expect(wrapper.text()).toContain('仅 Tauri 桌面环境可配置')
    wrapper.unmount()
  })

  it('切换亮/暗色调用 setTheme；非法主题值被忽略', async () => {
    const wrapper = mountDialog()
    open(wrapper)

    await wrapper.find('.theme-light').trigger('click')
    expect(appState.setTheme).toHaveBeenLastCalledWith('light')
    await wrapper.find('.theme-dark').trigger('click')
    expect(appState.setTheme).toHaveBeenLastCalledWith('dark')
    await wrapper.find('.theme-ink').trigger('click')
    expect(appState.setTheme).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('侧边栏开关按目标状态切换', async () => {
    const wrapper = mountDialog()
    open(wrapper)

    // 当前为展开(false)，开关会请求折叠(true)，触发一次 toggle
    await wrapper.find('.switch-stub').trigger('click')
    expect(appState.toggleSidebar).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('保存服务器地址成功：调用 setApiBaseUrl 并提示成功', async () => {
    const wrapper = mountDialog()
    open(wrapper)
    await wrapper.find('.save-btn, .btn-stub').trigger('click')
    await flushPromises()

    expect(server.set).toHaveBeenCalledWith('http://192.168.1.8:9999')
    expect(msg.success).toHaveBeenCalledWith('服务器地址已保存')
    expect(msg.error).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('保存服务器地址失败：提示错误原因，按钮恢复可用', async () => {
    server.set.mockRejectedValueOnce(new Error('无效的服务器地址'))
    const wrapper = mountDialog()
    open(wrapper)
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()

    expect(msg.error).toHaveBeenCalledWith('无效的服务器地址')
    expect(msg.success).not.toHaveBeenCalled()
    expect(wrapper.find('.btn-stub').text()).toContain('保存')
    wrapper.unmount()
  })
})
