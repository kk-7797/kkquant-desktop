/**
 * 个人端工作台/状态条的纯展示逻辑（W1-2 / W1-3）。
 *
 * 放在 utils 里而不是组件内，是因为这里有两条必须被测试锁住的硬规则：
 * 1. 行情不可用时**不出现任何价格数字**（宁可不给，也不给错的）；
 * 2. 集中度必须说明计算口径（实时市值 / 成本价），不能把成本价算出来的比例
 *    当成实时风险写进结论。
 */
import type {
  LocalAdvice,
  LocalAdviceStats,
  LocalHealth,
  LocalPaperSummary,
  LocalRiskOverview,
  LocalTrust,
} from '@/api/modules/local'

export type Tone = 'ok' | 'warn' | 'error' | 'muted'

/**
 * 收益语义色（A 股口径：赚红亏绿），与状态色是两套东西。
 * 亏损不是「故障」，不能落成 error/danger 红；零收益也不该借 muted 缩小字号。
 */
export type FinanceTone = 'up' | 'down' | 'flat'

export interface StatusText {
  label: string
  tone: Tone
  tip: string
}

/**
 * 行情状态：后端 online=false 时只给文字，绝不给价格。
 *
 * `engineIdle`：在线模式下本机引擎**按设计不常驻**（默认吃云端算力，本机功能
 * 触发时才拉起，见 `api/modules/local.ts` 的 kickLocalRuntime）。此时「引擎未响应」
 * 不是故障，状态条不能报成红色错误，否则用户一开软件就是一屏红字。
 */
export function marketStatusText(
  health?: LocalHealth | null,
  engineError?: string,
  warming = false,
  engineIdle = false,
  /** 健康端点失败但轻量数据接口能通：引擎在响应，只是健康检查这次没回来 */
  engineReachable = false,
): StatusText {
  if (!health) {
    if (engineIdle) {
      return {
        label: '本机引擎待启动',
        tone: 'muted',
        tip: '在线模式下本机引擎按需启动：打开策略运行、回测等本机功能时会自动拉起；云端能力不受影响。',
      }
    }
    // 冷启动宽限期：引擎还在拉 Python/依赖，说「启动中」比「未连接」准确，
    // 也不会把用户赶去改环境设置（2026-11-21）。
    if (warming) {
      return {
        label: '引擎启动中…',
        tone: 'warn',
        tip: '首次启动要装 Python 依赖，通常 10–30 秒；连上后会自动恢复，不用改环境设置。',
      }
    }
    // P1（2026-11-25）：/api/health 是慢端点（连带探交易端/行情端），失败一次不等于引擎死了。
    // 轻量数据接口能通时只报「待复核」，不再断言「工作台数据不可用」把用户赶去重装。
    if (engineReachable) {
      return {
        label: '行情状态待复核',
        tone: 'warn',
        tip: '本机引擎在响应（本机数据仍可读取），但健康检查这次没返回，暂时无法确认行情连接。',
      }
    }
    return {
      label: '本机引擎未连接',
      tone: 'error',
      tip: engineError || '本地量化引擎（quant-desk）未响应，工作台数据不可用。请先启动桌面端本地服务。',
    }
  }
  const market = health.market
  if (market?.online) {
    return { label: '行情可用', tone: 'ok', tip: 'kkdate 行情网关已连接' }
  }
  return {
    label: '行情不可用',
    tone: 'warn',
    tip: market?.error || '行情源不可达，界面不显示任何价格，请稍后重试或检查 kkdate 是否启动',
  }
}

/**
 * 执行通道：KKTrade 在线且通道就绪 = 能下单；否则明确说不能下单。
 */
export function channelStatusText(health?: LocalHealth | null, detecting = false): StatusText {
  if (!health) return { label: '执行通道未知', tone: 'muted', tip: '本机引擎未连接' }
  const trader = health.trader
  if (trader?.online && trader.channel_healthy && trader.account_ready) {
    return { label: 'KKTrade 已连接', tone: 'ok', tip: 'kktrade 交易网关在线，可接受下单请求' }
  }
  if (detecting) {
    return {
      label: 'KKTrade 连接中',
      tone: 'muted',
      tip: '本机引擎已就绪，正在探测 kktrade 交易网关；超过 30 秒仍失败会降级为未连接',
    }
  }
  return {
    label: 'KKTrade 未就绪',
    tone: 'warn',
    tip: trader?.blocked_reason || 'kktrade 网关未启动/通道未就绪：只读能力可用，下单会被拒绝；可到「渠道管理」检查',
  }
}

