/**
 * B3-4-4 RunsView 纯展示/格式化函数（从 `views/agent/RunsView.vue` 下沉，行为不变）。
 */

export function modeMeta(mode: string): { label: string; tag: 'success' | 'danger' } {
  return mode === 'live'
    ? { label: '实盘', tag: 'danger' }
    : { label: '模拟', tag: 'success' }
}

export function statusMeta(status: string): { label: string; tag: 'success' | 'info' | 'danger' } {
  if (status === 'running') return { label: '运行中', tag: 'success' }
  if (status === 'error') return { label: '异常', tag: 'danger' }
  return { label: '已停止', tag: 'info' }
}

/** 金额展示：0 表示账户还没分配额度 */
export function moneyText(v: number | string | null | undefined): string {
  const n = Number(v ?? 0)
  return n > 0
    ? n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
    : '未分配'
}

/** 券商/受控端可用资金文案；缺失保持占位 */
export function liveFundsText(v: number | null | undefined): string {
  if (v === null || v === undefined) return '—'
  return v.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

/** 金额保留两位小数：券商可用资金可能是 0.01 这类小数，不能用 floor 抹成 0 */
export function roundMoney(v: number): number {
  return Math.round(v * 100) / 100
}

/** 策略自带标的：假设里的 symbol 优先，其次 params.symbol / code；没有就返回空 */
export function strategySymbolOf(row?: { params?: unknown } | null): string {
  const params = (row?.params || {}) as Record<string, unknown>
  const assumptions = (params.assumptions as Record<string, unknown> | undefined) || {}
  const raw = assumptions.symbol ?? params.symbol ?? params.code
  return raw === undefined || raw === null ? '' : String(raw).trim()
}

/** 横截面策略的标的池：契约里已有 2 只以上就带出；否则留空走整池自动选股 */
export function crossSymbolsOf(row?: { data_requirements?: unknown } | null): string {
  const m = (row?.data_requirements || {}) as {
    crossSection?: boolean
    universe?: { symbols?: unknown }
  }
  if (!m.crossSection) return ''
  const symbols = Array.isArray(m.universe?.symbols)
    ? m.universe!.symbols.map((s) => String(s).trim()).filter(Boolean)
    : []
  return symbols.length >= 2 ? symbols.join(',') : ''
}

/** 列表/详情里的标的文案：空标的不是"策略自带"，而是"自动选股" */
export function symbolText(row: { symbols?: string[] | null; symbolsSource?: string | null }): string {
  const joined = (row.symbols || []).join('、')
  if (joined) return joined
  return row.symbolsSource === 'auto' ? '自动选股' : '策略自带'
}