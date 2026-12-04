/**
 * 个人端外壳组件测试：状态条与左导航。
 *
 * 这里不追求像素级截图，只锁两件在真机上最容易出错的事：
 * 1. 状态条在行情不可用时只出文字、不出数字；
 * 2. 左导航能把六项与通知徽标渲染出来（模板里 computed/props 接错就会炸）。
 */
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

// vi.mock 的工厂会被提升到文件顶部执行，里面引用的变量必须用 vi.hoisted 先建，
// 否则工厂在模块导入时就碰到 TDZ（"Cannot access 'pushMock' before initialization"）。
const { pushMock, getUnreadCountMock } = vi.hoisted(() => ({
  pushMock: vi.fn(),
  getUnreadCountMock: vi.fn(),
}))

// 只 mock 掉组件自己用的 useRouter 是不够的：组件 → api/modules/local → api/base
// → @/router，而 @/router 在模块加载期就 `createRouter()` 建实例，缺 createRouter
// 会在 **导入阶段** 抛错，整套用例一条都跑不起来。
// 所以这里把 '@/' 侧的两个隐式依赖也一起钉住：@/router 给个最小替身，
// 通知 API 直接替身（徽标断言要的是确定值，不该走真实 axios）。
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ path: '/workbench', query: {} }),
  createRouter: () => ({ push: pushMock, beforeEach: vi.fn(), replace: vi.fn() }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({}),
}))

vi.mock('@/router', () => ({
  default: { push: pushMock, replace: vi.fn(), beforeEach: vi.fn(), currentRoute: { value: { path: '/' } } },
  router: { push: pushMock, replace: vi.fn(), beforeEach: vi.fn() },
}))

vi.mock('@/api/modules/notice', () => ({
  getUnreadCount: (...args: unknown[]) => getUnreadCountMock(...args),
}))

const getLocalHealth = vi.fn()
const getLocalTrust = vi.fn()
const listLocalAdvice = vi.fn()
const listLocalAlerts = vi.fn()

vi.mock('@/api/modules/local', () => ({
  getLocalHealth: (...args: unknown[]) => getLocalHealth(...args),
  getLocalTrust: (...args: unknown[]) => getLocalTrust(...args),
  listLocalAdvice: (...args: unknown[]) => listLocalAdvice(...args),
  listLocalAlerts: (...args: unknown[]) => listLocalAlerts(...args),
}))

import PersonalStatusBar from '@/views/agent/components/PersonalStatusBar.vue'
import PersonalNav from '@/components/layout/PersonalNav.vue'
import { useAppStore } from '@/stores/app'
import { PERSONAL_ACTIVITY_CONFIGS } from '@/config/activities'

const stubs = {
  'el-icon': { template: '<span class="stub-icon"><slot /></span>' },
  'el-button': { template: '<button><slot /></button>' },
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.clearAllMocks()
  // 组件是直接 mount 的（没走 use(pinia)）：状态条内部会挂 TradingModeSwitch 等
  // 用 store 的子组件，没有 active pinia 会在 setup 里抛 getActivePinia 错误。
  setActivePinia(createPinia())
  // 真实 useRouter().push 返回 Promise，组件里 .catch 兜底依赖它
  pushMock.mockReturnValue(Promise.resolve())
  // 通知未读默认 0：徽标断言只算本机告警数，避免被企业通知的随机返回值带偏
  getUnreadCountMock.mockResolvedValue({ data: { data: 0 } })
})

afterEach(() => {
  vi.useRealTimers()
})

