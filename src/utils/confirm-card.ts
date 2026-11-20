/**
 * 确认卡五要素（W2-1）：标的 / 数量 / 理由+证据链 / 止损与最坏金额 / 谁批准。
 *
 * 产品设计方案 §3.5 的原话是"一张卡必须回答五个问题，缺一不可"。所以这里的
 * 判断是**全有或全无**：任一要素缺字段，就不给"确认"按钮可用，只降级成
 * 「信息不足，无法确认」+ 明确列出缺哪几项。
 *
 * 硬规则（与 W1 同源）：
 * 1. 没有当前价（或没有报价时间）就不算"知道买什么"，也绝不拿成本价冒充现价；
 * 2. 算不出最坏金额就说算不出，不给一个"看起来不大"的数字安慰用户；
 * 3. 风控会直接拒绝的条件（超单笔上限 / 超数量 / 非白名单）要写在卡上，
 *    不能让用户点完确认才知道下不进去。
 */
import type { LocalAdvice, LocalTrust } from '@/api/modules/local'
import { formatMoney } from './personal-workbench'

export type ConfirmElementKey = 'target' | 'size' | 'why' | 'downside' | 'approval'

export interface ConfirmElement {
  key: ConfirmElementKey
  label: string
  value: string
  hint: string
}

export interface ConfirmCardAccount {
  /** live=券商持仓口径；paper=本机模拟盘台账 */
  source: 'live' | 'paper'
  /** 可用资金；读不到为 null（不允许用 0 代替） */
  cash: number | null
  /** 账户总资产（现金 + 持仓）；算不出为 null */
  total_value: number | null
  /** 该标的当前持仓股数，没有持仓为 0 */
  holding_qty: number
  /** 该标的当前持仓成本均价，用于算"确认后仓位" */
  holding_avg_cost: number | null
}

export interface ConfirmCardLimits {
  max_order_value: number | null
  max_qty: number | null
  daily_cap: number | null
  daily_used: number | null
  allowed_symbols: string[]
  dry_run: boolean
  trader_online: boolean
}

export interface ConfirmCardContext {
  account: ConfirmCardAccount | null
  trust: LocalTrust | null
  limits: ConfirmCardLimits | null
}

export interface ConfirmCardView {
  /** false = 五要素不全，卡片降级为「信息不足，无法确认」 */
  ready: boolean
  elements: ConfirmElement[]
  /** 缺失字段的人话说明，ready=false 时必须非空 */
  missing: string[]
  /** 风控会直接拒绝的条件（非空时即使 ready 也不该允许确认） */
  blockers: string[]
  note: string
}

const CONFIDENCE_LABEL: Record<string, string> = {
  low: '低置信',
  medium: '中置信',
  high: '高置信',
}

function num(value: unknown): number | null {
  const n = typeof value === 'string' ? Number(value) : value
  return typeof n === 'number' && Number.isFinite(n) ? n : null
}

