/**
 * 占位语统一口径（P0-1.4）
 *
 * 项目一贯规则：算不出来的指标不补 0，没结算的流水不写已结算。
 * 这里沉淀五类占位语与判定函数，避免每个页面各写一套，
 * 也避免「0 值冒充数据」再次出现。
 *
 * 两类缺失是有意区分的：
 * - `metric`（`—`）：绩效指标没有定义（净值不足两点、无波动、无回撤）；
 * - `missing`（`--`）：交易字段确实缺失（委托价、成交量、成本）。
 */

export const PLACEHOLDER = {
  /** 指标算不出来（图表/卡片短形态） */
  metric: '—',
  /** 算不出来（白话，用在门槛、胜率这类必须显性说明的位置） */
  unknown: '判不了',
  /** 交易字段缺失 */
  missing: '--',
  /** 流水尚未结算 */
  pending: '待结算',
  /** 行情不可用，价格无从谈起 */
  unavailable: '不可用',
  /** 引擎冷启动宽限期内 */
  starting: '启动中',
  /** 引擎已起、交易端还在建链 */
  connecting: '连接中'
} as const

export type PlaceholderKind =
  | 'metric'
  | 'unknown'
  | 'missing'
  | 'pending'
  | 'unavailable'
  | 'starting'
  | 'connecting'

function isBlank(value: unknown): boolean {
  return value == null || (typeof value === 'number' && Number.isNaN(value))
}

/** 指标值：缺失 → `—`；真实 0 必须原样返回 */
export function metricOrPlaceholder(
  value: number | null | undefined,
  format?: (v: number) => string
): string {
  if (isBlank(value)) return PLACEHOLDER.metric
  const n = value as number
  return format ? format(n) : String(n)
}

/**
 * 结算状态：未结算 → `待结算`。
 *
 * 兼容三种入参：null/空串（没有结算字段）、`pending`（引擎值）、
 * 已是中文「待结算」（幂等，调用方不必先判断）。
 */
export function settlementOrPending(settlement: string | null | undefined): string {
  if (settlement == null) return PLACEHOLDER.pending
  const text = String(settlement).trim()
  if (!text) return PLACEHOLDER.pending
  if (text === 'pending' || text === PLACEHOLDER.pending) return PLACEHOLDER.pending
  return text
}

/**
 * 行情价格：行情不在线时**任何价格都不返回**（包括 0 和上一个缓存价）。
 * 在线但该标的没报价时返回 `--`。
 */
export function marketPriceOrUnavailable(
  online: boolean,
  price: number | null | undefined
): string {
  if (!online) return PLACEHOLDER.unavailable
  if (isBlank(price)) return PLACEHOLDER.missing
  return String(price)
}

export interface EngineStateInput {
  /** 冷启动宽限期（30s 内连不上按「启动中」处理） */
  warming?: boolean
  /** 引擎健康、交易端 session 还在建链 */
  detecting?: boolean
  online?: boolean
}

/** 引擎三态 + 冷启动两态的统一文案，禁止在首帧闪「未连接」 */
export function engineStateText({ warming, detecting, online }: EngineStateInput): string {
  if (online) return '已连接'
  if (warming) return PLACEHOLDER.starting
  if (detecting) return PLACEHOLDER.connecting
  return '未连接'
}

/** 组件用的统一解析：有值就渲染值，缺值按 kind 渲染占位语 */
export function resolvePlaceholderText(
  value: number | string | null | undefined,
  kind: PlaceholderKind = 'missing',
  suffix = ''
): string {
  if (isBlank(value)) return PLACEHOLDER[kind]
  return `${value}${suffix}`
}