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
