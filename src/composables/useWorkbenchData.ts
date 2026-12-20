/**
 * Workbench 数据获取与竞态编排（B3-4-2a）。
 *
 * 归属口径（见方案 §3.2 拆分耦合点）：
 * - 本 composable 持有：页面级加载/错误态、代次令牌 `loadGeneration`，并编排
 *   live / runs / risk / sim 四个数据域 composable。
 * - 留页面层：决策流（确认/拒绝/改量/回执）、导航与跨域派生 computed、
 *   `confirmCache`（页面 Map，失效由页面包装层承接）、在线标记四 ref（与
 *   `useEngineStatus` watcher 双写）、stores 与既有单例。
 * - 代次令牌：每次 `bumpGeneration()` 自增，慢响应/切模式后过期的结果按
 *   `!isCurrent(generation)` 丢弃，规则与原页面实现一致，不得改。
 */
import { computed, ref } from 'vue'
import { fmtMoney } from '@/utils/workbench-format'
import type { AccountOverview } from '@/views/agent/components/AccountOverviewCard.vue'
import { accountOverviewOf } from '@/utils/workbench-overview'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useWorkbenchRuns } from './useWorkbenchRuns'
import { useWorkbenchLive } from './useWorkbenchLive'
import { useWorkbenchRisk } from './useWorkbenchRisk'
import { useWorkbenchSim } from './useWorkbenchSim'

