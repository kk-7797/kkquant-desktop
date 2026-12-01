import { beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, ref, type Ref } from 'vue'

const listStrategies = vi.fn()
const listBacktests = vi.fn()
const paperSummary = vi.fn()
const canGoLive = vi.fn()

vi.mock('@/api/modules/local', () => ({
  listLocalStrategies: (...args: unknown[]) => listStrategies(...args),
  listLocalStrategyBacktests: (...args: unknown[]) => listBacktests(...args),
  getLocalPaperSummaryTyped: () => paperSummary(),
  getLocalPaperCanGoLive: (...args: unknown[]) => canGoLive(...args),
  // useEngineStatus 在同模块导入，测试里不会启用轮询，但导出必须存在
  getLocalHealth: () => Promise.resolve(null),
  getLocalTrust: () => Promise.resolve(null),
  getLocalTradeChannels: () => Promise.resolve({ ok: true, channels: [] })
}))

const { useLifecycleSummary } = await import('./useLifecycleSummary')

interface EngineOverrides {
  online?: boolean
  marketOnline?: boolean
  sessions?: number
  channelsReady?: boolean
}

function makeEngine(overrides: EngineOverrides = {}) {
  const online = overrides.online !== false
  const marketOnline = overrides.marketOnline !== false
  const sessions = overrides.sessions ?? 0
  const health: Ref<any> = ref(
    online
      ? {
          ok: true,
          market: { online: marketOnline },
          trader: { online: sessions > 0, sessions: new Array(sessions).fill({}) }
        }
      : null
  )
  return {
    health,
    channels: ref(
      overrides.channelsReady
        ? [{ enablement: { ready: true } }]
        : [{ enablement: { ready: false, blockers: ['未绑定'] } }]
    ),
    engineError: ref(online ? '' : '本机引擎未响应'),
    warming: ref(false),
    detecting: ref(false),
    sessions: computed(() => (health.value?.trader?.sessions?.length ?? 0) as number)
  }
}

function published(id = 's1') {
  return { id, name: id, status: 'verified' }
}

function draft(id = 'd1') {
  return { id, name: id, status: 'draft' }
}

function setup(engine = makeEngine()) {
  return useLifecycleSummary({ standalone: true, engine, auto: false })
}

beforeEach(() => {
  listStrategies.mockReset().mockResolvedValue({ count: 0, items: [] })
  listBacktests.mockReset().mockResolvedValue({ count: 0, items: [] })
  paperSummary.mockReset().mockResolvedValue({
    initial_cash: 100000,
    cash: 100000,
    positions: {},
    trades: 0,
    trading_days: 0,
    started_at: ''
  })
  canGoLive.mockReset().mockResolvedValue({
    can_go_live: false,
    trading_days: 0,
    min_days: 20,
    paper_win_rate: null,
    blockers: ['模拟运行 0 天，需 ≥ 20 天']
  })
})

