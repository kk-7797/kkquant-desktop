/**
 * 回测结果的两块派生分析：月度收益矩阵、交易成本统计。
 *
 * 为什么放在前端共享 util 而不是只在后端算：
 * - 网页控制台（quant/backtest）的净值来自服务端任务，拿不到本机引擎的聚合字段；
 * - 桌面端虽然能拿到后端 `cost_stats`，但老任务/老引擎没这个字段，仍要能画。
 * 所以这里做一份"能算的都算"，后端给了权威值就优先用后端的（数字对得上才有意义）。
 *
 * 口径必须写清：佣金是真实扣费，印花税/滑点是模型估算，冲击成本不建模。
 * 混在一起说"总成本"会让人把估算当实扣。
 */

export interface EquityLike {
  date: string
  /** 本机引擎用 value，网页控制台用 equity，这里两种都吃 */
  value?: number | null
  equity?: number | null
}

export interface FillLike {
  status?: string
  is_buy?: boolean
  value?: number | null
  commission?: number | null
  date?: string
}

export interface MonthlyReturnRow {
  year: number
  /** 12 个元素，缺数据的月份为 null（不是 0） */
  months: Array<number | null>
}

export interface CostYearRow {
  year: number
  net: number
  fee: number
  gross: number
  /** 毛利 ≤ 0 时为 null，避免前端画出负比率 */
  feeRatio: number | null
  trades: number
}

export interface CostBreakdownItem {
  key: string
  label: string
  amount: number
  ratio: number
  source: 'broker' | 'model'
}

export interface CostStats {
  initialCash: number
  finalValue: number
  netProfit: number
  fee: number
  grossProfit: number
  stampTax: number
  slippage: number
  costTotal: number
  costRatio: number | null
  turnover: number
  trades: number
  byYear: CostYearRow[]
  breakdown: CostBreakdownItem[]
  notes: string[]
}

/** 后端已经算好的 cost_stats（字段是 snake_case）→ 统一成前端结构 */
export function normalizeCostStats(raw: Record<string, unknown> | null | undefined): CostStats | null {
  if (!raw || typeof raw !== 'object') return null
  const byYear = Array.isArray(raw.by_year)
    ? (raw.by_year as Record<string, unknown>[]).map((r) => ({
        year: Number(r.year ?? 0),
        net: Number(r.net ?? 0),
        fee: Number(r.fee ?? 0),
        gross: Number(r.gross ?? 0),
        feeRatio: r.fee_ratio == null ? null : Number(r.fee_ratio),
        trades: Number(r.trades ?? 0),
      }))
    : []
  const breakdown = Array.isArray(raw.breakdown)
    ? (raw.breakdown as Record<string, unknown>[]).map((r) => ({
        key: String(r.key ?? ''),
        label: String(r.label ?? ''),
        amount: Number(r.amount ?? 0),
        ratio: Number(r.ratio ?? 0),
        source: (r.source === 'broker' ? 'broker' : 'model') as 'broker' | 'model',
      }))
    : []
  const num = (v: unknown): number => (v == null ? 0 : Number(v) || 0)
  const optional = (v: unknown): number | null => (v == null ? null : Number(v))
  return {
    initialCash: num(raw.initial_cash),
    finalValue: num(raw.final_value),
    netProfit: num(raw.net_profit),
    fee: num(raw.fee),
    grossProfit: num(raw.gross_profit),
    stampTax: num(raw.stamp_tax),
    slippage: num(raw.slippage),
    costTotal: num(raw.cost_total),
    costRatio: optional(raw.cost_ratio),
    turnover: num(raw.turnover),
    trades: num(raw.trades),
    byYear,
    breakdown,
    notes: Array.isArray(raw.notes) ? (raw.notes as string[]) : [],
  }
}

