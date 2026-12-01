/**
 * 生命周期汇总（P1）
 *
 * 把「环境 → 策略 → 回测 → 账户 → 运行」五步的就绪判定收敛到一处，
 * 供 CoreFlow / 看板 / 门槛卡复用。约束：
 *
 * - **只读**：不发布、不启动、不下单；任何写操作仍回各自页面。
 * - **不冒充完成**：草稿不算策略就绪，失败的/没有记录的都不算回测就绪。
 * - **单接口失败不整体失败**：用 allSettled 归并，失败的 check 标 ok=false 并写原因。
 * - **引擎状态复用单例**：走 `useEngineStatus`，这里不再另起轮询。
 */
import {
  computed,
  getCurrentInstance,
  onBeforeUnmount,
  ref,
  type ComputedRef,
  type Ref
} from 'vue'
import {
  getLocalPaperCanGoLive,
  getLocalPaperSummaryTyped,
  listLocalStrategies,
  listLocalStrategyBacktests,
  type LocalHealth,
  type LocalPaperSummary,
  type LocalStrategy,
  type LocalTradeChannel
} from '@/api/modules/local'
import { useEngineStatus } from '@/composables/useEngineStatus'
import { resolveLifecycleRoute, type LifecycleStepKey } from '@/router/modules/quant'

export interface CheckItem {
  label: string
  ok: boolean
  detail?: string
}

export interface LifecycleStep {
  key: LifecycleStepKey
  title: string
  done: boolean
  checks: CheckItem[]
  /** 前序未完成或被阻断时的人话原因；完成后为空 */
  blocked_reason?: string
  next_path: string
}

export interface GateStates {
  strategy_published: boolean
  paper_20d: boolean
  win_rate_ok: boolean
  channel_ready: boolean
}

export interface LifecycleSummary {
  steps: LifecycleStep[]
  completed_count: number
  gates: GateStates
}

/** 引擎侧「已发布」是 verified；simulating/live 说明它已经在跑，同样算发布过 */
const PUBLISHED_STATUS = new Set(['verified', 'simulating', 'live'])

/** 转实盘门槛：模拟至少 20 个交易日 */
export const LIVE_GATE_MIN_DAYS = 20

export interface LifecycleEngineSnapshot {
  health: Ref<LocalHealth | null>
  channels: Ref<LocalTradeChannel[]>
  engineError: Ref<string>
  warming: Ref<boolean>
  detecting: Ref<boolean>
  sessions: ComputedRef<number> | Ref<number>
  /** 共享单例的释放钩子；测试注入的假快照没有 */
  dispose?: () => void
}

export interface UseLifecycleSummaryOptions {
  /** 单机模式：next_path 走本机页 */
  standalone?: boolean
  /** 测试注入用；默认复用 useEngineStatus 的模块级单例 */
  engine?: LifecycleEngineSnapshot
  /** 是否在调用时立即拉一次数据；测试可关掉后手动 load() */
  auto?: boolean
}