export function useWorkbenchData() {
  const tradingMode = useTradingModeStore()
  const isLive = computed(() => tradingMode.isLive)

  // ---- 加载态 / 错误态 ----
  const loading = ref(true)
  const engineError = ref('')

  // ---- 代次竞态令牌（内部，不外露） ----
  let loadGeneration = 0

  function bumpGeneration(): number {
    return ++loadGeneration
  }

  function currentGeneration(): number {
    return loadGeneration
  }

  function isCurrent(generation: number): boolean {
    return generation === loadGeneration
  }

  const runsDomain = useWorkbenchRuns({ isLive, isCurrent })
  const live = useWorkbenchLive({ isLive, runs: runsDomain.runs, isCurrent })
  const risk = useWorkbenchRisk({ isLive, isCurrent })
  const sim = useWorkbenchSim({ isCurrent, currentGeneration, engineError })

  // ---- 跨域派生视图（只读 composable ref，不碰引擎单例/决策流） ----
  const displayPositions = computed(() => (isLive.value ? live.livePositions.value : sim.paperPositions.value))
  const displayPositionCount = computed(() => (isLive.value ? live.livePositionCount.value : sim.paperPositionCount.value))

  const liveTotalAsset = computed<number | null>(() => {
    const n = live.liveAccount.value?.account.totalAsset
    return typeof n === 'number' && Number.isFinite(n) ? n : null
  })

  /** 模拟盘优先按市值口径；缺现价时与资金概览一起显示「—」，不再退回成本价制造两套总资产 */
  const heroEquity = computed<number | null>(() => {
    if (isLive.value) return liveTotalAsset.value
    if (risk.paperMarketTotal.value !== undefined) return risk.paperMarketTotal.value
    const s = sim.paperSummary.value
    if (!s) return null
    const cash = Number(s.cash)
    if (!Number.isFinite(cash)) return null
    const holdingCost = sim.paperPositions.value.reduce((sum, p) => sum + p.qty * (p.avgCost ?? 0), 0)
    return cash + holdingCost
  })
  const heroEquityText = computed(() => (heroEquity.value === null ? '—' : fmtMoney(heroEquity.value)))
  const heroSub = computed(() => {
    if (isLive.value) {
      if (live.liveLoading.value) return '券商账户读取中…'
      if (live.liveError.value) return live.liveError.value
      const a = live.liveAccount.value?.account
      if (!a) return '未读到券商账户'
      const avail = typeof a.availableAmount === 'number' ? fmtMoney(a.availableAmount) : '—'
      const market = typeof a.marketValue === 'number' ? fmtMoney(a.marketValue) : '—'
      const day = typeof a.dayProfit === 'number' ? fmtMoney(a.dayProfit) : '—'
      return `可用 ${avail} · 持仓市值 ${market} · 当日盈亏 ${day}`
    }
    const s = sim.paperSummary.value
    if (!s) return '模拟账户读取中…'
    const base = `初始资金 ${fmtMoney(Number(s.initial_cash))} · 持仓 ${sim.paperPositionCount.value} 只 · 交易日 ${s.trading_days ?? 0}`
    if (risk.paperMarketTotal.value === null) {
      const retry = risk.riskRetryState.value === 'retrying'
        ? ' · 行情恢复中，正在自动重试'
        : risk.riskRetryState.value === 'exhausted'
          ? ' · 行情仍未恢复，可点刷新重试'
          : ''
      return `${base} · 持仓市值不可用，总资产暂不可计算${retry}`
    }
    return base
  })

  const accountOverview = computed<AccountOverview>(() => accountOverviewOf({
    isLive: isLive.value,
    liveAccount: live.liveAccount.value,
    liveLoading: live.liveLoading.value,
    liveError: live.liveError.value,
    liveSnapshotTime: live.liveSnapshotTime.value,
    livePositionsCount: live.livePositions.value.length,
    heroEquity: heroEquity.value,
    paperSummary: sim.paperSummary.value,
    riskOverviewRaw: risk.riskOverviewRaw.value,
    riskFallbackReason: risk.riskFallbackReason.value,
    paperPositionCount: sim.paperPositionCount.value,
  }))

  return {
    // 代次竞态
    bumpGeneration,
    currentGeneration,
    // 加载/错误态
    loading,
    engineError,
    todoError: sim.todoError,
    strategyError: sim.strategyError,
    statsError: sim.statsError,
    // 实盘账户
    liveAccount: live.liveAccount,
    liveError: live.liveError,
    liveLoading: live.liveLoading,
    liveRiskReady: risk.liveRiskReady,
    // 风险/模拟账本
    paperSummary: sim.paperSummary,
    riskOverviewRaw: risk.riskOverviewRaw,
    riskFallbackReason: risk.riskFallbackReason,
    riskRetryState: risk.riskRetryState,
    // 运行记录
    runs: runsDomain.runs,
    runsError: runsDomain.runsError,
    // 模拟：建议/策略库/复盘
    advices: sim.advices,
    strategies: sim.strategies,
    localStrategyCount: sim.localStrategyCount,
    sharedStrategyCount: sim.sharedStrategyCount,
    stats: sim.stats,
    trust: sim.trust,
    // 风险视图
    risk: risk.risk,
    riskView: risk.riskView,
    // 确认卡上下文
    confirmAccount: sim.confirmAccount,
    confirmLimits: sim.confirmLimits,
    paperSymbols: sim.paperSymbols,
    // 拒绝记录
    rejectFilter: sim.rejectFilter,
    rejected: sim.rejected,
    rejectError: sim.rejectError,
    // 派生视图（对页面模板/观察者暴露）
    liveSnapshotTime: live.liveSnapshotTime,
    runningRuns: runsDomain.runningRuns,
    displayPositions,
    displayPositionCount,
    heroEquityText,
    heroSub,
    maxWeightText: risk.maxWeightText,
    liveChannel: live.liveChannel,
    liveChannelLabel: live.liveChannelLabel,
    liveRiskView: risk.liveRiskView,
    liveRiskEmpty: risk.liveRiskEmpty,
    accountOverview,
    // 加载器
    loadLiveAccount: live.loadLiveAccount,
    loadRuns: runsDomain.loadRuns,
    loadRisk: risk.loadRisk,
    loadConfirmContext: sim.loadConfirmContext,
    loadRejected: sim.loadRejected,
    loadSimData: sim.loadSimData,
    clearSimDataData: sim.clearSimDataData,
    clearRiskRetry: risk.clearRiskRetry,
    scheduleRiskQuoteRetry: risk.scheduleRiskQuoteRetry,
    setRejectFilter: sim.setRejectFilter,
    liveField: live.liveField,
  }
}