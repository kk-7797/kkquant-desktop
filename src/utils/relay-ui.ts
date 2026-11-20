/**
 * 中继（relay）页面通用 UI 工具
 * - 时间解析/格式化（兼容后端 "yyyy-MM-dd HH:mm:ss" 非 ISO 输出，Safari/Firefox 也能解析）
 * - 设备/Key 状态 → Element Plus tag 类型映射
 */

export function toTimestamp(ts?: number | string | null): number {
  if (ts === null || ts === undefined || ts === '') return 0
  if (typeof ts === 'number') return ts > 1e12 ? ts / 1000 : ts
  const raw = String(ts).trim()
  const normalized = raw.includes('T') ? raw : raw.replace(' ', 'T')
  let parsed = Date.parse(normalized)
  if (Number.isNaN(parsed)) parsed = Date.parse(raw.replace(/-/g, '/'))
  return Number.isNaN(parsed) ? 0 : parsed / 1000
}

export function formatTime(ts?: number | string | null): string {
  const sec = toTimestamp(ts)
  return sec ? new Date(sec * 1000).toLocaleString('zh-CN') : '-'
}

/** 设备在线状态 / 配对状态 → tag 类型 */
export function statusTagType(status?: string): 'success' | 'warning' | 'danger' | 'info' | 'primary' {
  switch ((status ?? '').toUpperCase()) {
    case 'ONLINE':
    case 'BOUND':
    case 'APPLIED':
      return 'success'
    case 'PENDING':
    case 'CREATED':
      return 'warning'
    case 'OFFLINE':
    case 'REVOKED':
    case 'FAILED':
      return 'danger'
    case 'UNBOUND':
    default:
      return 'info'
  }
}

/** 布尔 → tag 类型 */
export function boolTagType(v?: boolean | number | null): 'success' | 'danger' | 'info' {
  if (v === true || v === 1) return 'success'
  if (v === false || v === 0) return 'danger'
  return 'info'
}

export async function copyText(text: string, successMsg = '已复制到剪贴板'): Promise<void> {
  try {
    await navigator.clipboard.writeText(text)
  } catch {
    const ta = document.createElement('textarea')
    ta.value = text
    document.body.appendChild(ta)
    ta.select()
    document.execCommand('copy')
    document.body.removeChild(ta)
  }
  // 调用方自行提示
  void successMsg
}
