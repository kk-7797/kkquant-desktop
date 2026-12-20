/**
 * 数据能力行展示格式化（B3-4-3b）。
 *
 * 从 Settings.vue 下沉的纯函数：只做状态→色调、来源/最近成功/失败原因/使用限制/字段/历史口径
 * 的文案推导，不碰 ref、请求、ElMessage 与路由。动作判定仍在 `capability-action.ts`。
 */
import type { CapabilityItem } from '@/api/modules/data-capability'

export type CapTone = 'ok' | 'warn' | 'error' | 'muted'

/** 能力状态 → 行内色调徽标 */
export function capTone(status: string): CapTone {
  if (status === 'ok') return 'ok'
  if (status === 'degraded' || status === 'throttled') return 'warn'
  if (status === 'unknown' || status === 'planned' || status === 'unconfigured') return 'muted'
  return 'error'
}

/** 来源名：规划中给「未接入」；来源自身状态与能力状态不一致时才补一句状态说明 */
export function capSource(cap: CapabilityItem): string {
  if (cap.planned) return '未接入'
  const cell = cap.providers.find((p) => p.status === cap.status) || cap.providers[0]
  if (!cell) return '无来源'
  if (cell.status === 'planned') return `${cell.label}（规划中）`
  // 右侧已经有独立的状态徽标（cap.statusLabel），这里再拼一遍会显示成
  // 「kkdate 本机行情网关 · 异常异常」；只有来源自身状态和能力状态不一致时
  // 才需要补一句说明。
  if (cell.statusLabel === cap.statusLabel) return cell.label
  return `${cell.label} · ${cell.statusLabel}`
}

/** 最近一次成功时间：优先取 ok 来源，否则取任意带 lastOkAt 的来源；格式化到分钟 */
export function capLastOk(cap: CapabilityItem): string {
  const cell =
    cap.providers.find((p) => p.lastOkAt && p.status === 'ok') ||
    cap.providers.find((p) => p.lastOkAt) ||
    null
  const stamp = cap.asOf || cell?.lastOkAt
  return stamp ? stamp.replace('T', ' ').slice(0, 16) : ''
}

/** 悬停里的失败原因：取第一个带 errorMessage 的来源 */
export function capError(cap: CapabilityItem): string {
  const cell = cap.providers.find((p) => p.errorMessage) || null
  return cap.degradedReason || (cell ? cell.errorMessage : '')
}

/** 来源自带的使用限制（公共源）：悬停里说清楚，别让人以为可以随便再分发 */
export function capCompliance(cap: CapabilityItem): string {
  const cell = cap.providers.find((p) => p.compliance) || null
  return cell?.compliance || ''
}

/** 字段清单：空数组占位 — */
export function capFieldsText(cap: CapabilityItem): string {
  return cap.fields.length ? cap.fields.join(' / ') : '—'
}

/** 历史覆盖深度：0 仅当日；满 365 天折算年，否则按天 */
export function capHistoryText(cap: CapabilityItem): string {
  if (!cap.historyDepthDays) return '仅当日'
  if (cap.historyDepthDays >= 365) return `约 ${Math.floor(cap.historyDepthDays / 365)} 年`
  return `${cap.historyDepthDays} 天`
}
