/**
 * 回答数字校验（number fidelity）：把模型回答里的每个数字，和本轮真实工具返回
 * 对一遍，对不上的就地补一个「（未核实）」，并在气泡底部给出「本轮 N 个数字 ·
 * 未核实 M 处」。借鉴 Vibe-Research 的 `orchestrator/src/number_fidelity.ts`，
 * 只保留纯函数部分（可单测、无副作用）。
 *
 * 设计取舍：
 * - **只标注、不删正文**。找不到出处不等于数字错（可能来自模型自己的常识、
 *   用户原话，或工具结果被 6000 字截断），删掉反而让结论不完整。
 * - **量级按单位换算**。「120 亿元」和工具里的 `12000000000` 视为一致；
 *   若库里只有 `120`，标「量级可能不一致」而不是笼统的「未核实」。
 * - **百分比双向匹配**。回答写「12.34%」，库里可能是 `0.1234` 或 `12.34`。
 * - **豁免结构化数字**：日期/时间、年份、6 位股票代码、0–12 的裸整数
 *   （「3 条」「5 日」这类计数和序号），避免满屏噪音。
 */

/** 相对容差：0.5%（展示层保留两位小数带来的误差在这个量级内） */
export const NUMBER_TOLERANCE = 0.005
/** 裸整数（无单位）不超过这个值时视为计数/序号，不做校验 */
export const BARE_COUNT_MAX = 12

export interface NumberToken {
  /** 原文数字片段（含千分位，不含单位） */
  raw: string
  /** 去千分位后的数值 */
  value: number
  /** 紧随其后的单位（万亿/亿/万/%/倍/元/元每股），没有就是空串 */
  unit: string
  /** 换算到基本单位后的数值：万=1e4、亿=1e8、万亿=1e12；无单位等于 value */
  base: number
  /** 在原文中的起始下标 */
  start: number
  /** 在原文中的结束下标（不含），单位一并计入 */
  end: number
}

export type FidelityReason = 'not_found' | 'magnitude'

export interface FidelityIssue {
  /** 原文数字片段 */
  raw: string
  value: number
  unit: string
  /** 前后各 10 字的上下文，便于用户在详情里定位 */
  context: string
  reason: FidelityReason
  /** 数字片段在回答里的结束下标（插入标注用） */
  end: number
}

export interface FidelityReport {
  /** 参与校验的数字个数（已扣除豁免项） */
  total: number
  /** 能在证据池里找到出处的个数 */
  matched: number
  issues: FidelityIssue[]
  /** 已插入「（未核实）」标注的正文 */
  annotated: string
}

export interface EvidencePool {
  values: number[]
}

const UNIT_PATTERN = '万亿|亿|万|％|%|倍|元\\/股|元'
const NUMBER_PATTERN = new RegExp(
  `(?<![\\d.])(-?\\d[\\d,]*(?:\\.\\d+)?)(\\s*(?:${UNIT_PATTERN}))?`,
  'g',
)

/** 证据池上限：单个工具返回可能是几千行行情，截断后足够覆盖回答里的数字 */
const MAX_POOL_VALUES = 20000
const MAX_COLLECT_DEPTH = 6
const MAX_COLLECT_ITEMS = 5000

function normalizeUnit(rawUnit: string | undefined): string {
  const unit = (rawUnit ?? '').trim()
  return unit === '％' ? '%' : unit
}

function scaleOf(unit: string): number {
  if (unit === '万亿') return 1e12
  if (unit === '亿') return 1e8
  if (unit === '万') return 1e4
  return 1
}

/**
 * 扫出正文里的所有数字（含被豁免的那些）。
 * 证据池解析字符串时也用它，所以这里不做豁免过滤。
 */
export function scanNumbers(text: string): NumberToken[] {
  if (!text) return []
  const tokens: NumberToken[] = []
  for (const match of text.matchAll(NUMBER_PATTERN)) {
    const raw = match[1]
    if (!raw) continue
    const value = Number(raw.replace(/,/g, ''))
    if (!Number.isFinite(value)) continue
    const unit = normalizeUnit(match[2])
    const start = match.index ?? 0
    tokens.push({
      raw,
      value,
      unit,
      base: value * scaleOf(unit),
      start,
      end: start + match[0].length,
    })
  }
  return tokens
}

/**
 * 结构化数字豁免：日期/时间片段、年份、股票代码、小整数计数。
 * 这些数字即使工具里没有，也不该算作「没出处」。
 */
export function isExemptNumber(token: NumberToken, text: string): boolean {
  if (token.unit) return false
  const digits = token.raw.replace(/,/g, '')
  if (!/^\d+$/.test(digits)) return false
  const numeric = Number(digits)
  if (digits.length === 4 && numeric >= 1900 && numeric <= 2100) return true
  // 6 位裸数字基本是股票代码（600519 / 000001）
  if (digits.length === 6) return true
  if (numeric <= BARE_COUNT_MAX) return true
  // 日期、时间、区间的邻接字符（2026-12-14、09:30、3.5-4.2）
  const before = text.slice(Math.max(0, token.start - 1), token.start)
  const after = text.slice(token.end, token.end + 1)
  if (/[\d:.-]/.test(before) || /[\d:.-]/.test(after)) return true
  return false
}

