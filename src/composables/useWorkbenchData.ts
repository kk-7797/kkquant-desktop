/**
 * Workbench 数据获取与竞态编排（B3-4-2a）。
 *
 * 归属口径（见方案 §3.2 拆分耦合点）：
 * - 本 composable 持有：数据 ref、各加载器、风险行情重试调度、代次令牌 `loadGeneration`。
 * - 留页面层：决策流（确认/拒绝/改量/回执）、导航与跨域派生 computed、
 *   `confirmCache`（页面 Map，失效由页面包装层承接）、在线标记四 ref（与
 *   `useEngineStatus` watcher 双写）、stores 与既有单例。
 * - 代次令牌：每次 `bumpGeneration()` 自增，慢响应/切模式后过期的结果按
 *   `generation !== currentGeneration()` 丢弃，规则与原页面实现一致，不得改。
 */
import { computed, ref } from 'vue'
import {
  getLocalAdviceStats,
  getLocalChannelAccount,
  getLocalHealth,
  getLocalPaperSummaryTyped,
  getLocalRiskOverview,
  getLocalTraderPosition,
  getLocalTrust,
  listLocalAdvice,
  listLocalRuns,
  type LocalAdvice,
  type LocalAdviceStats,
  type LocalChannelAccount,
  type LocalPaperSummary,
  type LocalRiskOverview,
  type LocalRun,
  type LocalTrust,
} from '@/api/modules/local'
import {
  listLibraryStrategies,
  type LibraryStrategy,
} from '@/api/modules/strategy-library'
import {
  positionRisk,
  riskOverviewView,
  type PositionRisk,
  type RiskOverviewView,
} from '@/utils/personal-workbench'
import { resolveLiveChannel } from '@/utils/live-channel'
import { channelLabelText } from '@/utils/channel-label'
import { pnlCoverageNote } from '@/utils/pnl-coverage'
import {
  fmtMoney,
  signClass,
  strAt,
  numAt,
  numOrNull,
} from '@/utils/workbench-format'
import type { ConfirmCardAccount, ConfirmCardLimits } from '@/utils/confirm-card'
import type { AccountOverview } from '@/views/agent/components/AccountOverviewCard.vue'
import { useTradingModeStore } from '@/stores/trading-mode'

const RISK_QUOTE_RETRY_MS = 10_000
const RISK_QUOTE_RETRY_MAX = 8

function errorText(reason: unknown): string {
  return reason instanceof Error ? reason.message : String(reason ?? '未知错误')
}