/** 信任等级：当前→目标，附带解锁缺口 */
export function trustStatusText(trust?: LocalTrust | null): StatusText {
  if (!trust) {
    return { label: '信任等级未知', tone: 'muted', tip: '本机引擎未连接，无法读取信任阶梯' }
  }
  const label = `${trust.current_level} → ${trust.target_level}`
  if (trust.can_upgrade) {
    return { label, tone: 'ok', tip: `已满足升级条件（样本 ${trust.samples}/${trust.samples_needed}）` }
  }
  return {
    label,
    tone: 'muted',
    tip: trust.blockers?.length ? trust.blockers.join('；') : '尚未满足升级条件',
  }
}

/** 统计口径：把接口的 period 翻成人话，避免「本周期」与台账「全部日期」被当成同一份数 */
export function advicePeriodText(period?: string | null): string {
  switch ((period || '').trim().toLowerCase()) {
    case '1d':
      return '今天'
    case '7d':
      return '近 7 天'
    case '30d':
      return '近 30 天'
    case 'all':
      return '全部日期'
    default:
      return period ? String(period) : '最近一段时间'
  }
}

/** 结算样本不足时不给胜率，避免"0.0%"被读成"胜率为零" */
export function adviceStatsLine(stats?: LocalAdviceStats | null): string {
  if (!stats) return '统计数据不可用'
  const span = advicePeriodText(stats.period)
  if (stats.total === 0) return `${span}还没有建议记录`
  const parts = [`${span} ${stats.total} 条建议`, `接受率 ${formatPct(stats.accept_rate)}`]
  if (stats.settled > 0) {
    parts.push(`胜率 ${formatPct(stats.win_rate)}（${stats.settled} 条已结算）`)
  } else {
    parts.push('尚无结算样本')
  }
  return parts.join(' · ')
}

function formatPct(value: number): string {
  const n = Number.isFinite(value) ? value : 0
  return `${Math.round(n * 10) / 10}%`
}

export interface AdviceCardView {
  id: string
  title: string
  thesis: string
  confidence: string
  time: string
}

const CONFIDENCE_LABEL: Record<string, string> = {
  low: '低置信',
  medium: '中置信',
  high: '高置信',
}

/** 建议卡片：买入/卖出 + 数量必须一眼可见，理由不可为空（空理由明确标注） */
export function adviceCardView(advice: LocalAdvice): AdviceCardView {
  const side = advice.side === 'buy' ? '买入' : advice.side === 'sell' ? '卖出' : advice.side
  const qty = Number.isFinite(advice.qty) ? `${advice.qty} 股` : ''
  return {
    id: advice.id,
    title: `${side} ${advice.symbol} ${qty}`.trim(),
    thesis: advice.thesis?.trim() || '该建议没有写明理由，建议先追问再决策',
    confidence: CONFIDENCE_LABEL[advice.confidence] || advice.confidence,
    time: advice.created_at?.replace('T', ' ').slice(5, 16) || '',
  }
}

export interface PositionRisk {
  /** live=券商实时持仓（含市值）；paper=模拟盘（成本价口径）；none=没有可展示的持仓 */
  source: 'live' | 'paper' | 'none'
  count: number
  /** 最大单只占持仓市值比（%）；无法可靠计算时为 null */
  maxWeightPct: number | null
  /** 口径说明，必须原样展示给用户 */
  note: string
}

/**
 * 口径不一致回退说明：实盘下服务端缺券商快照（none）或回退到模拟口径；
 * 模拟下返回了其他口径。措辞锁定，不拿另一边的数字补位。
 */
export function riskFallbackReasonText(
  source: string,
  isLive: boolean,
  liveError?: string | null,
): string {
  if (isLive) {
    const detail = source === 'none' ? (liveError || '券商未返回持仓') : '服务端返回模拟盘口径'
    return `券商快照不可用（${detail}），实盘风险指标不可用`
  }
  return `当前只展示模拟盘，但服务端返回 ${source} 口径，模拟风险指标不可用`
}

interface LivePosition {
  symbol: string
  weightValue: number | null
}

function num(value: unknown): number | null {
  const n = typeof value === 'string' ? Number(value) : value
  return typeof n === 'number' && Number.isFinite(n) ? n : null
}

