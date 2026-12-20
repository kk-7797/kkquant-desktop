/**
 * Workbench 数据域：模拟态数据（清单：建议 / 策略库 / 复盘统计 / 确认卡上下文 / 拒绝记录）。
 * 只有非实盘时才调用 loadSimData；实盘态一条模拟请求都不发。
 */
import { computed, ref, type Ref } from 'vue'
import {
  getLocalAdviceStats,
  getLocalHealth,
  getLocalPaperSummaryTyped,
  getLocalTrust,
  listLocalAdvice,
  type LocalAdvice,
  type LocalAdviceStats,
  type LocalPaperSummary,
  type LocalTrust,
} from '@/api/modules/local'
import { listLibraryStrategies, type LibraryStrategy } from '@/api/modules/strategy-library'
import { numOrNull } from '@/utils/workbench-format'
import { paperPositionsOf } from '@/utils/workbench-positions'
import type { ConfirmCardAccount, ConfirmCardLimits } from '@/utils/confirm-card'
import { workbenchErrorText } from '@/utils/workbench-error'

export function useWorkbenchSim(ctx: {
  isCurrent: (generation: number) => boolean
  currentGeneration: () => number
  engineError: Ref<string>
}) {
  // 模拟：建议 / 策略库 / 复盘统计
  const advices = ref<LocalAdvice[]>([])
  const strategies = ref<LibraryStrategy[]>([])
  /** 策略库两个来源各自条数（本机可回测 / 共享只读），卡片头部直接标出来 */
  const localStrategyCount = ref(0)
  const sharedStrategyCount = ref(0)
  const stats = ref<LocalAdviceStats | null>(null)
  const trust = ref<LocalTrust | null>(null)
  const todoError = ref('')
  const strategyError = ref('')
  const statsError = ref('')

  // 确认卡上下文
  const paperSummary = ref<LocalPaperSummary | null>(null)
  const confirmAccount = ref<ConfirmCardAccount | null>(null)
  const confirmLimits = ref<ConfirmCardLimits | null>(null)
  /** 模拟盘台账里每个标的的持仓（确认卡按标的取） */
  const paperSymbols = ref<Record<string, { qty: number; avg_cost: number | null }>>({})

  // 拒绝记录
  const rejectFilter = ref('')
  const rejected = ref<LocalAdvice[]>([])
  const rejectError = ref('')

  /** 确认卡上下文：账户（模拟盘台账）+ 风控闸门配置 */
  async function loadConfirmContext(generation: number) {
    const [healthRes, paperRes] = await Promise.allSettled([
      getLocalHealth(),
      getLocalPaperSummaryTyped(),
    ])
    if (!ctx.isCurrent(generation)) return

    if (healthRes.status === 'fulfilled') {
      const riskState = (healthRes.value.risk ?? {}) as Record<string, unknown>
      const symbols = Array.isArray(riskState.allowed_symbols) ? riskState.allowed_symbols.map(String) : []
      confirmLimits.value = {
        max_order_value: numOrNull(riskState.max_order_value),
        max_qty: numOrNull(riskState.max_qty),
        daily_cap: numOrNull(riskState.daily_cap),
        daily_used: numOrNull(riskState.used_value),
        allowed_symbols: symbols,
        dry_run: Boolean(riskState.dry_run),
        trader_online: Boolean(healthRes.value.trader?.online),
      }
    } else {
      confirmLimits.value = null
    }

    if (paperRes.status === 'fulfilled') {
      const paper = paperRes.value
      paperSummary.value = paper
      const cash = numOrNull(paper.cash)
      const holdings = Object.entries(paper.positions ?? {})
      const holdingValue = holdings.reduce((sum, [, p]) => {
        const qty = numOrNull(p.qty) ?? 0
        const cost = numOrNull(p.avg_cost) ?? 0
        return sum + qty * cost
      }, 0)
      confirmAccount.value = {
        source: 'paper',
        cash,
        total_value: cash === null ? null : cash + holdingValue,
        // holding_qty/avg_cost 是"整户"信息，按标的查放在下面的 accountFor()
        holding_qty: 0,
        holding_avg_cost: null,
      }
      paperSymbols.value = Object.fromEntries(
        holdings.map(([symbol, p]) => [symbol, {
          qty: numOrNull(p.qty) ?? 0,
          avg_cost: numOrNull(p.avg_cost),
        }])
      )
    } else {
      confirmAccount.value = null
      paperSymbols.value = {}
    }
  }

  /** 拒绝记录筛选（W2-2）：三个用户原因 + 系统原因（改量作废） */
  async function loadRejected(generation: number) {
    rejectError.value = ''
    try {
      const res = await listLocalAdvice({
        status: 'rejected',
        ...(rejectFilter.value ? { reject_reason: rejectFilter.value } : {}),
      })
      if (!ctx.isCurrent(generation)) return
      rejected.value = res.items.slice(0, 8)
    } catch (e) {
      if (!ctx.isCurrent(generation)) return
      rejected.value = []
      rejectError.value = `拒绝记录读取失败：${workbenchErrorText(e)}`
    }
  }

  function setRejectFilter(value: string) {
    rejectFilter.value = value
    void loadRejected(ctx.currentGeneration())
  }

  /** 切到实盘时清掉模拟态残留（仅数据 ref；决策流 ref 由页面 clearSimData 清理） */
  function clearSimDataData() {
    advices.value = []
    strategies.value = []
    localStrategyCount.value = 0
    sharedStrategyCount.value = 0
    stats.value = null
    trust.value = null
    rejected.value = []
    rejectError.value = ''
    paperSummary.value = null
    paperSymbols.value = {}
    confirmAccount.value = null
    confirmLimits.value = null
  }

  /** 模拟态数据：只有 !isLive 时才调用，实盘态一条都不请求 */
  async function loadSimData(generation: number) {
    const [todo, strat, stat, trustRes] = await Promise.allSettled([
      listLocalAdvice({ status: 'proposed' }),
      listLibraryStrategies(),
      getLocalAdviceStats('week'),
      getLocalTrust(),
      loadConfirmContext(generation),
      loadRejected(generation),
    ])
    if (!ctx.isCurrent(generation)) return

    if (todo.status === 'fulfilled') {
      advices.value = todo.value.items
    } else {
      advices.value = []
      todoError.value = workbenchErrorText(todo.reason)
      ctx.engineError.value = todoError.value
    }

    if (strat.status === 'fulfilled') {
      // 聚合两库：本机 quant-desk（可回测）+ 企业 kk-quant 共享库（只读）
      strategies.value = strat.value.items
      localStrategyCount.value = strat.value.localCount
      sharedStrategyCount.value = strat.value.sharedCount
      if (strat.value.errors.length) {
        // 只有某一个库失败时不算整体失败：把原因挂在旁边，另一个库照常显示
        strategyError.value = strat.value.errors.join('；')
      }
    } else {
      strategies.value = []
      localStrategyCount.value = 0
      sharedStrategyCount.value = 0
      strategyError.value = workbenchErrorText(strat.reason)
      ctx.engineError.value = ctx.engineError.value || strategyError.value
    }

    if (stat.status === 'fulfilled') {
      stats.value = stat.value
    } else {
      stats.value = null
      statsError.value = workbenchErrorText(stat.reason)
      ctx.engineError.value = ctx.engineError.value || statsError.value
    }

    trust.value = trustRes.status === 'fulfilled' ? trustRes.value : null
  }

  const paperPositions = computed(() => paperPositionsOf(paperSummary.value?.positions))
  const paperPositionCount = computed(() => paperPositions.value.length)

  return {
    advices,
    strategies,
    localStrategyCount,
    sharedStrategyCount,
    stats,
    trust,
    todoError,
    strategyError,
    statsError,
    paperSummary,
    confirmAccount,
    confirmLimits,
    paperSymbols,
    rejectFilter,
    rejected,
    rejectError,
    loadConfirmContext,
    loadRejected,
    setRejectFilter,
    clearSimDataData,
    loadSimData,
    paperPositions,
    paperPositionCount,
  }
}