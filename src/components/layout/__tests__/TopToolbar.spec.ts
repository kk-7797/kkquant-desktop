import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const appState = vi.hoisted(() => ({ theme: 'light', setTheme: vi.fn() }))
const userState = vi.hoisted(() => ({ nickname: 'Alice', username: 'alice', resetToken: vi.fn() }))
const desktopState = vi.hoisted(() => ({ updateInfo: { available: false, version: '' } }))
const routerPush = vi.hoisted(() => vi.fn())
const logoutApi = vi.hoisted(() => vi.fn())
const elMsg = vi.hoisted(() => ({ success: vi.fn() }))
const paletteOpen = vi.hoisted(() => vi.fn())
const openPrefs = vi.hoisted(() => vi.fn())
const openUpdate = vi.hoisted(() => vi.fn())

vi.mock('@/stores/app', () => ({ useAppStore: () => appState }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))
vi.mock('@/stores/desktop', () => ({ useDesktopStore: () => desktopState }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: routerPush }) }))
vi.mock('@/api/auth', () => ({ logout: logoutApi }))
vi.mock('element-plus', () => ({ ElMessage: elMsg }))
vi.mock('@/composables/useCommandPalette', () => ({ useCommandPalette: () => ({ open: paletteOpen }) }))

import TopToolbar from '../TopToolbar.vue'

const stubs = {
  'el-dropdown': { name: 'ElDropdown', emits: ['command'], template: '<div class="dropdown-stub"><slot /><slot name="dropdown" /></div>' },
  'el-dropdown-menu': { template: '<div><slot /></div>' },
  'el-dropdown-item': { props: ['command', 'divided'], template: '<button class="dropdown-item-stub"><slot /></button>' },
  'el-avatar': { template: '<span class="avatar-stub"><slot /></span>' },
  GlobalSearchDialog: { template: '<div class="search-dialog-stub" />' },
  PreferencesDialog: { setup: () => ({ open: openPrefs }), template: '<div class="prefs-stub" />' },
  UpdateDialog: { setup: () => ({ open: openUpdate }), template: '<div class="update-stub" />' },
}

function mountToolbar() {
  return mount(TopToolbar, { global: { stubs } })
}

describe('TopToolbar 顶部工具条', () => {
  beforeEach(() => {
    appState.theme = 'light'
    appState.setTheme.mockReset()
    userState.nickname = 'Alice'
    userState.username = 'alice'
    userState.resetToken.mockReset()
    routerPush.mockReset().mockResolvedValue(undefined)
    logoutApi.mockReset().mockResolvedValue(undefined)
    elMsg.success.mockReset()
    paletteOpen.mockReset()
    openPrefs.mockReset()
    openUpdate.mockReset()
  })

  it('优先展示昵称，头像取首字母大写', () => {
    const wrapper = mountToolbar()
    expect(wrapper.find('.user-name').text()).toBe('Alice')
    expect(wrapper.find('.avatar-stub').text()).toBe('A')
    wrapper.unmount()
  })

  it('缺昵称时回退用户名，头像取用户名首字母大写', () => {
    userState.nickname = ''
    const wrapper = mountToolbar()
    expect(wrapper.find('.user-name').text()).toBe('alice')
    expect(wrapper.find('.avatar-stub').text()).toBe('A')
    wrapper.unmount()
  })

  it('亮色主题点击切换为暗色，暗色点击切换为亮色', async () => {
    const wrapper = mountToolbar()
    await wrapper.find('.theme-toggle-btn').trigger('click')
    expect(appState.setTheme).toHaveBeenCalledWith('dark')

    appState.theme = 'dark'
    await wrapper.find('.theme-toggle-btn').trigger('click')
    expect(appState.setTheme).toHaveBeenCalledWith('light')
    wrapper.unmount()
  })

  it('搜索按钮打开命令面板', async () => {
    const wrapper = mountToolbar()
    await wrapper.find('.search-btn').trigger('click')
    expect(paletteOpen).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('退出登录命令：调用登出接口、清 token、提示并回模式选择页', async () => {
    const wrapper = mountToolbar()
    const dropdown = wrapper.findComponent({ name: 'ElDropdown' })
    await dropdown.vm.$emit('command', 'logout')
    await flushPromises()

    expect(logoutApi).toHaveBeenCalledTimes(1)
    expect(userState.resetToken).toHaveBeenCalledTimes(1)
    expect(elMsg.success).toHaveBeenCalledWith('已退出登录')
    expect(routerPush).toHaveBeenCalledWith('/login-entry')
    wrapper.unmount()
  })

  it('偏好设置命令打开偏好弹窗，检查更新命令打开更新弹窗', async () => {
    const wrapper = mountToolbar()
    const dropdown = wrapper.findComponent({ name: 'ElDropdown' })

    await dropdown.vm.$emit('command', 'preferences')
    expect(openPrefs).toHaveBeenCalledTimes(1)

    await dropdown.vm.$emit('command', 'update')
    expect(openUpdate).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
