<script setup lang="ts">
// 个人端「回测」：demo 导航第三项，此前客户端没有独立落地页。
// 所有数字都来自本机 quant-desk（FQGate 行情 + backtrader），算不出来的指标写「判不了」，不补 0。
import { computed, onMounted, ref } from 'vue'
import { ElLoading, ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'
import BacktestReport from '@/components/agent/BacktestReport.vue'
import BacktestMarketChart from '@/components/agent/BacktestMarketChart.vue'
import BacktestAnalytics from '@/components/quant/BacktestAnalytics.vue'
import SweepHeatmap from '@/components/quant/SweepHeatmap.vue'
import type { EquityLike, FillLike } from '@/utils/backtestAnalytics'
import RunTargetSwitch from '@/components/business/RunTargetSwitch.vue'
import {
  fetchLocalKlines,
  listLocalBacktestStrategies,
  listLocalStrategies,
  listLocalStrategyBacktests,
  repairLocalRuntime,
  runLocalCostDrag,
  runLocalOverfit,
  runLocalParamSweep,
  runLocalPortfolioBacktest,
  runLocalStrategyBacktest,
  uploadLocalStrategyToCloud,
  type LocalBacktestRecord,
  type LocalBacktestResult,
  type LocalCostDragResult,
  type LocalOverfitResult,
  type LocalPortfolioResult,
  type LocalSweepResult,
  type LocalStrategy,
} from '@/api/modules/local'
import type { BacktestResult } from '@kk/agent-core'
import { getBacktest, submitBacktest } from '@/api/modules/quant'
import { CLOUD_PAID_MESSAGE, hasCloudSubscription } from '@/config/entitlements'
import { strategyStatusText } from '@/utils/live-gate'
import { isCloudDialectError } from '@/utils/cloudStrategyCode'
import { strategySymbol } from '@/utils/strategy-symbol'
import {
  costDragCaveats,
  costDragHeadlineOrReason,
  costDragPairs,
  estimateLine,
} from '@/utils/cost-drag'
import {
  cellNote,
  cellReadable,
  cellStatusLabel,
  paramText,
  sweepCaveat,
  sweepHeadline,
  sweepIncompleteNote,
} from '@/utils/sweep'
import { fromLocalBacktest, pctToRatio } from '@/utils/backtestMetrics'
import {
  RUNTIME_REPAIR_CANCEL,
  RUNTIME_REPAIR_CONFIRM,
  RUNTIME_REPAIR_TEXT,
  RUNTIME_REPAIR_TITLE,
  isRuntimeDependencyError,
} from '@/utils/runtime-repair'

const router = useRouter()
const strategies = ref<LocalStrategy[]>([])
const strategyId = ref('')
const symbol = ref('')
const usedCode = ref('')
const count = ref(365)
const running = ref(false)
const report = ref<LocalBacktestResult | null>(null)
const reportSource = ref<string | null>(null)
/** 老回测记录没有 price_curve，点开时按当次标的补画行情；这两个状态只服务行情折线 */
const marketLoading = ref(false)
const marketError = ref('')
const failure = ref('')
const history = ref<LocalBacktestRecord[]>([])
/** 历史回测读取失败原因（空字符串=读取正常）。读不到时不再谎报「0 条」 */
const historyError = ref('')
const loading = ref(false)
const runTarget = ref<'local' | 'cloud'>('local')

/** B1：示例标的，仅用于让「零输入跑通第一次」，不是投资建议；用户随时可改 */
const SAMPLE_SYMBOL = '600519'
const symbolAutoFilled = ref(false)
const symbolBlocked = ref(false)

const selected = computed(() => strategies.value.find((s) => s.id === strategyId.value) || null)
/** 策略自带的标的（与引擎口径一致：params.assumptions.symbol） */
const selectedSymbol = computed(() => strategySymbol(selected.value))
/** 真正会发给引擎的标的：手填优先，否则用策略自带 */
const effectiveSymbol = computed(() => symbol.value.trim() || selectedSymbol.value)
const needSymbol = computed(() => !selectedSymbol.value)

/**
 * 行情源必须说人话：`offline_sample` 是随包样例日线（断网兜底），
 * 只能证明链路能跑通，不能当成这只标的的历史结论（PA-02）。
 */
const isSampleSource = computed(() => reportSource.value === 'offline_sample')
const sourceLabel = computed(() => {
  const s = reportSource.value
  if (!s) return 'kkdate'
  if (s === 'offline_sample') return '离线样例（非真实行情）'
  if (s === 'local_store') return '本地缓存日线（断网可用）'
  if (s === 'local_store_fallback') return '本地缓存（网关不可用，数据可能不全）'
  return s
})

/** 统一口径：本机报告是百分数，图表组件要比率，只在 adapter 里换算一次 */
const canonical = computed(() => fromLocalBacktest(report.value))

/** 净值曲线：把服务端的 equity_curve 转成报告组件认的形状 */
const chartResult = computed<BacktestResult | null>(() => {
  const r = report.value
  const m = canonical.value
  if (!r || !m) return null
  const curve = (r.equity_curve as Array<{ date: string; value: number }> | undefined) ?? []
  if (!curve.length) return null
  const benchmark = benchmarkSeriesFor(curve, marketCurve.value, r.initial_cash)
  return {
    equityCurve: curve.map((p, i) => ({ date: p.date, equity: p.value, benchmark: benchmark[i] })),
    metrics: {
      totalReturn: pctToRatio(m.totalReturnPct),
      annualReturn: pctToRatio(m.annualReturnPct),
      sharpe: m.sharpeRatio ?? 0,
      maxDrawdown: pctToRatio(m.maxDrawdownPct),
      winRate: pctToRatio(m.winRatePct),
      trades: m.tradeCount ?? 0,
      sampleIn: m.barCount ?? 0,
      sampleOut: 0,
    },
    summary:
      `${r.bars} 根 K 线：初始 ${fmt(r.initial_cash)} → 期末 ${fmt(r.final_value)}；` +
      `成交 ${r.trades?.total ?? 0} 笔（盈 ${r.trades?.won ?? 0} / 亏 ${r.trades?.lost ?? 0}）。` +
      '未做样本外分割，胜率只代表这一段区间。',
  } as unknown as BacktestResult
})

/** 回测行情价格曲线：老记录没有 price_curve 时为空，页面提示重跑 */
const marketCurve = computed<Array<{ date: string; close: number }>>(() => {
  const raw = report.value?.price_curve
  if (!Array.isArray(raw)) return []
  return raw.filter(
    (p): p is { date: string; close: number } =>
      !!p &&
      typeof p === 'object' &&
      typeof (p as { date?: unknown }).date === 'string' &&
      Number.isFinite(Number((p as { close?: unknown }).close)),
  ).map((p) => ({ date: p.date, close: Number(p.close) }))
})

/**
 * 基准序列：同标的「同期买入持有」。
 *
 * 本机回测结果里没有基准曲线（引擎只回账户权益），旧版把 benchmark 直接写成
 * `initial_cash` 常量 —— 归一化后是一条永远 0% 的直线，看起来像"基准没涨没跌"，
 * 属于假数据。这里用本次回测的行情（price_curve）折算成买入持有净值：
 * 起点对齐初始资金，百分比口径就和「同期买入持有」一致；没有行情时留空，
 * 由图表组件明确说"没有基准序列"，不画假线。
 */
const benchmarkName = computed(() => (marketCurve.value.length ? '基准（同期买入持有）' : '基准'))

/** 按权益曲线日期取对应收盘价（缺当日就沿用前一个收盘价），返回与权益序列等长的基准值 */
function benchmarkSeriesFor(
  curve: Array<{ date: string; value: number }>,
  closes: Array<{ date: string; close: number }>,
  initialCash: number,
): number[] {
  if (!closes.length || !initialCash) return curve.map(() => Number.NaN)
  const byDate = new Map(closes.map((c) => [c.date, c.close]))
  const first = closes.find((c) => Number.isFinite(c.close) && c.close > 0)?.close
  if (!first) return curve.map(() => Number.NaN)
  let last = first
  return curve.map((p) => {
    const today = byDate.get(p.date)
    if (typeof today === 'number' && Number.isFinite(today) && today > 0) last = today
    return (last / first) * initialCash
  })
}

const noMetric = computed(() => {
  const r = report.value
  if (!r) return []
  const missing: string[] = []
  if (r.annualized_return === null || r.annualized_return === undefined) missing.push('年化')
  if (r.sharpe_ratio === null || r.sharpe_ratio === undefined) missing.push('夏普')
  if (r.calmar_ratio === null || r.calmar_ratio === undefined) missing.push('卡玛')
  return missing
})

const fills = computed(() => {
  const raw = (report.value?.fills as Array<Record<string, unknown>> | undefined) ?? []
  return raw.slice(-12).reverse()
})

/** 成本统计要用全量成交（上面那份只留了 12 条给表格看），否则佣金会被截断 */
const analyticsFills = computed<FillLike[]>(() => {
  const raw = (report.value?.fills as Array<Record<string, unknown>> | undefined) ?? []
  return raw as unknown as FillLike[]
})

const analyticsEquity = computed<EquityLike[]>(() => {
  const curve = (report.value?.equity_curve as Array<{ date: string; value: number }> | undefined) ?? []
  return curve
})

const analyticsCostStats = computed<Record<string, unknown> | null>(() => {
  const raw = report.value?.cost_stats
  return raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : null
})

function fmt(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

function pct(v: number | null | undefined): string {
  if (v === null || v === undefined) return '判不了'
  const sign = v > 0 ? '+' : ''
  return `${sign}${v.toFixed(2)}%`
}

/** 收益色：A 股口径，赚红亏绿，0/缺值保持中性 */
function retTone(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v) || v === 0) return ''
  return v > 0 ? 'up' : 'down'
}