describe('PersonalStatusBar', () => {
  it('行情不可用时只显示"不可用"，不显示任何价格', async () => {
    getLocalHealth.mockResolvedValue({
      ok: true,
      market: { online: false, error: 'kkdate 不可达（未安装/未启动）' },
      trader: { online: false, sessions: [] },
    })
    getLocalTrust.mockResolvedValue({
      current_level: 'L2',
      target_level: 'L3',
      dry_run: true,
      days_elapsed: 0,
      days_needed: 14,
      win_rate: 0,
      win_rate_needed: 55,
      samples: 0,
      samples_needed: 20,
      incidents: 0,
      can_upgrade: false,
      blockers: ['运行时长 0 天，需 ≥ 14 天'],
    })

    const wrapper = mount(PersonalStatusBar, { global: { stubs } })
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('行情不可用')
    expect(text).toContain('KKTrade 未就绪')
    expect(text).toContain('L2 → L3')
    // 没有价格：不出现小数/货币数字（时间 HH:MM:SS 允许）
    expect(text).not.toMatch(/¥|￥|\d+\.\d/)
    wrapper.unmount()
  })

  it('引擎读不到时显示"本机引擎未连接"并给出原因', async () => {
    getLocalHealth.mockRejectedValue(new Error('本机量化引擎（quant-desk）未连接'))
    getLocalTrust.mockRejectedValue(new Error('offline'))

    const wrapper = mount(PersonalStatusBar, { global: { stubs } })
    await flushPromises()

    // 冷启动 30s 宽限期内，状态条先说「启动中」，不把用户赶去改环境设置
    expect(wrapper.text()).toContain('引擎启动中…')
    expect(wrapper.text()).not.toContain('状态刷新失败')
    wrapper.unmount()
  })

  it('状态项不是死文字：行情/通道去渠道管理，信任去工作台', async () => {
    getLocalHealth.mockResolvedValue({
      ok: true,
      market: { online: false, error: 'kkdate 不可达' },
      trader: { online: false, sessions: [] },
    })
    getLocalTrust.mockResolvedValue({ current_level: 'L2', target_level: 'L3', blockers: [] })

    const wrapper = mount(PersonalStatusBar, { global: { stubs } })
    await flushPromises()

    const buttons = wrapper.findAll('button.as-link')
    expect(buttons.length).toBeGreaterThanOrEqual(3)

    const marketBtn = buttons.find((b) => b.text().includes('行情不可用'))
    const channelBtn = buttons.find((b) => b.text().includes('KKTrade'))
    const trustBtn = buttons.find((b) => b.text().includes('信任'))
    expect(marketBtn && channelBtn && trustBtn).toBeTruthy()

    await marketBtn!.trigger('click')
    await channelBtn!.trigger('click')
    await trustBtn!.trigger('click')

    // 行情和通道都落到渠道管理（两个阻断原因在同一页），信任落到工作台看缺口
    expect(pushMock).toHaveBeenCalledWith('/agent/channels')
    expect(pushMock.mock.calls.filter((c) => c[0] === '/agent/channels')).toHaveLength(2)
    // 工作台是顶级路由 /workbench，不是 /agent/workbench（写错会被 .catch 吞掉，点了没反应）
    expect(pushMock).toHaveBeenCalledWith('/workbench')
    wrapper.unmount()
  })

  it('「状态刷新失败」点一下会重新检测，不是死按钮', async () => {
    getLocalHealth.mockRejectedValue(new Error('ECONNREFUSED'))
    getLocalTrust.mockRejectedValue(new Error('offline'))

    const wrapper = mount(PersonalStatusBar, { global: { stubs } })
    // 越过 30s 冷启动宽限期：宽限期后才会把 "未连接" 当故障并给出重试入口
    vi.advanceTimersByTime(31_000)
    await flushPromises()

    const retryBtn = wrapper.findAll('button.as-link').find((b) => b.text().includes('状态刷新失败'))
    expect(retryBtn).toBeTruthy()

    const before = getLocalHealth.mock.calls.length
    await retryBtn!.trigger('click')
    await flushPromises()
    expect(getLocalHealth.mock.calls.length).toBeGreaterThan(before)
    wrapper.unmount()
  })
})

describe('PersonalNav', () => {
  it('渲染六项导航与通知入口，并显示待处理建议徽标', async () => {
    listLocalAdvice.mockResolvedValue({ count: 3, items: [] })
    listLocalAlerts.mockResolvedValue({ count: 2, items: [] })

    const wrapper = mount(PersonalNav, {
      props: {
        activities: PERSONAL_ACTIVITY_CONFIGS,
        activeId: 'workbench',
      },
      global: { stubs },
    })
    await flushPromises()

    const text = wrapper.text()
    for (const item of PERSONAL_ACTIVITY_CONFIGS) {
      expect(text).toContain(item.label)
    }
    expect(text).toContain('通知')
    expect(wrapper.findAll('.pn-badge').map((n) => n.text())).toEqual(['3', '2'])
    // demo 同款线性图标：每项一枚 SVG，不再走 Element Plus 实心图标
    expect(wrapper.findAll('.nav-glyph').length).toBe(PERSONAL_ACTIVITY_CONFIGS.length + 1)

    await wrapper.find('.pn-notice').trigger('click')
    expect(pushMock).toHaveBeenCalledWith('/notice')
    wrapper.unmount()
  })

  it('引擎离线时徽标为空而不是报错', async () => {
    listLocalAdvice.mockRejectedValue(new Error('offline'))
    listLocalAlerts.mockRejectedValue(new Error('offline'))

    const wrapper = mount(PersonalNav, {
      props: { activities: PERSONAL_ACTIVITY_CONFIGS, activeId: 'strategy' },
      global: { stubs },
    })
    await flushPromises()

    expect(wrapper.findAll('.pn-badge')).toHaveLength(0)
    wrapper.unmount()
  })

  it('偏好设置里的折叠开关会真正折叠左导航', async () => {
    listLocalAdvice.mockResolvedValue({ count: 0, items: [] })
    listLocalAlerts.mockResolvedValue({ count: 0, items: [] })
    const app = useAppStore()

    const wrapper = mount(PersonalNav, {
      props: { activities: PERSONAL_ACTIVITY_CONFIGS, activeId: 'workbench' },
      global: { stubs },
    })
    await flushPromises()
    expect(wrapper.classes()).not.toContain('collapsed')

    app.toggleSidebar()
    await flushPromises()
    expect(app.sidebarCollapsed).toBe(true)
    expect(wrapper.classes()).toContain('collapsed')

    // 侧栏自身也给了一个展开按钮，避免折叠后只能回设置页
    await wrapper.find('.pn-collapse').trigger('click')
    await flushPromises()
    expect(app.sidebarCollapsed).toBe(false)
    wrapper.unmount()
  })
})