/** 金额只展示绝对值（正负在这里没有意义，符号由文案决定） */
function yuan(value: number): string {
  return formatMoney(Math.abs(value)).replace('+', '')
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

/** 从 evidence 里取报价：价格与时间戳必须成对，只有价格没有时间不算数 */
function quoteFromEvidence(evidence: Record<string, unknown> | undefined): { price: number | null; time: string } {
  if (!evidence) return { price: null, time: '' }
  const quote = evidence.quote
  if (quote && typeof quote === 'object') {
    const q = quote as Record<string, unknown>
    return { price: num(q.price) ?? num(q.last), time: text(q.time) || text(q.ts) || text(q.as_of) }
  }
  return {
    price: num(evidence.price) ?? num(evidence.last_price),
    time: text(evidence.quote_time) || text(evidence.as_of),
  }
}

function fmtTime(raw: string): string {
  return raw ? raw.replace('T', ' ').slice(0, 16) : ''
}

/**
 * 组装确认卡。`ctx` 读不到的部分一律当"缺"，不当 0。
 */
export function confirmCardView(advice: LocalAdvice, ctx: ConfirmCardContext): ConfirmCardView {
  const missing: string[] = []
  const blockers: string[] = []
  const elements: ConfirmElement[] = []

  const side = advice.side === 'buy' ? '买入' : advice.side === 'sell' ? '卖出' : text(advice.side)
  const symbol = text(advice.symbol)
  const qty = num(advice.qty) ?? 0
  const quote = quoteFromEvidence(advice.evidence)
  const price = num(advice.price_ref) ?? quote.price
  const quoteTime = fmtTime(quote.time || text(advice.created_at))

  // 1. 买什么 --------------------------------------------------------------
  if (!symbol) missing.push('标的代码')
  if (price === null || price <= 0) missing.push('当前价')
  if (!quoteTime) missing.push('报价时间')
  elements.push({
    key: 'target',
    label: '买什么',
    value: symbol ? `${side} ${symbol}${price === null ? '' : ` · ${price}`}` : '—',
    hint:
      price === null
        ? '没有当前价，无法确认这笔建议'
        : quoteTime
          ? `报价时间 ${quoteTime}${advice.market ? ` · ${advice.market}` : ''}`
          : '缺少报价时间戳，无法确认价格是否过期',
  })

  // 2. 买多少 --------------------------------------------------------------
  const amount = price !== null && qty > 0 ? price * qty : null
  const account = ctx.account
  if (qty <= 0) missing.push('数量')
  if (!account || account.cash === null) missing.push('账户可用资金')
  if (!account || account.total_value === null) missing.push('账户总资产（确认后仓位）')

  const cash = account?.cash ?? null
  const pctOfCash = amount !== null && cash !== null && cash > 0 ? (amount / cash) * 100 : null
  const afterWeight =
    amount !== null && account?.total_value
      ? ((account.holding_qty * (account.holding_avg_cost ?? price ?? 0) + amount) / account.total_value) * 100
      : null
  elements.push({
    key: 'size',
    label: '买多少',
    value:
      amount === null
        ? qty > 0 ? `${qty} 股（金额算不出）` : '—'
        : `${qty} 股 · 约 ${yuan(amount)}`,
    hint:
      pctOfCash === null && afterWeight === null
        ? '缺少可用资金/总资产，算不出占比与确认后仓位'
        : [
            pctOfCash === null ? null : `占可用资金 ${pctOfCash.toFixed(1)}%`,
            afterWeight === null ? null : `确认后仓位 ${afterWeight.toFixed(1)}%（持仓按成本价估）`,
            num(advice.position_pct) === null ? null : `建议仓位 ${advice.position_pct}%`,
          ]
            .filter(Boolean)
            .join(' · '),
  })

  // 3. 为什么 --------------------------------------------------------------
  const thesis = text(advice.thesis)
  const evidenceKeys = advice.evidence ? Object.keys(advice.evidence).filter((k) => advice.evidence[k] !== null) : []
  if (!thesis) missing.push('理由')
  if (evidenceKeys.length === 0) missing.push('证据链')
  if (!CONFIDENCE_LABEL[advice.confidence]) missing.push('置信度')
  elements.push({
    key: 'why',
    label: '为什么',
    value: thesis || '—',
    hint: `证据：${evidenceKeys.length ? evidenceKeys.join('、') : '无'} · ${CONFIDENCE_LABEL[advice.confidence] ?? '置信度缺失'}`,
  })

  // 4. 错了怎么办 ----------------------------------------------------------
  if (advice.side === 'buy') {
    const stop = num(advice.stop_loss)
    const stopInvalid = stop !== null && stop > 0 && price !== null && stop >= price
    if (stop === null || stop <= 0) {
      missing.push('止损位（买入必填）')
    } else if (stopInvalid) {
      missing.push('有效止损位（当前止损不低于现价）')
    }
    const worst = price !== null && stop !== null && stop > 0 && stop < price && qty > 0 ? (price - stop) * qty : null
    elements.push({
      key: 'downside',
      label: '错了怎么办',
      value:
        stop === null
          ? '—'
          : stopInvalid
            ? `止损 ${stop}（无效：不低于现价）`
            : `止损 ${stop}${worst === null ? '' : ` · 最坏 亏 ${yuan(worst)}`}`,
      hint: stopInvalid
        ? '止损位不低于现价，算不出最坏亏损；需要 Agent 重新给出止损'
        : worst === null
          ? '缺少止损位或现价，算不出最坏亏损金额'
          : `跌破 ${stop} 时按计划离场，最大亏损 ${yuan(worst)}（未含手续费滑点）`,
    })
  } else {
    elements.push({
      key: 'downside',
      label: '错了怎么办',
      value: '卖出建议',
      hint: stopText(advice) || '卖出建议不适用买入止损位；退出后若继续上涨即为判断错误',
    })
  }

  // 5. 谁批准 --------------------------------------------------------------
  const trust = ctx.trust
  if (!trust) missing.push('信任等级')
  if (account === null) missing.push('账户信息（谁批准）')
  const extra: string[] = []
  if (!ctx.limits) {
    missing.push('风控闸门配置')
  } else {
    const limits = ctx.limits
    if (amount !== null && limits.max_order_value !== null && amount > limits.max_order_value) {
      blockers.push(`金额 ${yuan(amount)} 超单笔上限 ${limits.max_order_value}`)
    }
    if (limits.max_qty !== null && qty > limits.max_qty) {
      blockers.push(`数量 ${qty} 超单笔上限 ${limits.max_qty}`)
    }
    if (limits.allowed_symbols.length && symbol && !limits.allowed_symbols.includes(symbol)) {
      blockers.push(`${symbol} 不在风控白名单内`)
    }
    if (afterWeight !== null && afterWeight >= 50) extra.push('集中度 ≥ 50%，触发额外校验')
    if (limits.max_order_value === null && limits.max_qty === null && limits.daily_cap === null) {
      extra.push('风控未配置单笔/日额度/数量上限，当前只靠 dry_run 审计')
    }
    if (amount !== null && limits.max_order_value !== null && amount >= limits.max_order_value * 0.5) {
      extra.push('金额 ≥ 单笔上限 50%，按大额处理')
    }
    if (
      amount !== null &&
      limits.daily_cap !== null &&
      limits.daily_used !== null &&
      limits.daily_used + amount > limits.daily_cap
    ) {
      extra.push('超出当日剩余额度')
    }
    if (!limits.trader_online) extra.push('执行通道离线，确认后无法提交，只能进审计')
    if (limits.dry_run) extra.push('dry_run：下单只会被审计，不会真正提交')
  }
  elements.push({
    key: 'approval',
    label: '谁批准',
    value: account ? `${account.source === 'live' ? '券商账户' : '本机模拟盘'} · ${trust?.current_level ?? '等级未知'}` : '—',
    hint: [
      cash === null ? '可用资金未知' : `可用资金 ${yuan(cash)}`,
      extra.join('；'),
    ]
      .filter(Boolean)
      .join(' · '),
  })

  const ready = missing.length === 0
  return {
    ready,
    elements,
    missing,
    blockers,
    note: ready
      ? `${account?.source === 'live' ? '券商持仓' : '模拟盘台账'}口径 · 确认前请逐项核对`
      : `信息不足，无法确认：缺 ${missing.join('、')}`,
  }
}

function stopText(advice: LocalAdvice): string {
  const stop = num(advice.stop_loss)
  return stop === null ? '' : `参考止损 ${stop}`
}