const strategyError = ref('')
const builtinError = ref('')

async function loadStrategies() {
  strategyError.value = ''
  try {
    strategies.value = (await listLocalStrategies()).items
    if (!strategyId.value && strategies.value.length) {
      strategyId.value = strategies.value[0].id
      // B1：默认选中的策略没有自带标的时，预置示例标的，避免零输入必败
      maybePrefillSample()
    }
  } catch (e) {
    strategies.value = []
    strategyError.value = (e as Error)?.message || '本机引擎未响应'
  }
}

/** 仅在「策略无自带标的 + 用户未填」时预置一次；用户清空后不再自动填回去 */
function maybePrefillSample() {
  if (!needSymbol.value || symbol.value.trim() || symbolAutoFilled.value) return
  symbol.value = SAMPLE_SYMBOL
  symbolAutoFilled.value = true
}

async function loadHistory() {
  if (!strategyId.value) {
    history.value = []
    historyError.value = ''
    return
  }
  loading.value = true
  try {
    history.value = (await listLocalStrategyBacktests(strategyId.value)).items
    historyError.value = ''
  } catch (e) {
    // 读不到 ≠ 没有：旧代码把失败也写成「0 条」，用户会以为回测记录丢了。
    // 这里单独留住错误原因，列表区按"读取失败"渲染，并把修法写出来。
    history.value = []
    historyError.value = (e as Error)?.message || '本机引擎未响应'
  } finally {
    loading.value = false
  }
}

/** 回测失败统一出口：缺回测组件时给「一键修复」，其余错误照原样报。
 *
 * 为什么不在失败处直接 ElMessage.error：引擎缺 backtrader / pandas 时后端回的是
 * "安装可选依赖"那类开发机口径，用户看不懂也没法照做。这里换成一步能点的修复动作，
 * 修完让用户自己再点回测——不替他偷偷重跑，免得他以为第一次就成功了。 */
async function handleBacktestFailure(msg: string, prefix = '回测失败') {
  failure.value = msg
  if (!isRuntimeDependencyError(msg)) {
    ElMessage.error(`${prefix}：${msg}`)
    return
  }
  try {
    await ElMessageBox.confirm(RUNTIME_REPAIR_TEXT, RUNTIME_REPAIR_TITLE, {
      confirmButtonText: RUNTIME_REPAIR_CONFIRM,
      cancelButtonText: RUNTIME_REPAIR_CANCEL,
      type: 'warning',
    })
  } catch {
    return
  }
  const busy = ElLoading.service({
    lock: true,
    text: '正在修复本机引擎…',
    background: 'rgba(0, 0, 0, 0.65)',
  })
  try {
    const r = await repairLocalRuntime((p) => busy.setText(p.message || '正在修复本机引擎…'))
    if (r.ok) {
      ElMessage.success('本机引擎已修复，回到这里再点一次回测即可')
    } else {
      failure.value = `本机引擎修复未完成：${r.detail || '请查看运行环境设置中的自检结果'}`
      void ElMessageBox.alert(r.detail, '修复未完成', { confirmButtonText: '知道了' })
    }
  } catch (e) {
    const msg = (e as Error)?.message || '修复请求异常'
    failure.value = `本机引擎修复失败：${msg}`
    ElMessage.error(`本机引擎修复失败：${msg}`)
  } finally {
    busy.close()
  }
}