function pointValue(p: EquityLike): number | null {
  const v = p.value ?? p.equity
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

function toDay(p: EquityLike): string {
  return String(p.date ?? '').slice(0, 10)
}

/** 月末净值 → 月度收益率矩阵（年份 × 12，单位 %）。首月无参照给 null。 */
export function buildMonthlyReturns(equity: EquityLike[]): MonthlyReturnRow[] {
  const monthEnd = new Map<string, number>()
  const order: string[] = []
  for (const point of equity ?? []) {
    const day = toDay(point)
    if (day.length < 7) continue
    const ym = day.slice(0, 7)
    const value = pointValue(point)
    if (value == null) continue
    if (!monthEnd.has(ym)) order.push(ym)
    monthEnd.set(ym, value)
  }
  if (order.length < 2) return []

  const rows = new Map<number, MonthlyReturnRow>()
  let prev: number | null = null
  for (const ym of order) {
    const value = monthEnd.get(ym)!
    const ret = prev == null || prev === 0 ? null : (value / prev - 1) * 100
    prev = value
    const [yearStr, monthStr] = ym.split('-')
    const year = Number(yearStr)
    const month = Number(monthStr)
    if (!Number.isFinite(year) || !Number.isFinite(month) || month < 1 || month > 12) continue
    if (!rows.has(year)) rows.set(year, { year, months: Array(12).fill(null) })
    rows.get(year)!.months[month - 1] = ret == null ? null : Math.round(ret * 100) / 100
  }
  return Array.from(rows.values())
}

/**
 * 交易成本统计。
 *
 * - 有逐笔成交（fills）时：佣金/成交额/分年佣金都按真实数据；
 * - 没有逐笔时：只能算净利与毛利（毛利=净利），成本结构明确标成"不可用"，
 *   不给假的分年费用。
 * - 印花税、滑点按注记里的模型口径估算，`source` 标 model，前端要区分颜色。
 */
export function buildCostStats(input: {
  equity: EquityLike[]
  initialCash?: number | null
  finalValue?: number | null
  fills?: FillLike[]
  commissionRate?: number | null
}): CostStats | null {
  const equity = input.equity ?? []
  const values = equity.map(pointValue).filter((v): v is number => v != null)
  const initialCash = Number(input.initialCash ?? equity.map(pointValue).find((v) => v != null) ?? NaN)
  const finalValue = Number(input.finalValue ?? values[values.length - 1] ?? NaN)
  if (!Number.isFinite(initialCash) || !Number.isFinite(finalValue) || initialCash <= 0) return null

  const completed = (input.fills ?? []).filter(
    (f) => String(f.status ?? '').toLowerCase() === 'completed'
  )
  const hasFills = completed.length > 0

  const net = finalValue - initialCash
  const fee = hasFills ? completed.reduce((sum, f) => sum + (Number(f.commission) || 0), 0) : 0
  const gross = net + fee
  const turnover = hasFills
    ? completed.reduce((sum, f) => sum + Math.abs(Number(f.value) || 0), 0)
    : 0

  let stamp = 0
  let stampDated = hasFills
  for (const f of completed) {
    if (f.is_buy) continue
    const day = String(f.date ?? '').slice(0, 10)
    if (!day) {
      stampDated = false
      continue
    }
    stamp += Math.abs(Number(f.value) || 0) * (day < '2023-08-28' ? 0.001 : 0.0005)
  }
  const sellValue = completed
    .filter((f) => !f.is_buy)
    .reduce((sum, f) => sum + Math.abs(Number(f.value) || 0), 0)
  if (!stampDated) stamp = sellValue * 0.0005

  const slippage = turnover * 0.0005
  const costTotal = fee + stamp + slippage

  // 分年：净利按年末净值差；佣金按成交日期累加
  const yearEnd = new Map<number, number>()
  for (const point of equity) {
    const day = toDay(point)
    const year = Number(day.slice(0, 4))
    const value = pointValue(point)
    if (!Number.isFinite(year) || value == null) continue
    yearEnd.set(year, value)
  }
  const feeByYear = new Map<number, number>()
  const tradesByYear = new Map<number, number>()
  for (const f of completed) {
    const year = Number(String(f.date ?? '').slice(0, 4))
    if (!Number.isFinite(year)) continue
    feeByYear.set(year, (feeByYear.get(year) ?? 0) + (Number(f.commission) || 0))
    tradesByYear.set(year, (tradesByYear.get(year) ?? 0) + 1)
  }
  const byYear: CostYearRow[] = []
  let prevEnd = initialCash
  for (const year of Array.from(yearEnd.keys()).sort((a, b) => a - b)) {
    const end = yearEnd.get(year)!
    const yearNet = end - prevEnd
    const yearFee = feeByYear.get(year) ?? 0
    const yearGross = yearNet + yearFee
    byYear.push({
      year,
      net: Math.round(yearNet * 100) / 100,
      fee: Math.round(yearFee * 100) / 100,
      gross: Math.round(yearGross * 100) / 100,
      feeRatio: yearGross > 0 ? Math.round((yearFee / yearGross) * 10000) / 100 : null,
      trades: tradesByYear.get(year) ?? 0,
    })
    prevEnd = end
  }

  const ratioOf = (amount: number) => (costTotal ? Math.round((amount / costTotal) * 10000) / 100 : 0)
  const breakdown: CostBreakdownItem[] = [
    { key: 'commission', label: '佣金（双边实扣）', amount: round2(fee), ratio: ratioOf(fee), source: 'broker' },
    { key: 'stamp_tax', label: '印花税（卖出侧，估算）', amount: round2(stamp), ratio: ratioOf(stamp), source: 'model' },
    { key: 'slippage', label: '滑点（双边万 5，估算）', amount: round2(slippage), ratio: ratioOf(slippage), source: 'model' },
    { key: 'impact', label: '冲击成本（未建模）', amount: 0, ratio: 0, source: 'model' },
  ]

  const notes = [
    '佣金按回测设置的手续费率双边扣，净值里已经扣掉，属真实口径',
    '印花税按卖出额计算：2023-08-28 之前千分之一、之后万分之五，属估算口径',
    '滑点按成交额双边万分之五估算，未从净值扣除，只用于成本结构对比',
    '冲击成本本引擎不建模，固定 0',
  ]
  if (!hasFills) {
    notes.unshift('本次结果没有逐笔成交明细，佣金/印花税/滑点无法拆分，只给净利与毛利')
  }

  return {
    initialCash: round2(initialCash),
    finalValue: round2(finalValue),
    netProfit: round2(net),
    fee: round2(fee),
    grossProfit: round2(gross),
    stampTax: round2(stamp),
    slippage: round2(slippage),
    costTotal: round2(costTotal),
    costRatio: gross > 0 ? round2((costTotal / gross) * 100) : null,
    turnover: round2(turnover),
    trades: completed.length,
    byYear,
    breakdown,
    notes,
  }
}

function round2(n: number): number {
  return Math.round(n * 100) / 100
}

/** 万元格式：图表与列表都按万元读，避免 387.92 万这种数字被写成一串 */
export function toWan(n: number): number {
  return Math.round((n / 10000) * 100) / 100
}

/** 百分比/金额的显示口径统一在这里，页面里不再各写各的 */
export function fmtPct(v: number | null | undefined, digits = 2): string {
  if (v == null || !Number.isFinite(v)) return '—'
  return `${v.toFixed(digits)}%`
}

export function fmtWan(v: number | null | undefined): string {
  if (v == null || !Number.isFinite(v)) return '—'
  return `${toWan(v).toFixed(2)} 万`
}
