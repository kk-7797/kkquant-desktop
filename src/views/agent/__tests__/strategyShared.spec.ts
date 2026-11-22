/**
 * 共享策略库（在线模式）测试。锁三条口径：
 * 1. 共享库行必须和本机库分开列，只读不冒充本机；
 * 2. 「详情」打开只读弹窗，展示共享库原始记录；
 * 3. 「复现回测」必须走同族模板 + 共享参数，结果里写明“不等于原实现”。
 */
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: vi.fn() }),
  createRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
    beforeEach: vi.fn(),
    afterEach: vi.fn(),
    onError: vi.fn(),
    addRoute: vi.fn(),
    getRoutes: () => [],
    resolve: () => ({ href: '/' })
  }),
  createWebHistory: () => ({}),
  createWebHashHistory: () => ({})
}))

vi.mock('@/router', () => ({
  default: { push: vi.fn(), replace: vi.fn(), beforeEach: vi.fn(), afterEach: vi.fn() },
  router: { push: vi.fn(), replace: vi.fn(), beforeEach: vi.fn(), afterEach: vi.fn() }
}))

const listLibraryStrategies = vi.fn()
const generateLocalStrategy = vi.fn()

vi.mock('@/api/modules/local', () => ({
  LocalDraftClarifyError: class LocalDraftClarifyError extends Error {},
  listLocalStrategies: vi.fn(),
  generateLocalStrategy: (...a: unknown[]) => generateLocalStrategy(...a),
  getLocalStrategyDetail: vi.fn(),
  deleteLocalStrategy: vi.fn(),
  transitionLocalStrategy: vi.fn(),
  draftLocalStrategy: vi.fn(),
  saveLocalStrategyDraft: vi.fn(),
  rollbackLocalStrategy: vi.fn()
}))

vi.mock('@/api/modules/strategy-library', () => ({
  listLibraryStrategies: (...a: unknown[]) => listLibraryStrategies(...a),
  // 均线族可映射，其余族返回 null（不允许拿别的策略冒充）
  mapSharedToLocalTemplate: (row: { name: string }) =>
    row.name.includes('均线')
      ? {
          template: 'sma_cross',
          params: { fast: 5, slow: 20 },
          note: '按本机「均线交叉」模板复现，结果不等于原实现。'
        }
      : null,
  templateLabel: (template: string) => (template === 'sma_cross' ? '均线交叉' : '模板')
}))

import StrategyDev from '@/views/agent/StrategyDev.vue'

const localStrategy = {
  id: 's-1',
  name: '本机均线策略',
  description: '',
  status: 'draft',
  version: 1,
  explanation: '',
  tags: [],
  source: 'octap',
  created_at: '2026-11-18T09:00:00',
  updated_at: '2026-11-18T09:10:00',
  params: {},
  code: 'def generate_signal(df, params):\n    return 0'
}

beforeEach(() => {
  vi.clearAllMocks()
  setActivePinia(createPinia())
  listLibraryStrategies.mockResolvedValue({
    items: [
      { key: 'local:s-1', origin: 'local', name: localStrategy.name, local: localStrategy },
      {
        key: 'cloud:1',
        origin: 'shared',
        name: '示例双均线策略',
        status: 'PUBLISHED',
        version: 2,
        createdAt: '2026-11-22 05:58:20',
        description: '示例双均线策略，用于实盘测试',
        raw: { strategyCode: 'sma_cross', pythonClass: 'SmaCross' }
      }
    ],
    errors: [],
    sharedLocked: false
  })
  generateLocalStrategy.mockResolvedValue({
    ok: true,
    strategy: { id: 's-repro', name: '共享复现 · 示例双均线策略' },
    backtest: {
      strategy: 'sma_cross',
      bars: 500,
      initial_cash: 100000,
      final_value: 98878,
      pnl: -1122,
      return_pct: -1.1218,
      max_drawdown_pct: 31.7947,
      trades: { total: 15, won: 3, lost: 12, win_rate: 20 }
    }
  })
})

function mountPage() {
  return mount(StrategyDev, { attachTo: document.body, global: { plugins: [ElementPlus] } })
}

function sharedRow(wrapper: ReturnType<typeof mountPage>) {
  const rows = wrapper.findAll('.sd-shared .el-table__row')
  expect(rows.length).toBe(1)
  return rows[0]
}

describe('策略开发 · 共享策略库', () => {
  it('共享库与本机库分开列，共享行只读并给出两个入口', async () => {
    const wrapper = mountPage()
    await flushPromises()

    expect(wrapper.text()).toContain('共享策略库')
    expect(wrapper.text()).toContain('本机 1 份')
    expect(wrapper.text()).toContain('共享库 1 份')
    const buttons = sharedRow(wrapper).findAll('button').map((b) => b.text())
    expect(buttons).toContain('复现回测')
    expect(buttons).toContain('详情')
    expect(buttons).not.toContain('发布')
    wrapper.unmount()
  })

  it('「详情」打开只读弹窗并展示原始记录', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const detail = sharedRow(wrapper).findAll('button').find((b) => b.text() === '详情')
    await detail!.trigger('click')
    await flushPromises()

    const body = document.body.textContent || ''
    expect(body).toContain('共享策略详情（只读）')
    expect(body).toContain('sma_cross')
    expect(body).toContain('共享库 · 只读')
    wrapper.unmount()
  })

  it('「复现回测」走同族模板并展示本机回测指标', async () => {
    const wrapper = mountPage()
    await flushPromises()

    const repro = sharedRow(wrapper).findAll('button').find((b) => b.text() === '复现回测')
    await repro!.trigger('click')
    await flushPromises()

    const box = document.querySelector('.el-message-box')
    expect(box, '要先弹复现口径确认框').toBeTruthy()
    const confirm = Array.from(box!.querySelectorAll('button')).find((b) =>
      (b.textContent || '').includes('复现并回测')
    )
    expect(confirm).toBeTruthy()
    confirm!.click()
    await flushPromises()
    await flushPromises()

    expect(generateLocalStrategy).toHaveBeenCalledWith(
      expect.objectContaining({
        template: 'sma_cross',
        params: { fast: 5, slow: 20 },
        auto_backtest: true
      })
    )
    const body = document.body.textContent || ''
    expect(body).toContain('共享策略复现回测')
    expect(body).toContain('总收益')
    expect(body).toContain('-1.12%')
    wrapper.unmount()
  })
})