async function run() {
  if (!strategyId.value) {
    ElMessage.warning('先选一份本机策略')
    return
  }
  // B1：运行前拦截空标的，杜绝「点了才报必败错」
  if (!effectiveSymbol.value) {
    symbolBlocked.value = true
    ElMessage.warning('这份策略没有自带标的，请填一个，如 600519')
    return
  }
  symbolBlocked.value = false
  // 云端回测：客户端不收费、不设锁，只剩通道是否接通（P3）。不假装跑完给一份本机结果。
  if (runTarget.value === 'cloud') {
    if (!hasCloudSubscription()) {
      // 兜底：客户端已恒为开放，这条只在将来恢复分档时才会触发
      ElMessage.info(CLOUD_PAID_MESSAGE)
      return
    }
    await runCloud()
    return
  }
  running.value = true
  report.value = null
  failure.value = ''
  marketError.value = ''
  try {
    const r = await runLocalStrategyBacktest(strategyId.value, {
      code: symbol.value.trim(),
      count: Number(count.value),
    })
    if (!r.ok || !r.backtest) {
      await handleBacktestFailure(r.error || '后端没回结果')
      return
    }
    report.value = r.backtest
    reportSource.value = r.market_source ?? null
    usedCode.value = r.code || symbol.value.trim() || '策略自带标的'
    await loadHistory()
    ElMessage.success(
      `回测完成（${usedCode.value}）：${r.backtest.bars} 根 K 线，总收益 ${pct(r.backtest.return_pct)}`
    )
  } catch (e) {
    await handleBacktestFailure((e as Error)?.message || '接口异常')
  } finally {
    running.value = false
  }
}

function pickStrategy(id: string) {
  strategyId.value = id
  report.value = null
  usedCode.value = ''
  failure.value = ''
  marketError.value = ''
  symbolBlocked.value = false
  runTarget.value = 'local'
  maybePrefillSample()
  void loadHistory()
}

/** 一键填入示例标的（B1） */
function fillSampleSymbol() {
  symbol.value = SAMPLE_SYMBOL
  symbolAutoFilled.value = true
  symbolBlocked.value = false
}

/** B9：点击失败历史时给出可执行的下一步，而不是把空 result 当报告渲染 */
function showFailed(h: LocalBacktestRecord) {
  failure.value = String(h.result?.error || '这次回测失败了')
  ElMessage.info('这是一条失败记录：可换标的或重启客户端后重试')
}

function klineLabel(raw: unknown) {
  const s = String(raw ?? '')
  const parts = s.split(' ')
  if (parts.length > 1) {
    return parts[1].startsWith('00:00') ? parts[0] : `${parts[0]} ${parts[1].slice(0, 5)}`
  }
  return s.slice(0, 10)
}

/** 老记录只存了净值；按当次的 code/count 补拉日线，补出「回测行情」折线。 */
async function loadHistoryPrice(h: LocalBacktestRecord) {
  const code = String(h.code || '')
  if (!code) {
    marketError.value = '这条旧记录没保存标的代码，补不出行情；重新跑一次即可。'
    return
  }
  const target = h.result
  marketLoading.value = true
  marketError.value = ''
  try {
    const r = await fetchLocalKlines({
      market: h.market || 'USHA',
      code,
      count: h.count || 365,
    })
    const curve = (r.klines || []).map((row) => ({
      date: klineLabel(row.date ?? row.time ?? row.datetime),
      close: Number(row.close),
    })).filter((p) => p.date && Number.isFinite(p.close))
    if (report.value === target) {
      report.value = { ...target, price_curve: curve }
    }
  } catch (e) {
    if (report.value === target) {
      marketError.value = `行情读取失败：${(e as Error)?.message || '本机行情不可用'}`
    }
  } finally {
    marketLoading.value = false
  }
}

async function openHistory(h: LocalBacktestRecord) {
  if (h.result?.status === 'failed') {
    showFailed(h)
    return
  }
  report.value = h.result
  reportSource.value = h.market_source ?? null
  usedCode.value = String(h.code || '')
  failure.value = ''
  marketError.value = ''
  if (!marketCurve.value.length) await loadHistoryPrice(h)
}

// --- 稳健性检测（内置策略）--------------------------------------------------
// 这三个能力只接受后端内置策略名，不能拿本机保存的策略 id 直接调用；
// 因此单独一块入口，避免用户误以为在测自己那份策略。

const builtinStrategies = ref<string[]>([])
const BUILTIN_LABELS: Record<string, string> = {
  sma_cross: '双均线交叉',
  buy_and_hold: '买入持有',
  rsi_reversal: 'RSI 反转',
  kdj_reversal: 'KDJ 反转（J 值）',
}
function builtinLabel(key: string) {
  return BUILTIN_LABELS[key] ? `${BUILTIN_LABELS[key]} · ${key}` : key
}
const robustStrategy = ref('')
const robustSymbol = ref('')
const robustBusy = ref<'' | 'overfit' | 'sweep' | 'cost' | 'portfolio'>('')
const overfit = ref<LocalOverfitResult | null>(null)
const sweep = ref<LocalSweepResult | null>(null)
const costDrag = ref<LocalCostDragResult | null>(null)
const portfolio = ref<LocalPortfolioResult | null>(null)
const portfolioInput = ref('')

async function loadBuiltinStrategies() {
  builtinError.value = ''
  try {
    const r = await listLocalBacktestStrategies()
    builtinStrategies.value = r.strategies ?? []
    if (!robustStrategy.value && builtinStrategies.value.length) {
      robustStrategy.value = builtinStrategies.value[0]
    }
  } catch (e) {
    builtinStrategies.value = []
    builtinError.value = (e as Error)?.message || '本机引擎未响应'
  }
}

function robustPayload() {
  return {
    code: robustSymbol.value.trim(),
    strategy: robustStrategy.value,
    count: Number(count.value),
  }
}

function robustReady(): boolean {
  if (!robustStrategy.value) {
    ElMessage.warning('先选一个内置策略')
    return false
  }
  if (!robustSymbol.value.trim()) {
    ElMessage.warning('先填标的代码')
    return false
  }
  return true
}

