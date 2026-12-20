/**
 * B3-4-4 RunsView 纯展示/格式化函数（从 `views/agent/RunsView.vue` 下沉，行为不变）。
 */
import { channelLabelText } from './channel-label'
import { capabilityLabel } from './capability-labels'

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

/** sim 走本地账本；live 显示通道名（白名单内通道才有值） */
export function channelText(run: { mode?: string; channel?: string | null }): string {
  if (run.mode !== 'live') return '本地模拟盘'
  return channelLabelText(run.channel)
}

/** 详情/事件 detail JSON 解析：解析失败回退空对象，不让详情页抛错 */
export function safeDetail(raw: string): Record<string, unknown> {
  try {
    return JSON.parse(raw) as Record<string, unknown>
  } catch {
    return {}
  }
}

/** 执行账户展示名：未指定给占位；找到账户优先名称，缺名退回账户序号；找不到回退 slot */
export function accountLabel(
  accounts: Array<{ slot?: number; name?: string }>,
  slot?: number
): string {
  if (!slot) return '未指定'
  const a = accounts.find((x) => x.slot === slot)
  return a ? `${a.name || '账户 ' + a.slot}（slot ${slot}）` : `slot ${slot}`
}

/** 列表里是否有运行中的实盘：有就一直挂红色横幅 */
export function hasLiveRunning(runs: Array<{ mode?: string; status?: string }>): boolean {
  return runs.some((r) => r.mode === 'live' && r.status === 'running')
}

/** 列表按模式过滤：`''`（全部）原样返回；sim/live 按 mode 精确匹配 */
export function visibleRunsOf<T extends { mode?: string }>(runs: T[], filter: 'sim' | 'live' | ''): T[] {
  return filter ? runs.filter((r) => r.mode === filter) : runs
}

type RunEventView = {
  kind: string
  side: string
  qty: number
  price: number
  detail: string
}

const EVENT_TAG: Record<string, 'success' | 'danger' | 'warning' | 'info'> = {
  signal: 'success',
  error: 'danger',
  order: 'warning',
  info: 'info',
}

/** 事件时间线标签色：未知类型回退 info */
export function eventTagOf(kind: string): 'success' | 'danger' | 'warning' | 'info' {
  return EVENT_TAG[kind] || 'info'
}

/** 事件时间线文案；run 为当前详情运行（started 分支取通道名），行为与原页面函数一致 */
export function eventText(
  ev: RunEventView,
  run: { mode?: string; channel?: string | null }
): string {
  if (ev.kind === 'signal') {
    const d = safeDetail(ev.detail)
    return `${ev.side === 'buy' ? '买入' : '卖出'} ${ev.qty} 股 @ ${ev.price.toFixed(2)}（信号日 ${String(d.signalDate || '—')}）`
  }
  if (ev.kind === 'error') {
    const d = safeDetail(ev.detail)
    return String(d.reason || d.error || ev.detail || '未知错误')
  }
  const d = safeDetail(ev.detail)
  if (d.event === 'started') {
    const source = d.symbolsSource === 'strategy'
      ? ' · 标的取自策略'
      : d.symbolsSource === 'auto'
        ? ' · 自动选股'
        : ''
    return `运行启动（${modeMeta(String(d.mode)).label} · ${channelText(run)}${source}）`
  }
  if (d.event === 'auto_universe') {
    return String(d.note || `自动选股完成：选中 ${(d.selected as unknown[] | undefined)?.length ?? 0} 只`)
  }
  if (d.event === 'stopped') return '运行停止'
  if (d.event === 'tick_skipped') {
    const items = Array.isArray(d.items) ? (d.items as Array<{ symbol?: string; reason?: string }>) : []
    const reason = String(items[0]?.reason || '')
    const symbol = String(items[0]?.symbol || '')
    return `本次跳过${symbol ? `（${symbol}）` : ''}：${reason || '未知原因'}`
  }
  return ev.detail || '—'
}

/**
 * 列表"运行情况"列文本：running 按阶段给前缀（等待开盘 / 盯盘中）+ tick 次数与最近时间；
 * 非 running 给停止时间。error 分支（红色 .err）由页面模板保留，不在此处理。
 */
export function runPhaseText(row: {
  status?: string
  phase?: string
  nextOpenAt?: string
  tickCount?: number
  lastTickAt?: string
  stoppedAt?: string
}): string {
  if (row.status === 'running') {
    const prefix = row.phase === 'waiting_open'
      ? `等待开盘 ${(row.nextOpenAt || '').slice(11, 16) || '09:30'} · `
      : row.phase === 'trading'
        ? '盯盘中 · '
        : ''
    const recent = row.lastTickAt ? ` · 最近 ${row.lastTickAt.slice(11, 19)}` : ''
    return `${prefix}已执行 ${row.tickCount ?? 0} 次 tick${recent}`
  }
  return `停止于 ${row.stoppedAt ? row.stoppedAt.slice(0, 19) : '—'}`
}

export interface StrategyDataReqs {
  required?: unknown
  optional?: unknown
  inferred?: boolean
  historyBars?: number
  crossSection?: boolean
}

/** 横截面策略：标的池作为整体传给策略，不能只填一只 */
export function isCrossSectionOf(req: StrategyDataReqs | null | undefined): boolean {
  return Boolean(req?.crossSection)
}

/** 数据契约摘要：启动前让用户看到策略到底要什么数据；无必需/可选项返回空串 */
export function strategyDataNoteText(req: StrategyDataReqs | null | undefined): string {
  const m = req ?? {}
  const required = Array.isArray(m.required) ? m.required.map((c) => capabilityLabel(String(c))) : []
  const optional = Array.isArray(m.optional) ? m.optional.map((c) => capabilityLabel(String(c))) : []
  if (!required.length && !optional.length) return ''
  const tail = [m.inferred ? '按存量策略推断' : '', m.historyBars ? `至少 ${m.historyBars} 根日线` : '']
    .filter(Boolean)
    .join(' · ')
  return `数据需求：${required.join('、') || '无'}${optional.length ? `；可选：${optional.join('、')}` : ''}${tail ? `（${tail}）` : ''}`
}