/**
 * 运行大屏「信号 / 成交」计数。
 *
 * 引擎把模拟成交结果写在 signal 事件的 `detail`（JSON 文本）里，形如
 * `{"execution":"filled","qty":1700,...}`，并不会单独产出 `kind='order'`
 * 事件。历史上大屏直接数 `kind==='order'`，于是永远显示「信号 N / 成交 0」。
 * 这里统一判据，供组件与单测共用。
 */
export interface RuntimeEventLike {
  kind?: string
  detail?: unknown
}

/** detail 可能是对象（Tauri 直连）或 JSON 文本（HTTP 接口），统一解析成对象。 */
export function parseEventDetail(raw: unknown): Record<string, unknown> {
  if (raw && typeof raw === 'object') return raw as Record<string, unknown>
  if (typeof raw === 'string' && raw.trim()) {
    try {
      const parsed = JSON.parse(raw) as unknown
      return parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : {}
    } catch {
      return {}
    }
  }
  return {}
}

/** 是否为「已产生成交/委托」的事件：order 事件，或 execution 为 filled/submitted 的信号。 */
export function isExecutionEvent(event: RuntimeEventLike): boolean {
  if (event.kind === 'order') return true
  if (event.kind !== 'signal') return false
  const execution = String(parseEventDetail(event.detail).execution || '')
  return execution === 'filled' || execution === 'submitted'
}

export function countExecutionEvents(events: readonly RuntimeEventLike[]): number {
  return events.filter(isExecutionEvent).length
}

export interface RuntimeEventTextLike extends RuntimeEventLike {
  side?: string
  qty?: number
  price?: number
}

/**
 * 决策栈每行右侧的文案。
 *
 * 引擎的 info 事件（如 `{"event":"waiting_open","note":"等待开盘 09:30"}`）
 * 没有 side/qty/price，历史上模板直接拼 `{{ side }} {{ qty }} @ {{ price }}`，
 * 大屏于是整列都显示「" " 0 @ 0」这种无意义碎片。这里按有无成交要素分流：
 * - 有方向且有数量：`买 1700 @ 12.34`（模拟成交也能看出量价）；
 * - 没有成交要素：退回 detail 里的人话（note / reason / message / event），
 *   再退回 detail 的键值对，最后才是一个破折号。
 */
export function eventDetailText(event: RuntimeEventTextLike): string {
  const side = String(event.side || '').trim()
  const qty = Number(event.qty) || 0
  const price = Number(event.price) || 0
  if (side && qty > 0) {
    const qtyText = Number.isInteger(qty) ? String(qty) : qty.toFixed(2)
    return price > 0 ? `${side} ${qtyText} @ ${price.toFixed(2)}` : `${side} ${qtyText}`
  }

  const detail = parseEventDetail(event.detail)
  for (const key of ['note', 'reason', 'message', 'msg', 'event']) {
    const v = detail[key]
    if (typeof v === 'string' && v.trim()) return v.trim()
  }
  const pairs = Object.entries(detail)
    .filter(([, v]) => typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean')
    .map(([k, v]) => `${k}=${String(v)}`)
  if (pairs.length) return pairs.slice(0, 3).join(' · ')

  const raw = typeof event.detail === 'string' ? event.detail.trim() : ''
  if (raw) return raw.length > 48 ? `${raw.slice(0, 48)}…` : raw
  return '—'
}