async function runOverfit() {
  if (!robustReady()) return
  robustBusy.value = 'overfit'
  overfit.value = null
  try {
    overfit.value = await runLocalOverfit(robustPayload())
    if (overfit.value.error) ElMessage.warning(overfit.value.error)
    else {
      ElMessage.success(
        overfit.value.is_overfit
          ? '检测到过拟合：样本外收益明显低于样本内'
          : '未检测到明显过拟合'
      )
    }
  } catch (e) {
    ElMessage.error(`过拟合检测失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    robustBusy.value = ''
  }
}

async function runSweep() {
  if (!robustReady()) return
  robustBusy.value = 'sweep'
  sweep.value = null
  try {
    const r = await runLocalParamSweep(robustPayload())
    sweep.value = r
    if (!r.count) ElMessage.info('这次网格是空的')
  } catch (e) {
    ElMessage.error(`参数扫描失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    robustBusy.value = ''
  }
}

async function runCostDrag() {
  if (!robustReady()) return
  robustBusy.value = 'cost'
  costDrag.value = null
  try {
    const r = await runLocalCostDrag(robustPayload())
    costDrag.value = r
    if (r.error) ElMessage.warning(r.error)
  } catch (e) {
    ElMessage.error(`佣金对照失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    robustBusy.value = ''
  }
}

async function runPortfolio() {  if (!robustStrategy.value) {
    ElMessage.warning('先选一个内置策略')
    return
  }
  const symbols = portfolioInput.value
    .split(/[,，;\s]+/)
    .map((s) => s.trim())
    .filter(Boolean)
    .map((item) => {
      const [code, weightText] = item.split(':')
      return { code, weight: Number(weightText ?? 1) }
    })
    .filter((s) => s.code && Number.isFinite(s.weight) && s.weight > 0)
  if (!symbols.length) {
    ElMessage.warning('按「代码:权重」填写组合，例如 600519:0.6,000001:0.4')
    return
  }
  robustBusy.value = 'portfolio'
  portfolio.value = null
  try {
    portfolio.value = await runLocalPortfolioBacktest({
      symbols,
      strategy: robustStrategy.value,
      count: Number(count.value),
    })
  } catch (e) {
    await handleBacktestFailure((e as Error)?.message || '接口异常', '组合回测失败')
  } finally {
    robustBusy.value = ''
  }
}

/** 扫描结果转表格行：不成立/没跑出来的格子也要占一行，只把值换成原因 */
const sweepRows = computed(() => (sweep.value?.cells ?? []).map((cell) => ({
  paramsText: paramText(cell.params),
  statusLabel: cellStatusLabel(cell),
  readable: cellReadable(cell),
  note: cellNote(cell),
  tone: cellReadable(cell) ? retTone(cell.return_pct) : 'muted',
  return_pct: cell.return_pct,
  max_drawdown_pct: cell.max_drawdown_pct,
  sharpe_ratio: cell.sharpe_ratio,
  win_rate: cell.win_rate,
})))

/** 过拟合结果转表格行：样本内/外都可能缺，缺了就不进表（避免 el-table 收到 undefined） */
const overfitRows = computed(() => {
  const o = overfit.value
  if (!o || o.error) return []
  const rows: Array<{ period: string; bars: number; return_pct: number; max_drawdown_pct: number; sharpe_ratio: number | null }> = []
  if (o.in_sample) rows.push({ period: '样本内', ...o.in_sample })
  if (o.out_sample) rows.push({ period: '样本外', ...o.out_sample })
  return rows
})

/** 云端回测结果（P3 通道）：只放服务端真回的东西，不拿本机结果凑数 */
interface CloudRunState {
  taskId: number
  status: string
  failReason: string
  metrics: Record<string, unknown> | null
  extra: Record<string, unknown> | null
}
const cloudRun = ref<CloudRunState | null>(null)
const cloudBusy = ref(false)
/** 轮询代次：新一次提交/切策略时自增，旧轮询看到代次变了就自己退出 */
let cloudPollToken = 0

/** 网关回包多层包裹（{data:{data:…}} / {data:…}），逐层挖一层出来 */
function pickPayload<T>(res: unknown): T | null {
  const root = res as Record<string, unknown> | undefined
  if (!root) return null
  const d1 = root.data as Record<string, unknown> | undefined
  if (d1 && typeof d1 === 'object' && 'data' in d1) return (d1.data ?? null) as T | null
  if (d1 && typeof d1 === 'object') return d1 as T
  return root as T
}

function lastYearRange(): { startDate: string; endDate: string } {
  const end = new Date()
  end.setDate(end.getDate() - 1)
  const start = new Date(end)
  start.setFullYear(start.getFullYear() - 1)
  const f = (d: Date) =>
    `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  return { startDate: f(start), endDate: f(end) }
}

const CLOUD_STATUS_TEXT: Record<string, string> = {
  PENDING: '排队中',
  QUEUED: '排队中',
  RUNNING: '云端执行中',
  SUCCESS: '已完成',
  FAILED: '失败',
}

async function runCloud() {
  const s = selected.value
  if (!s) {
    ElMessage.warning('先选一份本机策略')
    return
  }
  // 云端回测认的是云端策略 id：没转存过就先转存，转完让用户再点一次，不偷偷串两个动作
  if (!s.cloud_id) {
    await transferSelected()
    if (!selected.value?.cloud_id) return
  }
  const strategyId = Number(selected.value?.cloud_id ?? 0)
  if (!strategyId) {
    ElMessage.error('这份策略没有云端 id，无法提交云端回测')
    return
  }

  const { startDate, endDate } = lastYearRange()
  const token = ++cloudPollToken
  cloudBusy.value = true
  cloudRun.value = null
  report.value = null
  failure.value = ''
  try {
    const submitted = await submitBacktest({
      strategyId,
      startDate,
      endDate,
      initialCapital: 1000000,
    })
    const taskId = Number(pickPayload<number>(submitted) ?? 0)
    if (!taskId) {
      throw new Error('提交成功但没拿到任务号')
    }
    cloudRun.value = { taskId, status: 'PENDING', failReason: '', metrics: null, extra: null }

    // 轮询：云端排队 + 执行，最多等 3 分钟；超时不假装成功，明确写"还在跑"
    for (let i = 0; i < 60; i++) {
      if (cloudPollToken !== token) return
      await new Promise((r) => setTimeout(r, 3000))
      const detail = pickPayload<Record<string, unknown>>(await getBacktest(taskId))
      if (!detail) continue
      const status = String(detail.status || 'PENDING').toUpperCase()
      const failReason = String(detail.failReason || '')
      let metrics: Record<string, unknown> | null = null
      const rawMetrics = detail.resultMetrics
      if (rawMetrics && typeof rawMetrics === 'object') metrics = rawMetrics as Record<string, unknown>
      else if (typeof rawMetrics === 'string' && rawMetrics.trim()) {
        try {
          metrics = JSON.parse(rawMetrics) as Record<string, unknown>
        } catch {
          metrics = null
        }
      }
      cloudRun.value = {
        taskId,
        status,
        failReason,
        metrics,
        extra: { strategyVersion: detail.strategyVersion, startDate, endDate },
      }
      if (status === 'SUCCESS') {
        ElMessage.success('云端回测完成')
        return
      }
      if (status === 'FAILED') {
        ElMessage.error(`云端回测失败：${cloudFailText(failReason)}`)
        return
      }
    }
    ElMessage.info('云端回测提交成功，但 3 分钟内还没跑完；可以稍后到运行页/网页端看任务状态')
  } catch (e) {
    const msg = (e as Error)?.message || '接口异常'
    cloudRun.value = { taskId: 0, status: 'FAILED', failReason: msg, metrics: null, extra: null }
    ElMessage.error(`云端回测提交失败：${msg}`)
  } finally {
    if (cloudPollToken === token) cloudBusy.value = false
  }
}

/** 云端失败原因说人话：引擎没就绪 / 代码方言不对是最常见的两种 */
function cloudFailText(reason: string): string {
  if (!reason) return '云端没给原因'
  if (reason.includes('ENGINE_UNAVAILABLE')) return '量化引擎未就绪（quant-engine 服务没起），等服务恢复后再试'
  if (isCloudDialectError(reason)) {
    return `${reason}（本机策略是 backtrader 写法，云端只认 quant.BaseStrategy；点下方「转存」重新上传云端译版后再跑一次）`
  }
  return reason
}

/** 云端指标展示用：常见键取不到就显示「—」，不补 0 */
function cloudMetric(key: string, digits = 2): string {
  const v = cloudRun.value?.metrics?.[key]
  if (v == null || v === '') return '—'
  const n = Number(v)
  return Number.isFinite(n) ? n.toFixed(digits) : String(v)
}

/** 金额类键统一保留两位小数；其余数值原样展示（比例/股数不该被补零） */
const CLOUD_MONEY_KEYS = ['initialCapital', 'finalCash', 'cash', 'equity', 'finalEquity',
  'positionsValue', 'profit', 'totalValue', 'availableCash', 'marketValue']
function cloudMetricText(key: string, value: unknown): string {
  if (value == null || value === '') return '—'
  const n = Number(value as number)
  if (!Number.isFinite(n)) return String(value)
  const k = CLOUD_MONEY_KEYS.find((it) => key === it || key.endsWith('_' + it.toLowerCase()))
  if (k) return n.toFixed(2)
  return String(value)
}

async function transferSelected() {
  const s = selected.value
  if (!s) {
    ElMessage.warning('先选一份本机策略')
    return
  }
  try {
    await ElMessageBox.confirm(
      '转存会把这份策略的代码与参数上传到云端策略库，并在云端保存一份副本。本机副本保留不动。',
      '转存到云端？',
      { type: 'warning', confirmButtonText: '上传并转存', cancelButtonText: '取消' }
    )
  } catch {
    return
  }
  try {
    const r = await uploadLocalStrategyToCloud(s.id, s.name)
    s.storage_state = 'cloud_linked'
    s.cloud_id = r.cloudId
    ElMessage.success(`已转存到云端（云端 id ${r.cloudId}）；现在可以选云端运行`)
  } catch (e) {
    const err = e as Error & { conflict?: boolean }
    if (err.conflict) {
      ElMessage.warning(`${err.message}。请到「账户管理 · 同步冲突」里裁决后再转存`)
    } else {
      ElMessage.error(`转存失败：${err.message || '未知原因'}`)
    }
  }
}

onMounted(async () => {
  await loadStrategies()
  await loadHistory()
  await loadBuiltinStrategies()
})
</script>

<template>
  <div class="bt-page">
    <header class="bt-head">
      <div>
        <div class="bt-date">回测 · 本机执行</div>
        <h2>跑一次，看这段行情认不认这套策略</h2>
      </div>
      <div class="bt-chips">
        <span class="chip" :class="{ 'chip-amber': isSampleSource }">行情源 {{ sourceLabel }}</span>
        <span class="chip">依赖 backtrader</span>
        <span class="chip chip-amber">样本外未分割</span>
      </div>
    </header>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">回测设置</span>
        <span id="bt-symbol-hint" class="panel-note">
          <template v-if="runTarget === 'cloud'">云端回测由云端策略自己按标的池选股，这里的「标的」只对本机回测生效。</template>
          <template v-else>策略自带标的时可留空；没有自带标的时请手填（如 600519）。</template>
          <b v-if="runTarget !== 'cloud' && effectiveSymbol">将用 {{ effectiveSymbol }} · {{ count }} 根日线</b>
          <b v-else-if="runTarget === 'cloud'">云端默认：最近一年 · 100 万本金</b>
        </span>
      </div>
      <div class="form-row">
        <label>
          <span>策略</span>
          <el-select v-model="strategyId" placeholder="选一份本机策略" style="width: 220px" @change="pickStrategy">
            <el-option v-for="s in strategies" :key="s.id" :label="s.name" :value="s.id" />
          </el-select>
        </label>
        <label>
          <span>标的 <em v-if="needSymbol" class="bt-required">*</em></span>
          <el-input
            v-model="symbol"
            :placeholder="needSymbol ? '如 600519' : `使用策略自带 ${selectedSymbol}`"
            :class="{ 'bt-input-blocked': symbolBlocked }"
            :aria-required="needSymbol"
            :aria-invalid="symbolBlocked"
            aria-describedby="bt-symbol-hint"
            style="width: 120px"
            @input="symbolBlocked = false"
          />
        </label>
        <button v-if="needSymbol && !symbol.trim()" class="bt-sample-btn" @click="fillSampleSymbol">
          填入 600519
        </button>
        <label>
          <span>K 线根数</span>
          <el-input-number
            v-model="count"
            :min="60"
            :max="1200"
            controls-position="right"
            style="width: 130px"
            title="允许 60–1200 根日线；超出范围会自动取最近边界值"
          />
        </label>
        <el-button type="success" :loading="running" @click="run">跑回测</el-button>
        <RunTargetSwitch
          :storage-state="selected?.storage_state ?? 'local_only'"
          :cloud-runner-available="true"
          @select="(t) => (runTarget = t)"
          @transfer="transferSelected"
          @switch-mode="router.push('/login-entry')"
        />
        <el-button @click="loadHistory">刷新历史</el-button>
      </div>
      <div v-if="strategyError" class="empty-hint hist-error">
        本机策略读取失败：{{ strategyError }}。
        <el-button link type="primary" @click="loadStrategies">重试</el-button>
      </div>
      <div v-else-if="!strategies.length" class="empty-hint">
        本机库里还没有策略：先到「策略开发」用一句话生成一份，再回来跑回测。
      </div>
      <div v-else-if="selected" class="strategy-meta">
        为 <b>{{ selected.name }}</b> 回测 · {{ strategyStatusText(selected.status) }}
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">稳健性检测（内置策略）</span>
        <span class="panel-note">只作用于内置策略；样本不足时后端会明确说明，不补 0</span>
      </div>
      <div class="form-row">
        <label>
          <span>内置策略</span>
          <el-select v-model="robustStrategy" placeholder="选内置策略" style="width: 170px">
            <el-option v-for="s in builtinStrategies" :key="s" :label="builtinLabel(s)" :value="s" />
          </el-select>
        </label>
        <label>
          <span>标的</span>
          <el-input v-model="robustSymbol" placeholder="如 600519" style="width: 120px" />
        </label>
        <el-button :loading="robustBusy === 'overfit'" @click="runOverfit">过拟合检测</el-button>
        <el-button :loading="robustBusy === 'sweep'" @click="runSweep">参数扫描</el-button>
        <el-button :loading="robustBusy === 'cost'" @click="runCostDrag">佣金吃掉多少</el-button>
      </div>
      <div v-if="builtinError" class="empty-hint hist-error">
        内置策略列表读取失败：{{ builtinError }}。
        <el-button link type="primary" @click="loadBuiltinStrategies">重试</el-button>
      </div>
      <div class="form-row robust-portfolio">
        <label>
          <span>组合</span>
          <el-input
            v-model="portfolioInput"
            placeholder="代码:权重，如 600519:0.6,000001:0.4"
            style="width: 320px"
          />
        </label>
        <el-button :loading="robustBusy === 'portfolio'" @click="runPortfolio">组合回测</el-button>
      </div>

      <div v-if="overfit" class="robust-block">
        <el-alert
          v-if="overfit.error"
          type="warning"
          :closable="false"
          :title="overfit.error"
          show-icon
        />
        <template v-else>
          <div class="robust-verdict">
            <el-tag :type="overfit.is_overfit ? 'danger' : 'success'" size="small">
              {{ overfit.is_overfit ? '疑似过拟合' : '未见明显过拟合' }}
            </el-tag>
            <span class="robust-note">差异分 {{ overfit.overfit_score ?? '—' }}</span>
            <span v-if="overfit.warning" class="robust-warn">{{ overfit.warning }}</span>
          </div>
          <el-table :data="overfitRows" size="small" style="width: 100%">
            <el-table-column prop="period" label="区间" width="100" />
            <el-table-column prop="bars" label="K 线" width="90" />
            <el-table-column label="收益" width="110">
              <template #default="{ row }">
                <span :class="retTone(row.return_pct)">{{ pct(row.return_pct) }}</span>
              </template>
            </el-table-column>
            <el-table-column label="最大回撤" width="120">
              <template #default="{ row }">
                {{ row.max_drawdown_pct == null ? '判不了' : `-${Number(row.max_drawdown_pct).toFixed(2)}%` }}
              </template>
            </el-table-column>
            <el-table-column label="夏普">
              <template #default="{ row }">
                {{ row.sharpe_ratio == null ? '判不了' : Number(row.sharpe_ratio).toFixed(2) }}
              </template>
            </el-table-column>
          </el-table>
        </template>
      </div>

      <div v-if="costDrag" class="robust-block">
        <div class="label">佣金吃掉多少</div>
        <div class="robust-note" :class="{ 'robust-warn': !!costDrag.error }">
          {{ costDragHeadlineOrReason(costDrag, costDrag.error) }}
        </div>
        <template v-if="!costDrag.error">
          <el-table
            :data="costDragPairs(costDrag)"
            size="small"
            style="width: 100%"
            class="cost-pairs"
          >
            <el-table-column prop="label" label="口径" width="140" />
            <el-table-column prop="value" label="值" />
          </el-table>
          <div v-if="estimateLine(costDrag)" class="robust-note">{{ estimateLine(costDrag) }}</div>
          <div v-for="(note, i) in costDragCaveats(costDrag)" :key="i" class="robust-note">
            {{ note }}
          </div>
        </template>
      </div>

      <div v-if="sweep" class="robust-block">
        <div class="label">参数扫描结果（{{ sweep.count }} 格 · 网格顺序）</div>
        <div class="robust-note">{{ sweepHeadline(sweep.summary) }}</div>
        <div class="robust-note sweep-caveat">{{ sweepCaveat() }}</div>
        <div v-if="sweepIncompleteNote(sweep.summary)" class="robust-warn">
          {{ sweepIncompleteNote(sweep.summary) }}
        </div>
        <SweepHeatmap :cells="sweep.cells" :grid="sweep.grid" />
        <el-table :data="sweepRows" size="small" max-height="260" style="width: 100%">
          <el-table-column label="参数" min-width="150">
            <template #default="{ row }">{{ row.paramsText }}</template>
          </el-table-column>
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <span :class="{ muted: !row.readable }">{{ row.statusLabel }}</span>
            </template>
          </el-table-column>
          <el-table-column label="收益" width="100">
            <template #default="{ row }">
              <span :class="row.readable ? row.tone : 'muted'" :title="row.note">
                {{ row.readable ? pct(row.return_pct) : '—' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="最大回撤" width="110">
            <template #default="{ row }">
              <span :class="{ muted: !row.readable }" :title="row.note">
                {{ row.readable
                  ? (row.max_drawdown_pct == null ? '判不了' : `-${Number(row.max_drawdown_pct).toFixed(2)}%`)
                  : '—' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="夏普" width="90">
            <template #default="{ row }">
              <span :class="{ muted: !row.readable }" :title="row.note">
                {{ row.readable
                  ? (row.sharpe_ratio == null ? '判不了' : Number(row.sharpe_ratio).toFixed(2))
                  : '—' }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="胜率" width="90">
            <template #default="{ row }">
              <span :class="{ muted: !row.readable }" :title="row.note">
                {{ row.readable ? `${Number(row.win_rate).toFixed(1)}%` : '—' }}
              </span>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="portfolio" class="robust-block">
        <div class="kpis">
          <div class="kpi">
            <span class="k">组合收益</span>
            <b :class="portfolio.return_pct >= 0 ? 'up' : 'down'">{{ pct(portfolio.return_pct) }}</b>
          </div>
          <div class="kpi">
            <span class="k">期末</span>
            <b>{{ fmt(portfolio.final_value) }}</b>
          </div>
          <div class="kpi">
            <span class="k">标的数</span>
            <b>{{ portfolio.symbols.length }}</b>
          </div>
        </div>
        <el-table
          :data="Object.entries(portfolio.per_symbol).map(([code, v]) => ({ code, ...v }))"
          size="small"
          style="width: 100%"
        >
          <el-table-column prop="code" label="标的" width="140" />
          <el-table-column label="权重" width="90">
            <template #default="{ row }">{{ portfolio.weights[row.code] ?? '—' }}%</template>
          </el-table-column>
          <el-table-column label="收益" width="110">
            <template #default="{ row }">
              <span :class="retTone(row.return_pct)">{{ pct(row.return_pct) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="最大回撤" width="120">
            <template #default="{ row }">
              {{ row.max_drawdown_pct == null ? '判不了' : `-${Number(row.max_drawdown_pct).toFixed(2)}%` }}
            </template>
          </el-table-column>
          <el-table-column prop="trades" label="成交" />
        </el-table>
      </div>
    </section>

    <section v-if="cloudRun" class="panel">
      <div class="panel-head">
        <span class="panel-title">云端回测{{ cloudRun.taskId ? ` · 任务 #${cloudRun.taskId}` : '' }}</span>
        <span class="panel-note">{{ CLOUD_STATUS_TEXT[cloudRun.status] || cloudRun.status }}</span>
      </div>
      <div v-if="cloudRun.status === 'FAILED'" class="err-text">
        {{ cloudFailText(cloudRun.failReason) }}
      </div>
      <div v-else-if="cloudRun.metrics && Object.keys(cloudRun.metrics).length" class="cloud-metrics">
        <div v-for="(v, k) in cloudRun.metrics" :key="k" class="kpi">
          <span class="k">{{ k }}</span>
          <b>{{ cloudMetricText(String(k), v) }}</b>
        </div>
        <div class="panel-note cloud-scope-note">
          云端按策略自己的标的池选股，不读本页填的标的；收益率/夏普按云端默认标的池口径算出，横向对照请用 benchmarkReturn。
        </div>
      </div>
      <div v-else class="empty-hint">
        云端排队 / 执行中，指标回填后这里会自动刷新；最多等 3 分钟。
      </div>
    </section>

    <section v-if="failure" class="panel panel-error">
      <div class="panel-head">
        <span class="panel-title">这次没跑成</span>
      </div>
      <div class="err-text">{{ failure }}</div>
      <div class="err-tip">
        可以先「换一个标的再试」或「重启客户端」；若仍失败，请到「设置 → 环境自检」检查本机引擎与行情源。
      </div>
      <details class="err-diagnostic">
        <summary>诊断详情（开发者信息）</summary>
        <div>标的：{{ symbol.trim() || '（空）' }} · K 线根数：{{ count }} · 策略：{{ selected?.name || '（未选）' }}</div>
        <div>本机引擎 quant-desk 127.0.0.1:18788；回测依赖 backtrader + pandas；服务脚本 serve.ps1。</div>
      </details>
    </section>

    <section v-if="report" class="panel">
      <div class="panel-head">
        <span class="panel-title">回测结果</span>
        <span class="panel-note">
          {{ report.bars }} 根 K 线 · {{ usedCode }} · {{ sourceLabel }}
          <template v-if="noMetric.length"> · 算不出来的：{{ noMetric.join('、') }}</template>
        </span>
      </div>
      <el-alert
        v-if="isSampleSource"
        type="warning"
        :closable="false"
        show-icon
        class="sample-alert"
        title="本次用的是随包内置样例行情，不是真实历史行情：结果只能证明链路跑通，不能当作这只标的的结论。"
      />
      <div class="kpis">
        <div class="kpi" title="这段回测账户一共赚 / 亏多少">
          <span class="k">总收益</span>
          <b :class="(report.return_pct ?? 0) >= 0 ? 'up' : 'down'">{{ pct(report.return_pct) }}</b>
        </div>
        <div class="kpi" title="折算成一年的收益，方便不同区间对比">
          <span class="k">年化</span>
          <b :class="retTone(report.annualized_return)">{{ pct(report.annualized_return ?? null) }}</b>
        </div>
        <div class="kpi" title="每承担一份风险换来多少收益，越高越好；小于 1 通常不算理想">
          <span class="k">夏普</span>
          <b>{{ report.sharpe_ratio === null || report.sharpe_ratio === undefined ? '判不了' : report.sharpe_ratio.toFixed(2) }}</b>
        </div>
        <div class="kpi" title="账户从高点跌到低点的最大跌幅，衡量最坏亏多少">
          <span class="k">最大回撤</span>
          <b class="down">{{ report.max_drawdown_pct === null || report.max_drawdown_pct === undefined ? '判不了' : `-${report.max_drawdown_pct.toFixed(2)}%` }}</b>
        </div>
        <div class="kpi" title="成交单子里盈利单占比；样本少时参考意义有限">
          <span class="k">胜率</span>
          <!-- 只有成交没有平仓时（won+lost=0）胜率是"算不出"，不是 0% -->
          <b>{{
            report.trades && (report.trades.won ?? 0) + (report.trades.lost ?? 0) > 0
              ? `${(report.trades.win_rate ?? 0).toFixed(1)}%`
              : '—'
          }}</b>
        </div>
        <div class="kpi" title="这段区间一共成交几笔">
          <span class="k">成交</span>
          <b>{{ report.trades?.total ?? 0 }} 笔</b>
        </div>
      </div>

      <div class="market-block">
        <div class="market-head">
          <span class="market-title">回测行情（收盘价）</span>
          <span class="market-note">{{ usedCode || '本次标的' }} · {{ marketCurve.length }} 个点</span>
        </div>
        <BacktestMarketChart v-if="marketCurve.length" :curve="marketCurve" />
        <div v-else-if="marketLoading" class="empty-hint">正在按这条回测的标的补拉行情…</div>
        <div v-else-if="marketError" class="empty-hint">{{ marketError }}</div>
        <div v-else class="empty-hint">
          这次回测没有记录行情价格。旧版本的历史记录里只有净值、没有价格序列，重新跑一次回测就会出现收盘价折线。
        </div>
      </div>

      <BacktestReport v-if="chartResult" :result="chartResult" :benchmark-name="benchmarkName" />
      <div v-else class="empty-hint">这段区间净值曲线是空的，画不出图。</div>

      <!-- 月度收益热力图 + 年度成本/费用结构：桌面端窗口矮，只摊最近 8 年 -->
      <div v-if="analyticsEquity.length" class="analytics-block">
        <BacktestAnalytics
          :equity="analyticsEquity"
          :fills="analyticsFills"
          :initial-cash="report.initial_cash ?? null"
          :final-value="report.final_value ?? null"
          :raw-cost-stats="analyticsCostStats"
          :max-years="8"
        />
      </div>

      <div v-if="fills.length" class="fills">
        <div class="label">最近成交（{{ fills.length }}）</div>
        <el-table :data="fills" size="small" style="width: 100%">
          <el-table-column prop="date" label="日期" width="110" />
          <el-table-column prop="side" label="方向" width="70" />
          <el-table-column prop="price" label="价格" width="90" />
          <el-table-column prop="size" label="数量" width="90" />
          <el-table-column prop="value" label="金额" />
        </el-table>
      </div>
    </section>

    <section class="panel">
      <div class="panel-head">
        <span class="panel-title">历史回测（{{ historyError ? '—' : history.length }}）</span>
        <span class="panel-note">同一份策略的每次回测都落库，方便对比参数改动</span>
      </div>
      <div v-if="loading" class="empty-hint">读取中…</div>
      <div v-else-if="historyError" class="empty-hint hist-error">
        历史回测读取失败：{{ historyError }}。
        <br />
        记录存在本机引擎的库里（不是丢了）：先确认本机引擎已启动（在线模式下按需拉起，回到本页会自动拉），再点
        <button class="bt-sample-btn" @click="void loadHistory()">重新读取</button>
      </div>
      <div v-else-if="!history.length" class="empty-hint">
        这份策略还没跑过回测。
        <button class="bt-sample-btn" @click="fillSampleSymbol(); void run()">
          用示例参数跑一次（{{ SAMPLE_SYMBOL }} / {{ count }} 根）
        </button>
      </div>
      <div v-else class="hist-list">
        <button
          v-for="h in history.slice(0, 8)"
          :key="h.id"
          class="hist-row"
          :class="{ 'hist-failed': h.result?.status === 'failed' }"
          :title="h.result?.status === 'failed' ? String(h.result?.error || '失败原因未记录') : '点击查看这份回测报告'"
          @click="openHistory(h)"
        >
          <span class="hist-time">{{ (h.created_at || '').replace('T', ' ').slice(0, 16) }}</span>
          <template v-if="h.result?.status === 'failed'">
            <span class="hist-fail-tag">失败</span>
            <span class="hist-fail-msg">{{ h.result?.error || '原因未记录' }}</span>
          </template>
          <template v-else>
            <span class="hist-code">{{ h.result?.bars ?? 0 }} 根</span>
            <span class="hist-ret" :class="(h.result?.return_pct ?? 0) >= 0 ? 'up' : 'down'">
              {{ pct(h.result?.return_pct) }}
            </span>
            <span class="hist-sharpe">夏普 {{ h.result?.sharpe_ratio === null || h.result?.sharpe_ratio === undefined ? '判不了' : h.result.sharpe_ratio.toFixed(2) }}</span>
          </template>
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped lang="scss">
.bt-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 14px;
  height: 100%;
  overflow: auto;
}

.bt-head {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
}
.bt-date {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
  letter-spacing: 0.04em;
  margin-bottom: 2px;
}
.bt-head h2 {
  margin: 0;
  font-size: var(--kk-font-size-title);
  font-weight: 500;
  color: var(--kk-text-primary);
}
.bt-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.chip {
  font-size: var(--kk-font-size-xs);
  padding: 2px 8px;
  border-radius: var(--kk-radius-pill);
  border: 1px solid var(--kk-border-card);
  color: var(--kk-text-muted);
  background: var(--kk-bg-card);
}
.chip-amber {
  color: var(--kk-accent);
  border-color: var(--kk-a-xd8a24a-340);
  background: var(--kk-a-xd8a24a-120);
}

.panel {
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-lg);
  padding: 12px 14px;
}
.panel-error {
  border-color: var(--kk-a-xe0653f-400);
}
.panel-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 10px;
}
.panel-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.panel-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
.form-row {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
}
.form-row label {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.hist-failed {
  border-left: 2px solid var(--kk-danger);
}
.hist-fail-tag {
  color: var(--kk-danger);
  font-size: var(--kk-font-size-xs);
  border: 1px solid currentColor;
  border-radius: var(--kk-radius-xs);
  padding: 0 5px;
}
.hist-fail-msg {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
.bt-required {
  color: var(--kk-danger);
  font-style: normal;
  font-weight: 600;
}
.bt-sample-btn {
  border: 1px solid var(--kk-brand, var(--kk-primary));
  background: transparent;
  color: var(--kk-brand, var(--kk-primary));
  border-radius: var(--kk-radius-sm, 8px);
  padding: 5px 10px;
  font-size: var(--kk-font-size-dense-sm);
  cursor: pointer;
}
:deep(.bt-input-blocked .el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--kk-danger) inset;
}
.empty-hint {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-faint);
  padding: 4px 0;
}

/* 读取失败与"确实没有记录"必须看起来不一样，否则用户会以为回测记录丢了 */
.hist-error {
  color: var(--el-color-warning);
  line-height: 1.7;
}
.strategy-meta {
  margin-top: 8px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.err-text {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-chart-2);
  white-space: pre-wrap;
}
.err-tip {
  margin-top: 6px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
.err-diagnostic {
  margin-top: 8px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-faint);
}
.err-diagnostic summary {
  cursor: pointer;
  color: var(--kk-text-muted, var(--kk-text-faint));
}
.err-diagnostic div {
  margin-top: 4px;
  line-height: 1.6;
}
.sample-alert {
  margin-bottom: 10px;
}

.robust-portfolio {
  margin-top: 8px;
}
.robust-block {
  margin-top: 10px;
}
.robust-verdict {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 8px;
}
.robust-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.robust-warn {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-chart-2);
}
.sweep-caveat {
  margin: 2px 0 6px;
}
.cost-pairs {
  margin: 4px 0 6px;
}
.muted {
  color: var(--kk-text-faint);
}

.kpis {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: 8px 16px;
  margin-bottom: 10px;
}
.kpi {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.kpi .k {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.kpi b {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-md);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.up {
  color: var(--kk-finance-up);
}
.down {
  color: var(--kk-finance-down);
}

.fills {
  margin-top: 10px;
}
.market-block {
  margin: 6px 0 14px;
  padding: 10px 12px 6px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-control);
  background: var(--kk-bg-elevated);
}
.market-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 2px;
}
.market-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}
.market-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}
.analytics-block {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--kk-border-subtle, var(--kk-a-xffffff-080));
}
.label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  margin-bottom: 6px;
}

.hist-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.hist-row {
  display: grid;
  grid-template-columns: 130px 1fr 90px 110px;
  gap: 10px;
  align-items: center;
  text-align: left;
  padding: 7px 10px;
  border-radius: var(--kk-radius-md);
  border: 1px solid transparent;
  background: var(--kk-bg-card-hover);
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}
.hist-row:hover {
  border-color: var(--kk-a-xd8a24a-340);
}
.hist-time {
  font-family: var(--kk-font-mono);
  color: var(--kk-text-faint);
}
.hist-ret {
  font-family: var(--kk-font-mono);
  font-weight: 600;
}
.hist-sharpe {
  font-family: var(--kk-font-mono);
  color: var(--kk-text-muted);
}
/* 云端指标是网格铺开的，口径说明要独占一行，别被挤成一个小格子 */
.cloud-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(160px, 1fr));
  gap: 8px 14px;
}
.cloud-scope-note {
  grid-column: 1 / -1;
  margin-top: 6px;
}
</style>

