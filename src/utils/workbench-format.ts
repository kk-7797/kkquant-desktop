/**
 * Workbench（本地 agent 工作台）展示层纯函数（B3-4-0 下沉）
 *
 * 只搬结构、不改语义：入参纯函数、无副作用、不碰响应式状态与 DOM。
 * 注意：这里的 `fmtMoney` 是「¥ n,nnn.nn」金额展示口径，缺值 → `—`；
 * 与 `utils/personal-workbench.ts` 的 `formatMoney`（带符号 / 万元 / 「元」后缀）
 * 是两套口径，**不可合并**，调用方按页面既有展示选择。
 */
import { PLACEHOLDER } from '@/utils/placeholder'

/**
 * 金额展示：`¥ n,nnn.nn`；`null / undefined / NaN / 非有限数` → `—`（缺值不补 0）。
 */
export function fmtMoney(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return PLACEHOLDER.metric
  return `¥ ${Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

/**
 * 涨跌语义色：正数 up、负数 down、0 flat；缺值 muted。
 * 跟表格与曲线同一套方向口径；A 股红涨绿跌由样式层按 up/down 映射。
 */
export function signClass(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return 'muted'
  return Number(v) > 0 ? 'up' : Number(v) < 0 ? 'down' : 'flat'
}

/** ISO 时间抽 `HH:mm`；空值 → `—`。 */
export function shortTime(iso?: string | null): string {
  if (!iso) return PLACEHOLDER.metric
  const m = iso.match(/T?(\d{2}:\d{2})/)
  return m ? m[1] : iso
}

/**
 * 券商快照时间标签：空值 → `—`；可解析的时间按本地 `HH:mm` 展示；
 * 解析不通过（坏串）原样返回，不把坏日期渲染成 Invalid Date。
 */
export function snapshotTimeLabel(raw?: string | null): string {
  if (!raw) return PLACEHOLDER.metric
  const d = new Date(raw)
  return Number.isNaN(d.getTime())
    ? String(raw)
    : d.toLocaleTimeString('zh-CN', { hour12: false, hour: '2-digit', minute: '2-digit' })
}

/** 运行阶段文案；入参只需 phase 与 status 两个字段（结构类型，避免反向依赖 API 类型）。 */
export function runPhaseText(r: { phase?: string; status: string }): string {
  if (r.phase === 'waiting_open') return '等开盘'
  if (r.status === 'running') return '运行中'
  if (r.status === 'error') return '异常'
  return '已停止'
}

/** 多键名取首个非空字符串；渠道字段命名不一，按候选键顺序兼容。 */
export function strAt(row: Record<string, unknown>, ...keys: string[]): string {
  for (const k of keys) {
    const v = row[k]
    if (v !== null && v !== undefined && String(v).trim() !== '') return String(v)
  }
  return ''
}

/** 多键名取首个有限数；都取不到 → `null`。 */
export function numAt(row: Record<string, unknown>, ...keys: string[]): number | null {
  for (const k of keys) {
    const n = Number(row[k])
    if (Number.isFinite(n)) return n
  }
  return null
}

/** 未知值转有限数；字符串先 `Number` 转换；非有限 → `null`。 */
export function numOrNull(value: unknown): number | null {
  const n = typeof value === 'string' ? Number(value) : value
  return typeof n === 'number' && Number.isFinite(n) ? n : null
}