function numeric(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

export function useLifecycleSummary(options: UseLifecycleSummaryOptions = {}) {
  const standalone = options.standalone === true
  const auto = options.auto !== false

  const engine = options.engine ?? useEngineStatus()
  // 传入的共享单例也要在卸载时减订阅：调用方自己 subscribe 过一次，
  // 这里若跳过会把订阅者计数永久留高，轮询再也不停。
  const disposeEngine = engine.dispose ?? null

  const loading = ref(false)
  const strategies = ref<LocalStrategy[]>([])
  const paper = ref<LocalPaperSummary | null>(null)
  const strategyError = ref('')
  const paperError = ref('')
  const backtestWinRate = ref<number | null>(null)
  const hasSuccessBacktest = ref(false)
  const gateRaw = ref<Record<string, unknown> | null>(null)

  const publishedStrategies = computed(() =>
    strategies.value.filter((s) => PUBLISHED_STATUS.has(String(s.status ?? '')))
  )

  const engineOnline = computed(() => engine.health.value !== null)
  const marketOnline = computed(() => engine.health.value?.market?.online === true)
  const envReady = computed(() => engineOnline.value && marketOnline.value)
  const sessions = computed(() => Number(engine.sessions.value) || 0)

  async function loadBacktest(): Promise<void> {
    hasSuccessBacktest.value = false
    backtestWinRate.value = null
    // 最多查 10 份已发布策略：只查前 3 份会把「第 4 个策略有回测」误判成未完成
    const candidates = publishedStrategies.value.slice(0, 10)
    if (!candidates.length) return
    const results = await Promise.allSettled(
      candidates.map((s) => listLocalStrategyBacktests(String(s.id)))
    )
    for (const result of results) {
      if (result.status !== 'fulfilled') continue
      for (const item of result.value.items ?? []) {
        const record = item.result
        if (!record || record.status === 'failed' || record.error) continue
        hasSuccessBacktest.value = true
        const winRate = numeric(record.trades?.win_rate)
        if (winRate != null) backtestWinRate.value = winRate
        break
      }
      if (hasSuccessBacktest.value) break
    }
  }

  async function loadGate(): Promise<void> {
    const winRateRatio =
      backtestWinRate.value == null
        ? 0
        : Math.max(0, Math.min(1, backtestWinRate.value / 100))
    try {
      gateRaw.value = await getLocalPaperCanGoLive({
        min_days: LIVE_GATE_MIN_DAYS,
        backtest_win_rate: winRateRatio
      })
    } catch {
      gateRaw.value = null
    }
  }

  async function load(): Promise<void> {
    loading.value = true
    strategyError.value = ''
    paperError.value = ''

    const [strategyResult, paperResult] = await Promise.allSettled([
      listLocalStrategies(),
      getLocalPaperSummaryTyped()
    ])

    if (strategyResult.status === 'fulfilled') {
      strategies.value = strategyResult.value.items ?? []
    } else {
      strategies.value = []
      strategyError.value = '策略库读取失败'
    }

    if (paperResult.status === 'fulfilled') {
      paper.value = paperResult.value
    } else {
      paper.value = null
      paperError.value = '模拟盘账本读取失败'
    }

    await loadBacktest()
    await loadGate()
    loading.value = false
  }

  const gates = computed<GateStates>(() => {
    const blockers = Array.isArray(gateRaw.value?.blockers)
      ? (gateRaw.value?.blockers as unknown[]).filter(
          (b): b is string => typeof b === 'string'
        )
      : []
    const tradingDays =
      numeric(gateRaw.value?.trading_days) ?? numeric(paper.value?.trading_days)
    const canGoLive = gateRaw.value?.can_go_live === true
    return {
      strategy_published: publishedStrategies.value.length > 0,
      paper_20d: tradingDays != null && tradingDays >= LIVE_GATE_MIN_DAYS,
      // 没有回测胜率就没有「达标」一说：算不出来按不达标处理，不补 0
      win_rate_ok:
        canGoLive &&
        backtestWinRate.value != null &&
        !blockers.some((b) => b.includes('胜率')),
      channel_ready: engine.channels.value.some((c) => c.enablement?.ready === true)
    }
  })

  const steps = computed<LifecycleStep[]>(() => {
    const envDone = envReady.value
    const strategyDone = publishedStrategies.value.length > 0
    const backtestDone = hasSuccessBacktest.value
    const accountDone = (paper.value?.initial_cash ?? 0) > 0
    const runDone = sessions.value > 0

    const engineDetail = engineOnline.value
      ? engine.detecting.value
        ? '连接中'
        : '已连接'
      : engine.warming.value
        ? '启动中'
        : engine.engineError.value || '未连接'

    return [
      {
        key: 'env',
        title: '检查运行环境',
        done: envDone,
        checks: [
          { label: '本机引擎', ok: engineOnline.value, detail: engineDetail },
          {
            label: '行情连接',
            ok: marketOnline.value,
            detail: marketOnline.value
              ? '已连接'
              : engine.health.value?.market?.error || '离线，只能用本机账本数据'
          }
        ],
        blocked_reason: envDone
          ? undefined
          : engineOnline.value
            ? '行情离线：先修行情连接，再往下走'
            : '本机引擎未连接：先到环境设置里把引擎起来',
        next_path: resolveLifecycleRoute('env', standalone)
      },
      {
        key: 'strategy',
        title: '发布一个策略',
        done: strategyDone,
        checks: [
          {
            label: '已发布策略',
            ok: strategyDone,
            detail: strategyError.value
              ? strategyError.value
              : strategyDone
                ? `${publishedStrategies.value.length} 个可运行`
                : strategies.value.length
                  ? `${strategies.value.length} 个仍是草稿（未发布）`
                  : '策略库还是空的'
          }
        ],
        blocked_reason: strategyDone
          ? undefined
          : strategies.value.length
            ? '策略还是草稿：到策略管理里发布，才能回测与运行'
            : '还没有策略：先写一个并通过沙箱校验',
        next_path: resolveLifecycleRoute('strategy', standalone)
      },
      {
        key: 'backtest',
        title: '用历史行情检验',
        done: backtestDone,
        checks: [
          {
            label: '成功回测记录',
            ok: backtestDone,
            detail: backtestDone
              ? backtestWinRate.value == null
                ? '有成功记录，但胜率记不下来'
                : `最近回测胜率 ${backtestWinRate.value.toFixed(1)}%`
              : '还没有成功回测'
          }
        ],
        blocked_reason: backtestDone
          ? undefined
          : strategyDone
            ? '先跑一次回测：失败或没有记录都不算完成'
            : '前一步未完成：先发布策略',
        next_path: resolveLifecycleRoute('backtest', standalone)
      },
      {
        key: 'account',
        title: '准备模拟账户',
        done: accountDone,
        checks: [
          {
            label: '模拟盘已开户',
            ok: accountDone,
            detail: paperError.value
              ? paperError.value
              : accountDone
                ? `初始资金 ${Number(paper.value?.initial_cash).toLocaleString('zh-CN')} 元`
                : '还没有初始化虚拟资金'
          },
          {
            label: '模拟交易日',
            ok: gates.value.paper_20d,
            detail: `已跑 ${numeric(paper.value?.trading_days) ?? 0} / ${LIVE_GATE_MIN_DAYS} 天`
          }
        ],
        blocked_reason: accountDone ? undefined : '先给模拟盘开户：初始化虚拟资金后才会有账本',
        next_path: resolveLifecycleRoute('account', standalone)
      },
      {
        key: 'run',
        title: '启动并盯住运行',
        done: runDone,
        checks: [
          {
            label: '运行实例',
            ok: runDone,
            detail: runDone ? `${sessions.value} 个在跑` : '还没有启动'
          },
          {
            label: '交易通道',
            ok: gates.value.channel_ready,
            detail: gates.value.channel_ready
              ? '通道已就绪'
              : '未就绪：到渠道页探测并修阻断原因'
          }
        ],
        blocked_reason: runDone
          ? undefined
          : envDone
            ? '还没有运行实例：先启动一个模拟实例'
            : '环境没就绪：回去先修第 1 步',
        next_path: resolveLifecycleRoute('run', standalone)
      }
    ]
  })

  const summary = computed<LifecycleSummary>(() => ({
    steps: steps.value,
    completed_count: steps.value.filter((s) => s.done).length,
    gates: gates.value
  }))

  if (auto) void load()

  // 组合式也可能在非组件上下文（单测、路由前置）里调用，此时没有生命周期可挂
  if (getCurrentInstance()) {
    onBeforeUnmount(() => {
      if (disposeEngine) disposeEngine()
    })
  }

  return {
    loading,
    strategies,
    publishedStrategies,
    paper,
    envReady,
    sessions,
    hasSuccessBacktest,
    backtestWinRate,
    gateRaw,
    gates,
    steps,
    summary,
    completedCount: computed(() => summary.value.completed_count),
    reload: load
  }
}