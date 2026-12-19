/**
 * 本地数据仓质量问题文案（B3-4-3b）。
 *
 * 从 Settings.vue 下沉的纯函数：把后端事件类型 / 缺口原因翻成可读中文，
 * gap 事件把 missing 数量带上；不碰 ref、请求与路由。
 */
import type { DataQualityEvent } from '@/api/modules/data-capability'

const QUALITY_TEXT: Record<string, string> = {
  degraded: '降级使用本地缓存',
  inconsistent: '本地与网关抽样不一致',
  gap: '区间交易日缺失',
  sync_failed: '预暖失败',
  history_shortfall: '缓存覆盖不足'
}

/** 事件类型 → 可读中文；未登记的类型原样回传，不伪装成已知问题 */
export function qualityText(kind: string): string {
  return QUALITY_TEXT[kind] || kind
}

/** gap 事件带 missing 数量，直接显示「缺 N 个交易日」比只写类型更有用 */
export function qualityEventText(event: DataQualityEvent): string {
  const base = qualityText(event.kind)
  if (event.kind !== 'gap') return base
  const missing = Number(event.detail?.missing || 0)
  return missing > 0 ? `${base} · 缺 ${missing} 个交易日` : base
}

/** 缺口原因来自后端，直接在页面展示原始字符串会露出 `calendar_gap:missing=3`。 */
export function gapReasonText(reason: string): string {
  if (reason.startsWith('calendar_gap')) return '交易日历缺口'
  if (reason.startsWith('history_shortfall')) return '缓存历史不足'
  if (reason.startsWith('gateway_unavailable')) return '网关不可用'
  return reason || '覆盖缺口'
}