function str(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

/** 从受控端 data 里尽力取持仓数组：兼容 {positions:[]} / {list:[]} / 直接数组 */
function pickLivePositions(data: unknown): LivePosition[] {
  let rows: unknown = data
  if (data && typeof data === 'object' && !Array.isArray(data)) {
    const obj = data as Record<string, unknown>
    rows = obj.positions ?? obj.list ?? obj.items ?? null
  }
  if (!Array.isArray(rows)) return []
  const out: LivePosition[] = []
  for (const raw of rows) {
    if (!raw || typeof raw !== 'object') continue
    const row = raw as Record<string, unknown>
    const symbol = str(row.symbol) || str(row.code)
    if (!symbol) continue
    const marketValue = num(row.market_value) ?? num(row.value) ?? num(row.marketValue)
    const price = num(row.price) ?? num(row.last_price)
    const qty = num(row.qty) ?? num(row.quantity)
    // 只在有市值或有价格+数量时才算权重；否则宁可标记不可算
    out.push({
      symbol,
      weightValue: marketValue ?? (price !== null && qty !== null ? price * qty : null),
    })
  }
  return out
}

/**
 * 持仓风险：优先实盘持仓，其次模拟盘（成本价），都没有就明确说"暂无持仓"。
 * 任何一步算不出比例，都不编一个数字，而是 note 里说明原因。
 */
export function positionRisk(
  liveRaw: { ok?: boolean; data?: unknown } | null | undefined,
  paper: LocalPaperSummary | null | undefined,
  liveError?: string
): PositionRisk {
  const live = pickLivePositions(liveRaw?.data)
  const liveValues = live.map((p) => p.weightValue).filter((v): v is number => v !== null)
  if (live.length > 0 && liveValues.length === live.length) {
    const total = liveValues.reduce((a, b) => a + b, 0)
    if (total > 0) {
      return {
        source: 'live',
        count: live.length,
        maxWeightPct: round1((Math.max(...liveValues) / total) * 100),
        note: '按券商持仓市值计算',
      }
    }
  }
  if (live.length > 0) {
    return {
      source: 'live',
      count: live.length,
      maxWeightPct: null,
      note: '已读到持仓，但缺少市值/价格字段，无法计算集中度',
    }
  }

  const paperPositions = Object.entries(paper?.positions ?? {})
  if (paperPositions.length > 0) {
    const values = paperPositions.map(([, p]) => {
      const qty = num(p.qty) ?? 0
      const cost = num(p.avg_cost) ?? 0
      return qty * cost
    })
    const total = values.reduce((a, b) => a + b, 0)
    return {
      source: 'paper',
      count: paperPositions.length,
      maxWeightPct: total > 0 ? round1((Math.max(...values) / total) * 100) : null,
      note: '模拟盘持仓，按成本价计算，非实时市值',
    }
  }

  return {
    source: 'none',
    count: 0,
    maxWeightPct: null,
    note: liveError || '券商未连接，模拟盘也没有持仓',
  }
}

function round1(n: number): number {
  return Math.round(n * 10) / 10
}

// --- 风险三指标（W1-4）------------------------------------------------------

export interface RiskMetricView {
  label: string
  value: string
  /** 状态类指标走 Tone；收益类指标（今日盈亏）走 FinanceTone，赚红亏绿 */
  tone: Tone | FinanceTone
  /** 口径说明：必须展示，不能只给一个数字 */
  hint: string
}

export interface RiskOverviewView {
  sourceLabel: string
  metrics: RiskMetricView[]
  note: string
}

const SOURCE_LABEL: Record<string, string> = {
  live: '实盘持仓',
  paper: '模拟盘持仓',
  none: '无持仓',
}

export function formatMoney(value: number): string {
  const sign = value >= 0 ? '+' : '-'
  const abs = Math.abs(value)
  if (abs >= 10_000) {
    return `${sign}${(abs / 10_000).toFixed(2)} 万元`
  }
  const text = abs.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  return `${sign}${text} 元`
}

/**
 * 风险三指标展示：集中度 / 今日盈亏 / 日内额度。
 *
 * 硬规则：`value === null` 一律显示「不可用」，不补 0、不用成本价推盈亏——
 * 「今日盈亏 +0.00」和「算不出来」是两件完全不同的事。
 */
export function riskOverviewView(overview?: LocalRiskOverview | null): RiskOverviewView | null {
  if (!overview) return null

  const conc = overview.concentration
  const concentration: RiskMetricView = {
    label: '集中度（最大单只）',
    value: conc.max_weight_pct === null ? '不可用' : `${round1(conc.max_weight_pct)}%`,
    tone: conc.max_weight_pct === null ? 'muted' : conc.max_weight_pct >= 50 ? 'warn' : 'ok',
    hint: conc.max_symbol
      ? `${conc.max_symbol} · ${conc.basis_note}`
      : conc.basis_note,
  }

  const pnl = overview.today_pnl
  const pnlValue =
    pnl.value === null
      ? '不可用'
      : `${formatMoney(pnl.value)}${pnl.pct === null ? '' : `（${pnl.pct >= 0 ? '+' : ''}${round1(pnl.pct)}%）`}`
  const todayPnl: RiskMetricView = {
    label: '今日盈亏',
    value: pnlValue,
    // 赚红亏绿：盈利 up（红）、亏损 down（绿）、0 用 flat 保持普通字号，都不借状态色
    tone: pnl.value === null ? 'muted' : pnl.value > 0 ? 'up' : pnl.value < 0 ? 'down' : 'flat',
    hint: pnl.reason || `按 ${pnl.covered}/${pnl.total} 只持仓的现价与昨收计算`,
  }

  const quota = overview.daily_quota
  const quotaTone: Tone =
    quota.used_pct === null ? 'muted' : quota.used_pct >= 100 ? 'error' : quota.used_pct >= 80 ? 'warn' : 'ok'
  const dailyQuota: RiskMetricView = {
    label: '日内额度',
    value: quota.cap === null ? '未配置' : `${round1(quota.used_pct ?? 0)}%`,
    tone: quotaTone,
    hint: quota.note,
  }

  /**
   * 持仓读不到 ≠ 没有持仓。
   * `/api/risk/overview` 在交易端离线时 `source` 仍为 `none`、`position_count=0`，
   * 同时把真实原因塞进 `live_error`。此时若照旧渲染「0 只持仓 · 无持仓」，
   * 用户看到的就是"我的持仓没了"——必须改口径说"持仓不可用"并给出原因。
   */
  const liveError = (overview.live_error ?? '').trim()
  const unavailable = overview.source === 'none' && !!liveError

  const sourceLabel = unavailable
    ? '持仓不可用'
    : SOURCE_LABEL[overview.source] ?? overview.source

  const noteParts: string[] = []
  if (unavailable) {
    noteParts.push(`持仓不可用（${liveError}）`)
    noteParts.push('读不到持仓不等于没有持仓：交易端连不上时，上面三个指标都不出数')
  } else {
    noteParts.push(`${overview.position_count} 只持仓 · ${sourceLabel}`)
    if (overview.source === 'paper' && overview.live_error) {
      noteParts.push(`实盘不可用（${overview.live_error}），以上为模拟盘口径`)
    }
  }

  return {
    sourceLabel,
    metrics: [concentration, todayPnl, dailyQuota],
    note: noteParts.join('；'),
  }
}

export type StrategyStatusLabel = Record<string, { text: string; tone: Tone }>

/** 策略状态人话化：本机小写（draft/verified/simulating/live/stopped）+ 共享库大写（DRAFT/PUBLISHED） */
export const STRATEGY_STATUS: StrategyStatusLabel = {
  draft: { text: '草稿', tone: 'muted' },
  verified: { text: '已发布', tone: 'ok' },
  simulating: { text: '模拟中', tone: 'warn' },
  live: { text: '实盘中', tone: 'error' },
  stopped: { text: '已停用', tone: 'muted' },
  DRAFT: { text: '草稿（共享）', tone: 'muted' },
  PUBLISHED: { text: '已发布（共享）', tone: 'ok' },
}

export function strategyStatusText(status: string): { text: string; tone: Tone } {
  return STRATEGY_STATUS[status] ?? { text: status || '未知', tone: 'muted' }
}

/** 拒绝原因码 → 人话（设计 §3.5 三选一 + 系统原因 qty_adjusted） */
export const REJECT_REASON_LABELS: Record<string, string> = {
  too_expensive: '太贵',
  disagree_logic: '不同意逻辑',
  already_bought: '已自己买',
  qty_adjusted: '改量作废',
}

/** 原因标签；老数据没有 reason（W2-2 之前）时明说"未记录原因"，不装成有 */
export function rejectReasonLabel(reason?: string | null): string {
  if (!reason) return '未记录原因'
  return REJECT_REASON_LABELS[reason] ?? reason
}

/** 本地时钟（08:31:05），状态条用 */
export function clockText(date: Date): string {
  const hh = String(date.getHours()).padStart(2, '0')
  const mm = String(date.getMinutes()).padStart(2, '0')
  const ss = String(date.getSeconds()).padStart(2, '0')
  return `${hh}:${mm}:${ss}`
}