export function useWorkbenchData() {
  const tradingMode = useTradingModeStore()
  const isLive = computed(() => tradingMode.isLive)

  // ---- 加载态 / 错误态 ----
  const loading = ref(true)
  const engineError = ref('')
  const todoError = ref('')
  const strategyError = ref('')
  const statsError = ref('')

  // ---- 实盘账户 ----
  const liveAccount = ref<LocalChannelAccount | null>(null)
  const liveError = ref('')
  const liveLoading = ref(false)
  /** 风险概览的 source 必须与当前模式一致；不一致就当不可用，不拿另一边的数字补位 */
  const liveRiskReady = ref(false)

  // ---- 风险 / 模拟账本 ----
  const paperSummary = ref<LocalPaperSummary | null>(null)
  /** 原样保留风险接口，资金概览与 hero 共用 paper_account（现金/市值/今日浮动） */
  const riskOverviewRaw = ref<LocalRiskOverview | null>(null)
  const riskFallbackReason = ref('')
  /** 行情缺现价时的自动重试状态：retrying=还在补行情，exhausted=本轮重试用完 */
  const riskRetryState = ref<'idle' | 'retrying' | 'exhausted'>('idle')

  // ---- 运行记录 ----
  const runs = ref<LocalRun[]>([])
  const runsError = ref('')

  // ---- 模拟：建议 / 策略库 / 复盘统计 ----
  const advices = ref<LocalAdvice[]>([])
  const strategies = ref<LibraryStrategy[]>([])
  /** 策略库两个来源各自条数（本机可回测 / 共享只读），卡片头部直接标出来 */
  const localStrategyCount = ref(0)
  const sharedStrategyCount = ref(0)
  const stats = ref<LocalAdviceStats | null>(null)
  const trust = ref<LocalTrust | null>(null)

  // ---- 风险视图 ----
  const risk = ref<PositionRisk>({ source: 'none', count: 0, maxWeightPct: null, note: '尚未读取持仓' })
  const riskView = ref<RiskOverviewView | null>(null)

  // ---- 确认卡上下文 ----
  const confirmAccount = ref<ConfirmCardAccount | null>(null)
  const confirmLimits = ref<ConfirmCardLimits | null>(null)
  /** 模拟盘台账里每个标的的持仓（确认卡按标的取） */
  const paperSymbols = ref<Record<string, { qty: number; avg_cost: number | null }>>({})

  // ---- 拒绝记录 ----
  const rejectFilter = ref('')
  const rejected = ref<LocalAdvice[]>([])
  const rejectError = ref('')

  // ---- 代次竞态令牌（内部，不外露） ----
  let loadGeneration = 0
  let riskRetryTimer: ReturnType<typeof setTimeout> | null = null
  let riskRetryCount = 0

  function bumpGeneration(): number {
    return ++loadGeneration
  }

  function currentGeneration(): number {
    return loadGeneration
  }

  /** 实盘账户只读快照：通道跟着正在跑的实盘 run 走，不再写死 FQGate；模拟下不发这次调用 */
  async function loadLiveAccount(generation: number) {
    if (!isLive.value) {
      liveAccount.value = null
      liveError.value = ''
      return
    }
    liveLoading.value = true
    liveError.value = ''
    const channel = resolveLiveChannel(runs.value)
    const label = channelLabelText(channel)
    try {
      const res = await getLocalChannelAccount(channel)
      if (generation !== loadGeneration) return
      if (!res.ok) throw new Error(res.message || `${label}账户不可用`)
      liveAccount.value = res
    } catch (e) {
      if (generation !== loadGeneration) return
      liveAccount.value = null
      liveError.value = `实盘账户读取失败（${label}）：${errorText(e)}`
    } finally {
      // 过期请求不得清掉新请求的 loading 态
      if (generation === loadGeneration) liveLoading.value = false
    }
  }

  /** 运行记录两种模式共用，展示时按 mode 过滤（实盘只看 live，模拟只看 sim） */
  async function loadRuns(generation: number) {
    const [runsRes] = await Promise.allSettled([listLocalRuns()])
    if (generation !== loadGeneration) return
    if (runsRes.status === 'fulfilled') {
      runs.value = runsRes.value.items ?? []
      runsError.value = ''
    } else {
      runs.value = []
      runsError.value = errorText(runsRes.reason)
    }
  }

  /** 确认卡上下文：账户（模拟盘台账）+ 风控闸门配置 */
  async function loadConfirmContext(generation: number) {
    const [healthRes, paperRes] = await Promise.allSettled([
      getLocalHealth(),
      getLocalPaperSummaryTyped(),
    ])
    if (generation !== loadGeneration) return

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

  /**
   * 持仓风险：三项出自服务端同一份持仓快照，但 source 必须与当前模式一致。
   * 后端在交易端离线时会回退到 paper；实盘视图下这种回退只能算「不可用」，
   * 不能拿模拟数字冒充券商快照。接口整体挂掉时退回前端估算，同样只读当前模式。
   */
  async function loadRisk(generation: number) {
    riskView.value = null
    riskOverviewRaw.value = null
    liveRiskReady.value = false
    riskFallbackReason.value = ''

    try {
      const raw = await getLocalRiskOverview()
      if (generation !== loadGeneration) return
      riskOverviewRaw.value = raw
      const source = String(raw?.source ?? 'none')
      const expected = isLive.value ? 'live' : 'paper'
      if (source !== expected) {
        riskFallbackReason.value = isLive.value
          ? `券商快照不可用（${source === 'none' ? raw?.live_error || '券商未返回持仓' : '服务端返回模拟盘口径'}），实盘风险指标不可用`
          : `当前只展示模拟盘，但服务端返回 ${source} 口径，模拟风险指标不可用`
        return
      }
      riskView.value = riskOverviewView(raw)
      liveRiskReady.value = isLive.value
      return
    } catch (e) {
      if (generation !== loadGeneration) return
      riskFallbackReason.value = `指标接口不可用（${errorText(e)}），以下为前端估算`
    }

    if (isLive.value) {
      let liveRaw: { ok?: boolean; data?: unknown } | null = null
      let liveErrorText = ''
      try {
        liveRaw = await getLocalTraderPosition()
      } catch (e) {
        liveErrorText = errorText(e)
      }
      if (generation !== loadGeneration) return
      risk.value = positionRisk(liveRaw, null, liveErrorText)
      if (risk.value.source !== 'live') {
        risk.value = { source: 'none', count: 0, maxWeightPct: null, note: liveErrorText || '券商未返回实盘持仓' }
      }
    } else {
      let paper: LocalPaperSummary | null = null
      try {
        paper = await getLocalPaperSummaryTyped()
      } catch {
        // 模拟盘读不到就明确显示不可用，不去读券商持仓补位
      }
      if (generation !== loadGeneration) return
      risk.value = positionRisk(null, paper)
    }
    risk.value.note = `${riskFallbackReason.value}；${risk.value.note}`
  }

  function clearRiskRetry() {
    if (riskRetryTimer) {
      clearTimeout(riskRetryTimer)
      riskRetryTimer = null
    }
    riskRetryCount = 0
  }

  /**
   * 行情冷启动/策略批量扫描时，持仓报价可能先失败一次，后端会记住「行情不可用」60 秒。
   * 这里在缺现价时自动重试，恢复后把总资产补上；手动刷新会重置重试计数。
   */
  function scheduleRiskQuoteRetry(generation: number) {
    if (generation !== loadGeneration) return
    const paper = riskOverviewRaw.value?.paper_account
    if (isLive.value || !paper || paper.quote_complete) {
      riskRetryState.value = 'idle'
      return
    }
    if (riskRetryCount >= RISK_QUOTE_RETRY_MAX) {
      riskRetryState.value = 'exhausted'
      return
    }
    if (riskRetryTimer) return
    riskRetryState.value = 'retrying'
    riskRetryTimer = setTimeout(async () => {
      riskRetryTimer = null
      riskRetryCount += 1
      await loadRisk(generation)
      if (generation !== loadGeneration) return
      scheduleRiskQuoteRetry(generation)
    }, RISK_QUOTE_RETRY_MS)
  }

  /** 拒绝记录筛选（W2-2）：三个用户原因 + 系统原因（改量作废） */
  async function loadRejected(generation: number) {
    rejectError.value = ''
    try {
      const res = await listLocalAdvice({
        status: 'rejected',
        ...(rejectFilter.value ? { reject_reason: rejectFilter.value } : {}),
      })
      if (generation !== loadGeneration) return
      rejected.value = res.items.slice(0, 8)
    } catch (e) {
      if (generation !== loadGeneration) return
      rejected.value = []
      rejectError.value = `拒绝记录读取失败：${errorText(e)}`
    }
  }

  function setRejectFilter(value: string) {
    rejectFilter.value = value
    void loadRejected(currentGeneration())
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
    if (generation !== loadGeneration) return

    if (todo.status === 'fulfilled') {
      advices.value = todo.value.items
    } else {
      advices.value = []
      todoError.value = errorText(todo.reason)
      engineError.value = todoError.value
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
      strategyError.value = errorText(strat.reason)
      engineError.value = engineError.value || strategyError.value
    }

    if (stat.status === 'fulfilled') {
      stats.value = stat.value
    } else {
      stats.value = null
      statsError.value = errorText(stat.reason)
      engineError.value = engineError.value || statsError.value
    }

    trust.value = trustRes.status === 'fulfilled' ? trustRes.value : null
  }

  /** 资金概览/hero 读取实盘账户字段；缺值返回 null，由页面 computed 落「—」 */
  function liveField(key: 'totalAsset' | 'availableAmount' | 'marketValue' | 'dayProfit' | 'totalProfit'): number | null {
    const v = liveAccount.value?.account[key]
    return typeof v === 'number' && Number.isFinite(v) ? v : null
  }

  // ---- 派生视图（只读 composable ref，不碰引擎单例/决策流） ----
  const liveSnapshotTime = computed(() => {
    const raw = liveAccount.value?.account.observedAtUtc
    if (!raw) return '—'
    const d = new Date(raw)
    return Number.isNaN(d.getTime())
      ? String(raw)
      : d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })
  })

  const runningRuns = computed(() =>
    runs.value.filter((r) => {
      if (!(r.status === 'running' || r.phase === 'waiting_open')) return false
      // 实盘只看 live run，模拟只看 sim；否则切到实盘还显示模拟策略在跑
      return isLive.value ? r.mode === 'live' : r.mode !== 'live'
    })
  )

  const paperPositions = computed(() =>
    Object.entries(paperSummary.value?.positions ?? {}).map(([symbol, p]) => ({
      symbol,
      qty: Number(p.qty ?? 0),
      avgCost: Number.isFinite(Number(p.avg_cost)) ? Number(p.avg_cost) : null,
    }))
  )
  const paperPositionCount = computed(() => paperPositions.value.length)

  /** 券商持仓字段各渠道命名不一，按多键名兼容；缺数量就跳过这一行 */
  const livePositions = computed(() =>
    (liveAccount.value?.account.positions ?? [])
      .map((raw) => {
        const row = raw as Record<string, unknown>
        const symbol = strAt(row, 'symbol', 'code', 'stockCode', 'secCode')
        const qty = numAt(row, 'qty', 'quantity', 'volume', 'holdQty', 'position') ?? 0
        return {
          symbol: symbol || '—',
          qty,
          avgCost: numAt(row, 'avgCost', 'avg_cost', 'costPrice', 'cost', 'openPrice'),
        }
      })
      .filter((p) => p.qty > 0 || p.symbol !== '—')
  )
  const livePositionCount = computed(
    () => liveAccount.value?.account.positionRowCount ?? livePositions.value.length
  )

  const displayPositions = computed(() => (isLive.value ? livePositions.value : paperPositions.value))
  const displayPositionCount = computed(() => (isLive.value ? livePositionCount.value : paperPositionCount.value))

  const liveTotalAsset = computed<number | null>(() => {
    const n = liveAccount.value?.account.totalAsset
    return typeof n === 'number' && Number.isFinite(n) ? n : null
  })

  /** 新版引擎的模拟总资产（现金 + 现价市值）；没有 paper_account 的旧引擎返回 undefined */
  const paperMarketTotal = computed<number | null | undefined>(() => {
    const paper = riskOverviewRaw.value?.paper_account
    if (!paper) return undefined
    const total = paper.total_asset
    return typeof total === 'number' && Number.isFinite(total) ? total : null
  })

  /** 模拟盘优先按市值口径；缺现价时与资金概览一起显示「—」，不再退回成本价制造两套总资产 */
  const heroEquity = computed<number | null>(() => {
    if (isLive.value) return liveTotalAsset.value
    if (paperMarketTotal.value !== undefined) return paperMarketTotal.value
    const s = paperSummary.value
    if (!s) return null
    const cash = Number(s.cash)
    if (!Number.isFinite(cash)) return null
    const holdingCost = paperPositions.value.reduce((sum, p) => sum + p.qty * (p.avgCost ?? 0), 0)
    return cash + holdingCost
  })
  const heroEquityText = computed(() => (heroEquity.value === null ? '—' : fmtMoney(heroEquity.value)))
  const heroSub = computed(() => {
    if (isLive.value) {
      if (liveLoading.value) return '券商账户读取中…'
      if (liveError.value) return liveError.value
      const a = liveAccount.value?.account
      if (!a) return '未读到券商账户'
      const avail = typeof a.availableAmount === 'number' ? fmtMoney(a.availableAmount) : '—'
      const market = typeof a.marketValue === 'number' ? fmtMoney(a.marketValue) : '—'
      const day = typeof a.dayProfit === 'number' ? fmtMoney(a.dayProfit) : '—'
      return `可用 ${avail} · 持仓市值 ${market} · 当日盈亏 ${day}`
    }
    const s = paperSummary.value
    if (!s) return '模拟账户读取中…'
    const base = `初始资金 ${fmtMoney(Number(s.initial_cash))} · 持仓 ${paperPositionCount.value} 只 · 交易日 ${s.trading_days ?? 0}`
    if (paperMarketTotal.value === null) {
      const retry = riskRetryState.value === 'retrying'
        ? ' · 行情恢复中，正在自动重试'
        : riskRetryState.value === 'exhausted'
          ? ' · 行情仍未恢复，可点刷新重试'
          : ''
      return `${base} · 持仓市值不可用，总资产暂不可计算${retry}`
    }
    return base
  })
  const maxWeightText = computed(() => {
    const fromView = riskView.value?.metrics?.find((m) => m.label.includes('集中度'))
    if (fromView) return fromView.value
    return risk.value.maxWeightPct === null ? '—' : `${risk.value.maxWeightPct.toFixed(1)}%`
  })

  /** 实盘通道：跟着正在跑的实盘 run 走，不再写死 FQGate；模拟下不发这次调用 */
  const liveChannel = computed(() => resolveLiveChannel(runs.value))
  const liveChannelLabel = computed(() => channelLabelText(liveChannel.value))

  const liveRiskView = computed(() => (liveRiskReady.value ? riskView.value : null))
  const liveRiskEmpty = computed(
    () => riskFallbackReason.value || '券商未返回实盘持仓，风险指标不可用（不显示模拟盘数据）'
  )

  /**
   * 首屏资金概览的唯一口径：
   * - 实盘：券商快照的 totalAsset / availableAmount / marketValue / dayProfit / totalProfit；
   * - 模拟：风险接口的 paper_account（现金 + 本次行情快照市值），今日浮动与风险卡同源。
   * 市值缺现价时返回 null，界面显示「不可用」，不拿持仓成本冒充市值。
   */
  const accountOverview = computed<AccountOverview>(() => {
    if (isLive.value) {
      const totalAsset = liveField('totalAsset')
      const cash = liveField('availableAmount')
      const marketValue = liveField('marketValue')
      const todayPnl = liveField('dayProfit')
      const totalPnl = liveField('totalProfit')
      const positionCount = liveAccount.value?.account ? livePositions.value.length : null
      const partial = liveAccount.value?.account.partial
      const missing = (liveAccount.value?.account.missingFields || []).join('、')
      const notes: string[] = []
      if (liveLoading.value) notes.push('券商账户读取中…')
      else if (liveError.value) notes.push(liveError.value)
      else if (!liveAccount.value?.account) notes.push('未读到券商账户')
      else {
        notes.push(`券商只读快照 · 快照 ${liveSnapshotTime.value} · 本页不下单`)
        if (partial) notes.push(`快照字段不完整：${missing || '部分指标不可用'}`)
      }
      return {
        totalAsset,
        cash,
        marketValue,
        marketValueText: fmtMoney(marketValue),
        todayPnl,
        todayText: todayPnl === null ? '不可用' : fmtMoney(todayPnl),
        totalPnl,
        totalPnlText: fmtMoney(totalPnl),
        positionCount,
        positionCountText: positionCount === null ? '—' : String(positionCount),
        todayTone: signClass(todayPnl),
        totalPnlTone: signClass(totalPnl),
        note: notes.join('；'),
      }
    }

    const paper = riskOverviewRaw.value?.paper_account ?? null
    const summary = paperSummary.value
    const initialCash = paper?.initial_cash
      ?? (summary && Number.isFinite(Number(summary.initial_cash)) ? Number(summary.initial_cash) : null)
    const cash = paper?.cash
      ?? (summary && Number.isFinite(Number(summary.cash)) ? Number(summary.cash) : null)
    // 只有拿到完整行情快照才算市值/总资产；旧引擎没有 paper_account 时才退回 hero 成本口径
    const totalAsset = paper ? paper.total_asset : heroEquity.value
    const marketValue = paper?.market_value ?? null
    const todayPnl = paper?.today_pnl ?? riskOverviewRaw.value?.today_pnl?.value ?? null
    const totalPnl = paper
      ? paper.total_pnl
      : (totalAsset !== null && initialCash !== null ? totalAsset - initialCash : null)
    const positionCount = paper?.position_count ?? (summary ? paperPositionCount.value : null)

    const notes: string[] = []
    if (!summary && !paper) notes.push('模拟账户读取中…')
    else if (paper && !paper.quote_complete) {
      notes.push('部分持仓缺现价：持仓市值与总资产显示「不可用」，不按成本价冒充')
      if (paper.today_pnl !== null) notes.push('今日浮动只覆盖有现价的持仓')
    } else if (paper) {
      const pct = paper.today_pnl_pct
      notes.push(`本机模拟账本 · 初始资金 ${fmtMoney(initialCash)} · 按现价估值${pct === null ? '' : ` · 今日 ${pct.toFixed(2)}%`}`)
    } else {
      notes.push('本机模拟账本 · 本机引擎未返回市值口径，持仓市值暂不可用')
    }
    if (riskFallbackReason.value) notes.push(riskFallbackReason.value)
    // 今日盈亏剔了停牌/陈旧报价就要说：不显示，用户只会看到一个更小的数字
    const pnlCoverage = pnlCoverageNote(riskOverviewRaw.value?.today_pnl)
    if (pnlCoverage) notes.push(pnlCoverage)

    return {
      totalAsset,
      cash,
      marketValue,
      marketValueText: paper && !paper.quote_complete ? '不可用' : fmtMoney(marketValue),
      todayPnl,
      todayText: todayPnl === null ? '不可用' : fmtMoney(todayPnl),
      totalPnl,
      totalPnlText: fmtMoney(totalPnl),
      positionCount,
      positionCountText: positionCount === null ? '—' : String(positionCount),
      todayTone: signClass(todayPnl),
      totalPnlTone: signClass(totalPnl),
      note: notes.join('；'),
    }
  })

  return {
    // 代次竞态
    bumpGeneration,
    currentGeneration,
    // 加载/错误态
    loading,
    engineError,
    todoError,
    strategyError,
    statsError,
    // 实盘账户
    liveAccount,
    liveError,
    liveLoading,
    liveRiskReady,
    // 风险/模拟账本
    paperSummary,
    riskOverviewRaw,
    riskFallbackReason,
    riskRetryState,
    // 运行记录
    runs,
    runsError,
    // 模拟：建议/策略库/复盘
    advices,
    strategies,
    localStrategyCount,
    sharedStrategyCount,
    stats,
    trust,
    // 风险视图
    risk,
    riskView,
    // 确认卡上下文
    confirmAccount,
    confirmLimits,
    paperSymbols,
    // 拒绝记录
    rejectFilter,
    rejected,
    rejectError,
    // 派生视图（对页面模板/观察者暴露）
    liveSnapshotTime,
    runningRuns,
    displayPositions,
    displayPositionCount,
    heroEquityText,
    heroSub,
    maxWeightText,
    liveChannel,
    liveChannelLabel,
    liveRiskView,
    liveRiskEmpty,
    accountOverview,
    // 加载器
    loadLiveAccount,
    loadRuns,
    loadRisk,
    loadConfirmContext,
    loadRejected,
    loadSimData,
    clearSimDataData,
    clearRiskRetry,
    scheduleRiskQuoteRetry,
    setRejectFilter,
    liveField,
  }
}
