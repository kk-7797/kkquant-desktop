/**
 * 策略开发页（列表形态）测试。锁三条产品口径：
 * 1. 列表只讲策略：名称 / 状态 / 版本，不再是代码编辑器 + 参数面板那套；
 * 2. 只有「已发布」（verified）能启动运行，草稿行按钮必须是禁用的；
 * 3. 运行中的策略给「去运行页」，不给重复启动。
 */
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

// vi.mock 的工厂会被提升到文件顶部执行，工厂里引用 pushMock 必须先用 vi.hoisted 建，
// 否则会碰到 TDZ（Cannot access 'pushMock' before initialization）
const { pushMock } = vi.hoisted(() => ({ pushMock: vi.fn() }))

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
  // StrategyDev 的依赖链会经 api/base 触发 @/router 的 createRouter()：
  // 只 mock useRouter 会在模块导入阶段直接抛 "No createRouter export"
  createRouter: () => ({
    push: pushMock,
    replace: vi.fn(),
    beforeEach: vi.fn(),
    afterEach: vi.fn(),
    onError: vi.fn(),
    addRoute: vi.fn(),
    getRoutes: () => [],
    resolve: () => ({ href: '/' }),
  }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({}),
}))

vi.mock('@/router', () => ({
  default: { push: pushMock, replace: vi.fn(), beforeEach: vi.fn(), afterEach: vi.fn() },
  router: { push: pushMock, replace: vi.fn(), beforeEach: vi.fn(), afterEach: vi.fn() },
}))

const listLocalStrategies = vi.fn()
const getLocalStrategyDetail = vi.fn()

vi.mock('@/api/modules/local', () => ({
  LocalDraftClarifyError: class LocalDraftClarifyError extends Error {},
  listLocalStrategies: (...a: unknown[]) => listLocalStrategies(...a),
  getLocalStrategyDetail: (...a: unknown[]) => getLocalStrategyDetail(...a),
  deleteLocalStrategy: vi.fn(),
  transitionLocalStrategy: vi.fn(),
  draftLocalStrategy: vi.fn(),
  saveLocalStrategyDraft: vi.fn(),
  rollbackLocalStrategy: vi.fn(),
  unlinkLocalStrategyFromCloud: vi.fn(),
  uploadLocalStrategyToCloud: vi.fn(),
}))

// 在线模式会顺手读云端策略：mock 掉，避免单测真的去打网关
vi.mock('@/api/modules/quant', () => ({
  getStrategyList: vi.fn().mockResolvedValue({ data: { data: { records: [] } } }),
}))

import StrategyDev from '@/views/agent/StrategyDev.vue'
import { useUserStore } from '@/stores/user'

function strategy(overrides: Record<string, unknown> = {}) {
  return {
    id: 's-1',
    name: '20 日均线金叉',
    description: '',
    status: 'draft',
    version: 1,
    explanation: '赌均线金叉后延续',
    tags: ['local-ai'],
    source: 'octap',
    created_at: '2026-11-18T09:00:00',
    updated_at: '2026-11-18T09:10:00',
    params: { assumptions: { symbol: '600000' } },
    code: 'def generate_signal(df, params):\n    return 0',
    ...overrides,
  }
}

function buttonsOf(rowIndex: number) {
  return wrapper.findAll('.el-table__row')[rowIndex].findAll('button')
}

/** B11：次要操作收进 el-dropdown，点开后菜单项 teleport 到 body */
async function openMoreMenu(rowIndex: number) {
  const more = buttonsOf(rowIndex).find((b) => b.text() === '···')
  expect(more, '该行要有「···」更多操作按钮').toBeTruthy()
  await more!.trigger('click')
  await flushPromises()
}

function dropdownItems(): string[] {
  return Array.from(document.querySelectorAll('.el-dropdown-menu__item')).map((el) =>
    (el.textContent || '').trim()
  )
}

let wrapper: ReturnType<typeof mount>

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  listLocalStrategies.mockResolvedValue({
    count: 3,
    items: [
      strategy({ id: 's-1', name: '草稿策略', status: 'draft' }),
      strategy({ id: 's-2', name: '已发布策略', status: 'verified', version: 2 }),
      strategy({ id: 's-3', name: '运行中策略', status: 'simulating' }),
    ],
  })
})

function mountPage() {
  wrapper = mount(StrategyDev, { global: { plugins: [ElementPlus] } })
  return wrapper
}

describe('策略开发 · 策略列表', () => {
  it('按列表形态展示策略与状态', async () => {
    mountPage()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('草稿策略')
    expect(text).toContain('已发布策略')
    expect(text).toContain('草稿（未发布）')
    expect(text).toContain('已发布')
    expect(text).toContain('模拟运行中')
    // 不再是代码编辑器：页面上没有代码块
    expect(wrapper.find('pre.sd-code').exists()).toBe(false)
    wrapper.unmount()
  })

  it('草稿不可启动运行，已发布才可启动', async () => {
    mountPage()
    await flushPromises()

    const draftButtons = buttonsOf(0).map((b) => b.text())
    expect(draftButtons, '草稿行不给启动运行').not.toContain('启动运行')
    expect(draftButtons, '草稿行直接摆「发布」按钮').toContain('发布')

    const publishedButtons = buttonsOf(1)
    const publishedRun = publishedButtons.find((b) => b.text() === '启动运行')
    expect(publishedRun, '已发布行要给启动运行').toBeTruthy()
    expect(publishedRun!.attributes('disabled')).toBeUndefined()
    wrapper.unmount()
  })

  it('运行中的策略给「去运行页」，不给重复启动', async () => {
    mountPage()
    await flushPromises()

    const runningText = buttonsOf(2).map((b) => b.text())
    expect(runningText).toContain('去运行页')
    expect(runningText).not.toContain('启动运行')
    wrapper.unmount()
  })

  it('草稿给「发布」，已发布给「撤回发布」', async () => {
    mountPage()
    await flushPromises()

    // 「发布」已从 ··· 菜单提到行内主按钮，草稿行直接可见
    expect(buttonsOf(0).map((b) => b.text())).toContain('发布')
    await openMoreMenu(0)
    expect(dropdownItems()).not.toContain('发布')
    await openMoreMenu(1)
    expect(dropdownItems()).toContain('撤回发布')
    wrapper.unmount()
  })

  it('「···」菜单提供键盘可达的详情与删除入口', async () => {
    mountPage()
    await flushPromises()

    await openMoreMenu(0)
    const items = dropdownItems()
    expect(items).toContain('详情')
    expect(items).toContain('删除')
    // 菜单项渲染为 role=menuitem，而非无语义的 div
    expect(document.querySelector('[role="menuitem"]')).toBeTruthy()
    wrapper.unmount()
  })

  it('在线模式仍读本机策略：转存/取消转存入口不能消失', async () => {
    // 回归：曾经在线模式把本机库整个跳过，策略页只剩云端只读表，
    // 而"转存/取消转存"又要求在线模式 → 功能在界面上彻底找不到。
    const user = useUserStore()
    user.sessionMode = 'ONLINE'
    user.token = 'test-token'

    mountPage()
    await flushPromises()

    const text = wrapper.text()
    expect(text).toContain('本机策略')
    expect(text).toContain('草稿策略')
    expect(listLocalStrategies).toHaveBeenCalled()
    wrapper.unmount()
  })
})
