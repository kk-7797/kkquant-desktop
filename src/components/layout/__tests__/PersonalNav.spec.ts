import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import type { ActivityItem } from '@/config/activities'

const appState = vi.hoisted(() => ({ sidebarCollapsed: false, toggleSidebar: vi.fn() }))
const userState = vi.hoisted(() => ({ isStandalone: false }))
const routerPush = vi.hoisted(() => vi.fn())
const lockedMap = vi.hoisted(() => ({ account: { name: '我的', reason: '需要账号身份' } }))
const trustApi = vi.hoisted(() => vi.fn())
const adviceApi = vi.hoisted(() => vi.fn())
const alertsApi = vi.hoisted(() => vi.fn())
const unreadApi = vi.hoisted(() => vi.fn())
const elMsg = vi.hoisted(() => ({ info: vi.fn() }))

vi.mock('@/stores/app', () => ({ useAppStore: () => appState }))
vi.mock('@/stores/user', () => ({ useUserStore: () => userState }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: routerPush }) }))
vi.mock('@/config/capabilities', () => ({ navLockedActivities: () => lockedMap }))
vi.mock('@/api/modules/local', () => ({
  getLocalTrust: trustApi,
  listLocalAdvice: adviceApi,
  listLocalAlerts: alertsApi,
}))
vi.mock('@/api/modules/notice', () => ({ getUnreadCount: unreadApi }))
vi.mock('element-plus', () => ({ ElMessage: elMsg }))
vi.mock('@/utils/storage', () => ({ secureStorage: { get: () => null, set: vi.fn(), remove: vi.fn() } }))
vi.mock('@/utils/tradingTheme', () => ({ applyTradingModeTheme: vi.fn() }))

import { useTradingModeStore } from '@/stores/trading-mode'
import PersonalNav from '../PersonalNav.vue'

const activities: ActivityItem[] = [
  { id: 'workbench', label: '工作台', icon: 'HomeFilled', order: 1, shortcut: 'Alt+1' },
  { id: 'research', label: '投研', icon: 'Search', order: 2, shortcut: 'Alt+2' },
  { id: 'account', label: '我的', icon: 'User', order: 9, shortcut: 'Alt+9' },
]

const stubs = { NavGlyph: { template: '<span class="glyph-stub" />' } }

function mountNav(props: Record<string, unknown> = {}, pre?: (store: ReturnType<typeof useTradingModeStore>) => void) {
  const pinia = createPinia()
  setActivePinia(pinia)
  const store = useTradingModeStore()
  pre?.(store)
  return mount(PersonalNav, {
    props: { activities, activeId: 'workbench', ...props } as never,
    global: { plugins: [pinia], stubs },
  })
}

describe('PersonalNav 个人端侧边导航', () => {
  beforeEach(() => {
    appState.sidebarCollapsed = false
    appState.toggleSidebar.mockReset()
    userState.isStandalone = false
    routerPush.mockReset().mockResolvedValue(undefined)
    elMsg.info.mockReset()
    trustApi.mockReset().mockResolvedValue({
      current_level: 'L2', target_level: 'L3', days_elapsed: 5, days_needed: 10,
      samples: 12, samples_needed: 20, blockers: [],
    })
    adviceApi.mockReset().mockResolvedValue({ count: 3 })
    alertsApi.mockReset().mockResolvedValue({ count: 2 })
    unreadApi.mockReset().mockResolvedValue({ data: { data: 7 } })
  })

  it('渲染全部菜单项，当前项高亮', () => {
    const wrapper = mountNav()
    const items = wrapper.findAll('.pn-item:not(.pn-notice)')
    expect(items).toHaveLength(3)
    expect(items[0].classes()).toContain('active')
    expect(items[1].classes()).not.toContain('active')
    wrapper.unmount()
  })

  it('点击非锁定项抛出 select 事件', async () => {
    const wrapper = mountNav()
    await wrapper.findAll('.pn-item:not(.pn-notice)')[1].trigger('click')
    expect(wrapper.emitted('select')).toEqual([['research']])
    wrapper.unmount()
  })

  it('锁定项灰显并标「需在线」，点击只提示原因不导航', async () => {
    const wrapper = mountNav()
    const account = wrapper.findAll('.pn-item:not(.pn-notice)').find((el) => el.text().includes('我的'))!
    expect(account.classes()).toContain('locked')
    expect(account.text()).toContain('需在线')
    await account.trigger('click')
    expect(elMsg.info).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('select')).toBeUndefined()
    wrapper.unmount()
  })

  it('折叠态加 collapsed 类，点击折叠按钮切换侧栏', async () => {
    appState.sidebarCollapsed = true
    const wrapper = mountNav()
    expect(wrapper.find('.personal-nav').classes()).toContain('collapsed')
    await wrapper.find('.pn-collapse').trigger('click')
    expect(appState.toggleSidebar).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('通知按钮跳转通知中心', async () => {
    const wrapper = mountNav()
    await wrapper.find('.pn-notice').trigger('click')
    expect(routerPush).toHaveBeenCalledWith('/notice')
    wrapper.unmount()
  })

  it('工作台徽标显示待处理建议数，通知徽标为告警与未读通知之和', async () => {
    const wrapper = mountNav()
    await flushPromises()
    const workbench = wrapper.findAll('.pn-item:not(.pn-notice)')[0]
    expect(workbench.find('.pn-badge').text()).toBe('3')
    expect(wrapper.find('.pn-notice .pn-badge').text()).toBe('9')
    wrapper.unmount()
  })

  it('通知徽标超过 99 截断为 99+', async () => {
    alertsApi.mockResolvedValue({ count: 2 })
    unreadApi.mockResolvedValue({ data: { data: 98 } })
    const wrapper = mountNav()
    await flushPromises()
    expect(wrapper.find('.pn-notice .pn-badge').text()).toBe('99+')
    wrapper.unmount()
  })

  it('信任卡展示等级、进度与缺口说明', async () => {
    const wrapper = mountNav()
    await flushPromises()
    const trust = wrapper.find('.pn-trust')
    expect(trust.exists()).toBe(true)
    expect(trust.text()).toContain('L2 建议')
    expect(trust.text()).toContain('距 L3 还差 5 个交易日')
    expect(trust.text()).toContain('建议样本 12 / 20')
    wrapper.unmount()
  })

  it('实盘态不拉信任等级、不展示信任卡，也不拉待处理建议', async () => {
    const wrapper = mountNav({}, (store) => { store.mode = 'LIVE' })
    await flushPromises()
    expect(trustApi).not.toHaveBeenCalled()
    expect(adviceApi).not.toHaveBeenCalled()
    expect(wrapper.find('.pn-trust').exists()).toBe(false)
    wrapper.unmount()
  })

  it('单机模式不拉云端未读数', async () => {
    userState.isStandalone = true
    const wrapper = mountNav()
    await flushPromises()
    expect(unreadApi).not.toHaveBeenCalled()
    expect(alertsApi).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
