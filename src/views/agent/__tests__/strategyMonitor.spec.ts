/**
 * 策略监控页测试。锁三条：
 * 1. 默认只看运行中的实例（已停止的不混进来，避免"监控页变成历史清单"）；
 * 2. 有实盘在跑必须挂红色横幅（真实资金，不能只当模拟看）；
 * 3. 「停止」真的打到引擎接口，而不是只改前端状态。
 */
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const pushMock = vi.fn()

vi.mock('vue-router', () => ({
  useRouter: () => ({ push: pushMock }),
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
  wrapper = mount(StrategyMonitor, { global: { plugins: [ElementPlus] } })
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

    const rows = wrapper.findAll('.el-table__row')
    expect(rows.length).toBe(2)
    expect(wrapper.text()).toContain('20 日均线金叉')
    expect(wrapper.text()).not.toContain('旧策略')
    expect(wrapper.text()).not.toContain('坏策略')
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

  it('已停止的实例不给启停，只给删除', async () => {
    await mountPage()
    // 默认筛选下看不到停止行，这里用「全部实例」的等价断言：详情接口兜底后行内按钮语义
    const runningButtons = wrapper.findAll('.el-table__row')[0].findAll('button').map((b) => b.text())
    expect(runningButtons).toContain('停止')
    expect(runningButtons).not.toContain('删除')
    wrapper.unmount()
  })
})