describe('生命周期五步判定', () => {
  it('引擎不可达：环境未完成且给出可执行原因，不抛全局错误', async () => {
    const s = setup(makeEngine({ online: false }))
    await s.reload()
    const env = s.steps.value.find((x) => x.key === 'env')
    expect(env?.done).toBe(false)
    expect(env?.blocked_reason).toContain('引擎')
  })

  it('只有草稿策略：策略步未完成', async () => {
    listStrategies.mockResolvedValue({ count: 1, items: [draft()] })
    const s = setup()
    await s.reload()
    const strategy = s.steps.value.find((x) => x.key === 'strategy')
    expect(strategy?.done).toBe(false)
    expect(strategy?.checks[0].detail).toContain('草稿')
  })

  it('已发布策略但无成功回测：回测步未完成', async () => {
    listStrategies.mockResolvedValue({ count: 1, items: [published()] })
    const s = setup()
    await s.reload()
    expect(s.steps.value.find((x) => x.key === 'backtest')?.done).toBe(false)
  })

  it('存在失败回测记录不算完成', async () => {
    listStrategies.mockResolvedValue({ count: 1, items: [published()] })
    listBacktests.mockResolvedValue({
      count: 1,
      items: [{ id: 'b1', result: { status: 'failed', error: '行情不可用' } }]
    })
    const s = setup()
    await s.reload()
    expect(s.hasSuccessBacktest.value).toBe(false)
  })

  it('成功回测记录回填胜率，并作为转实盘入参', async () => {
    listStrategies.mockResolvedValue({ count: 1, items: [published()] })
    listBacktests.mockResolvedValue({
      count: 1,
      items: [{ id: 'b1', result: { status: 'ok', trades: { win_rate: 62.5 } } }]
    })
    const s = setup()
    await s.reload()
    expect(s.hasSuccessBacktest.value).toBe(true)
    expect(s.backtestWinRate.value).toBe(62.5)
    expect(canGoLive).toHaveBeenCalledWith({ min_days: 20, backtest_win_rate: 0.625 })
  })

  it('模拟盘未开户：账户步未完成', async () => {
    paperSummary.mockResolvedValue({
      initial_cash: 0,
      cash: 0,
      positions: {},
      trades: 0,
      trading_days: 0,
      started_at: ''
    })
    const s = setup()
    await s.reload()
    expect(s.steps.value.find((x) => x.key === 'account')?.done).toBe(false)
  })

  it('无运行实例：运行步未完成', async () => {
    const s = setup(makeEngine({ sessions: 0 }))
    await s.reload()
    const run = s.steps.value.find((x) => x.key === 'run')
    expect(run?.done).toBe(false)
    expect(run?.blocked_reason).toBeTruthy()
  })

  it('单接口失败只让对应 check 失败，其余步骤仍返回', async () => {
    listStrategies.mockRejectedValue(new Error('boom'))
    const s = setup()
    await s.reload()
    const strategy = s.steps.value.find((x) => x.key === 'strategy')
    expect(strategy?.checks[0].ok).toBe(false)
    expect(strategy?.checks[0].detail).toContain('读取失败')
    expect(s.steps.value).toHaveLength(5)
  })

  it('completed_count 与 done 数量一致', async () => {
    listStrategies.mockResolvedValue({ count: 1, items: [published()] })
    listBacktests.mockResolvedValue({
      count: 1,
      items: [{ id: 'b1', result: { status: 'ok', trades: { win_rate: 60 } } }]
    })
    const s = setup(makeEngine({ sessions: 1, channelsReady: true }))
    canGoLive.mockResolvedValue({
      can_go_live: true,
      trading_days: 20,
      min_days: 20,
      paper_win_rate: 55,
      blockers: []
    })
    await s.reload()
    expect(s.summary.value.completed_count).toBe(s.steps.value.filter((x) => x.done).length)
    expect(s.summary.value.completed_count).toBe(5)
  })
})

describe('转实盘门槛', () => {
  it('回测胜率缺失时不冒充达标', async () => {
    listStrategies.mockResolvedValue({ count: 1, items: [published()] })
    listBacktests.mockResolvedValue({
      count: 1,
      items: [{ id: 'b1', result: { status: 'ok', trades: { win_rate: 0 } } }]
    })
    canGoLive.mockResolvedValue({ can_go_live: false, trading_days: 20, blockers: ['无卖出记录'] })
    const s = setup()
    await s.reload()
    expect(s.gates.value.win_rate_ok).toBe(false)
  })

  it('通道就绪由本机通道状态派生，不看云端', async () => {
    const s = setup(makeEngine({ channelsReady: true }))
    await s.reload()
    expect(s.gates.value.channel_ready).toBe(true)
  })

  it('单机模式跳转落到本机页', async () => {
    const s = setup()
    await s.reload()
    expect(s.steps.value.find((x) => x.key === 'run')?.next_path).toBe('/agent/runs')
  })
})