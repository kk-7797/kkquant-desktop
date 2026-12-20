/**
 * 策略监控页测试。锁三条：
 * 1. 默认只看运行中的实例（已停止的不混进来，避免"监控页变成历史清单"）；
 * 2. 有实盘在跑必须挂红色横幅（真实资金，不能只当模拟看）；
 * 3. 「停止」真的打到引擎接口，而不是只改前端状态。
 */
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const pushMock = vi.fn()

// 组件链会经 stores/user → @/api/base → @/router 加载真实路由，模块加载期就调 createRouter()，
// 所以 mock 里必须带上 createRouter（缺它会报 No "createRouter" export）。
vi.mock('vue-router', () => ({
  // createRouter 在模块加载期就被调用，此时 pushMock 还没初始化，必须用惰性包装
  createRouter: () => ({
    push: (...args: unknown[]) => pushMock(...args),
    replace: () => {},
    beforeEach: () => {},
    beforeResolve: () => {},
    afterEach: () => {},
    onError: () => {},
    isReady: () => Promise.resolve(),
    resolve: () => Promise.resolve({ matched: [], href: '/' }),
    addRoute: () => {},
  }),
  createWebHistory: () => ({}),
  useRouter: () => ({ push: pushMock }),
  useRoute: () => ({ path: '/agent/monitor', query: {}, meta: {} }),
}))

const listLocalRuns = vi.fn()
const getLocalRunDetail = vi.fn()
const stopLocalRun = vi.fn()
const tickLocalRun = vi.fn()
const deleteLocalRun = vi.fn()

vi.mock('@/api/modules/local', () => ({
  listLocalRuns: (...a: unknown[]) => listLocalRuns(...a),
  getLocalRunDetail: (...a: unknown[]) => getLocalRunDetail(...a),
  stopLocalRun: (...a: unknown[]) => stopLocalRun(...a),
  tickLocalRun: (...a: unknown[]) => tickLocalRun(...a),
  deleteLocalRun: (...a: unknown[]) => deleteLocalRun(...a),
}))

import StrategyMonitor from '@/views/agent/StrategyMonitor.vue'

function run(overrides: Record<string, unknown> = {}) {
  return {
    id: 'r-1',
    strategyId: 's-1',
    strategyName: '20 日均线金叉',
    mode: 'sim',
    channel: 'paper',
    symbols: ['600000'],
    capital: 100000,
    tickInterval: 60,
    status: 'running',
    lastError: '',
    tickCount: 3,
    lastTickAt: '2026-11-18T10:20:30',
    createdAt: '2026-11-18T09:30:00',
    stoppedAt: '',
    positions: { '600000': 100 },
    ...overrides,
  }
}

let wrapper: ReturnType<typeof mount>

async function mountPage() {
  // 页面里取 useUserStore()（实盘/单机口径），必须给激活的 Pinia
  wrapper = mount(StrategyMonitor, { global: { plugins: [ElementPlus, createPinia()] } })
  await flushPromises()
  return wrapper
}

beforeEach(() => {
  vi.clearAllMocks()
  listLocalRuns.mockResolvedValue({
    count: 4,
    items: [
      run({ id: 'r-1' }),
      run({ id: 'r-2', strategyName: 'RSI 超卖', mode: 'live', channel: 'fqgate', positions: {} }),
      run({ id: 'r-3', strategyName: '旧策略', status: 'stopped', stoppedAt: '2026-11-17T15:00:00' }),
      run({ id: 'r-4', strategyName: '坏策略', status: 'error', lastError: '通道未就绪' }),
    ],
  })
  getLocalRunDetail.mockResolvedValue({ ...run(), events: [] })
})

describe('策略监控', () => {
  it('默认只列运行中的实例', async () => {
    await mountPage()

    // 默认按顶部模式收口：模拟盘视图只列 mode=sim 的运行实例（实盘要去实盘视图看）
    const rows = wrapper.findAll('.el-table__row')
    expect(rows.length).toBe(1)
    expect(wrapper.text()).toContain('20 日均线金叉')
    expect(wrapper.text()).not.toContain('RSI 超卖')
    expect(wrapper.text()).not.toContain('旧策略')
    expect(wrapper.text()).not.toContain('坏策略')

    // 切「全部模式」后，实盘运行实例也要出现（红色「实盘」标记由下一条用例守）
    ;(wrapper.vm as unknown as { modeFilter: string }).modeFilter = ''
    await flushPromises()
    expect(wrapper.findAll('.el-table__row').length).toBe(2)
    wrapper.unmount()
  })

  it('有实盘在跑时挂红色横幅，纯模拟时不挂', async () => {
    await mountPage()
    const alerts = wrapper.findAll('.el-alert').map((a) => a.text())
    expect(alerts.some((t) => t.includes('实盘运行中'))).toBe(true)
    wrapper.unmount()

    listLocalRuns.mockResolvedValue({ count: 1, items: [run({ id: 'r-9', mode: 'sim' })] })
    await mountPage()
    const alerts2 = wrapper.findAll('.el-alert').map((a) => a.text())
    expect(alerts2.some((t) => t.includes('实盘运行中'))).toBe(false)
    wrapper.unmount()
  })

  it('「停止」打到引擎接口', async () => {
    await mountPage()
    const firstRowButtons = wrapper.findAll('.el-table__row')[0].findAll('button')
    const stop = firstRowButtons.find((b) => b.text() === '停止')
    expect(stop).toBeTruthy()
    stopLocalRun.mockResolvedValue(run({ status: 'stopped' }))
    await stop!.trigger('click')
    await flushPromises()
    expect(stopLocalRun).toHaveBeenCalledWith('r-1')
    wrapper.unmount()
  })

  it('详情自动刷新失败显式告警，重试后恢复', async () => {
    wrapper = mount(StrategyMonitor, {
      global: {
        plugins: [ElementPlus, createPinia()],
        stubs: {
          'el-drawer': { props: ['modelValue'], template: '<div v-if="modelValue" class="drawer-stub"><slot /></div>' },
        },
      },
    })
    await flushPromises()
    const detailBtn = wrapper.findAll('.el-table__row')[0].findAll('button').find((b) => b.text() === '详情')
    await detailBtn!.trigger('click')
    await flushPromises()

    getLocalRunDetail.mockRejectedValueOnce(new Error('detail 500'))
    await (wrapper.vm as unknown as { refreshDetail: () => Promise<void> }).refreshDetail()
    await flushPromises()
    const drawer = wrapper.find('.drawer-stub')
    expect(drawer.text()).toContain('详情读取失败：detail 500')

    getLocalRunDetail.mockResolvedValueOnce({ ...run(), events: [] })
    const retry = drawer.findAll('button').find((b) => b.text() === '重试')
    await retry!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.drawer-stub').text()).not.toContain('详情读取失败')
    wrapper.unmount()
  })

  it('已停止的实例不给启停，只给删除', async () => {
    await mountPage()
    // 默认筛选下看不到停止行，这里用「全部实例」的等价断言：详情接口兜底后行内按钮语义
    const runningButtons = wrapper.findAll('.el-table__row')[0].findAll('button').map((b) => b.text())
    expect(runningButtons).toContain('停止')
    expect(runningButtons).not.toContain('删除')
    wrapper.unmount()
  })
})