/** 参与校验的数字（已扣除豁免项） */
export function extractNumbers(text: string): NumberToken[] {
  return scanNumbers(text).filter((token) => !isExemptNumber(token, text))
}

/** 递归收集工具返回里的数值叶子；字符串里的数字也解析出来（toolDetail 是 JSON 文本） */
export function collectNumbers(
  value: unknown,
  out: number[] = [],
  depth = 0,
): number[] {
  if (out.length >= MAX_POOL_VALUES) return out
  if (typeof value === 'number') {
    if (Number.isFinite(value)) out.push(value)
    return out
  }
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if (/^-?\d+(?:\.\d+)?$/.test(trimmed)) {
      const parsed = Number(trimmed)
      if (Number.isFinite(parsed)) out.push(parsed)
      return out
    }
    for (const token of scanNumbers(value)) {
      out.push(token.value, token.base)
      if (token.unit === '%') out.push(token.value / 100)
    }
    return out
  }
  if (value === null || typeof value !== 'object' || depth >= MAX_COLLECT_DEPTH) return out
  if (Array.isArray(value)) {
    for (const item of value.slice(0, MAX_COLLECT_ITEMS)) collectNumbers(item, out, depth + 1)
    return out
  }
  for (const item of Object.values(value as Record<string, unknown>)) {
    collectNumbers(item, out, depth + 1)
  }
  return out
}

/**
 * 建本轮证据池：用户原话 + 每个工具结果（对象或 JSON 文本）。
 * 用户原话也算证据——他说的数字模型复述一遍不算幻觉。
 */
export function buildPool(entries: unknown[]): EvidencePool {
  const values: number[] = []
  for (const entry of entries) collectNumbers(entry, values)
  return { values: Array.from(new Set(values)) }
}

function within(candidate: number, values: number[]): boolean {
  const tolerance = Math.max(Math.abs(candidate) * NUMBER_TOLERANCE, 1e-6)
  for (const value of values) {
    if (Math.abs(value - candidate) <= tolerance) return true
  }
  return false
}

/** 一个数字可能对应的几种写法：原值、换算后的基本单位、百分数转小数 */
function candidatesOf(token: NumberToken): number[] {
  const candidates = [token.value, token.base]
  if (token.unit === '%') candidates.push(token.value / 100)
  return candidates
}

function classify(token: NumberToken, values: number[]): 'ok' | 'magnitude' | 'none' {
  for (const candidate of candidatesOf(token)) {
    if (within(candidate, values)) return 'ok'
  }
  // 量级错位：正文写了「12 亿元」，库里只有 12（或反之），提示补/去量级
  for (const candidate of candidatesOf(token)) {
    for (const factor of [1e4, 1e8, 1e12]) {
      if (within(candidate / factor, values) || within(candidate * factor, values)) {
        return 'magnitude'
      }
    }
  }
  return 'none'
}

function contextOf(text: string, token: NumberToken): string {
  const head = text.slice(Math.max(0, token.start - 10), token.start)
  const tail = text.slice(token.end, Math.min(text.length, token.end + 10))
  return `${head}${text.slice(token.start, token.end)}${tail}`.replace(/\s+/g, ' ').trim()
}

const MARK = '（未核实）'

/**
 * 校验一段回答，返回带标注的正文 + 统计。
 * 标注从后往前插，避免前面的插入把后面的下标顶偏。
 */
export function annotateText(text: string, pool: EvidencePool): FidelityReport {
  const tokens = extractNumbers(text)
  const issues: FidelityIssue[] = []
  for (const token of tokens) {
    const verdict = classify(token, pool.values)
    if (verdict === 'ok') continue
    issues.push({
      raw: token.raw,
      value: token.value,
      unit: token.unit,
      context: contextOf(text, token),
      reason: verdict === 'magnitude' ? 'magnitude' : 'not_found',
      end: token.end,
    })
  }
  let annotated = text
  for (const issue of [...issues].sort((a, b) => b.end - a.end)) {
    annotated = `${annotated.slice(0, issue.end)}${MARK}${annotated.slice(issue.end)}`
  }
  return {
    total: tokens.length,
    matched: tokens.length - issues.length,
    issues,
    annotated,
  }
}

/**
 * 开关：默认开启，`localStorage.kk_number_fidelity = '0'` 可关。
 * 前端读不到进程环境变量，所以这里用本地开关而非 `QD_AGENT_FIDELITY`；
 * 计划文档里的环境变量留给引擎侧的能力开关。
 */
export function isNumberFidelityEnabled(): boolean {
  try {
    if (typeof localStorage === 'undefined') return true
    return localStorage.getItem('kk_number_fidelity') !== '0'
  } catch {
    return true
  }
}
