/**
 * 策略库聚合（2026-11-13 拍板：聚合展示）
 *
 * 两个库语义不同，不能只用一个计数糊过去：
 * - 本机库（quant-desk `/api/strategy`）：本机可跑回测、可做版本对照与回滚，草稿来源是「一句话生成」；
 * - 共享库（企业 kk-quant `strategy.get_history`）：团队/AI 沉淀的策略，只读，本机不能直接回测。
 *
 * 因此统一成同一份行模型，但保留 `origin` 字段，由页面用「来源」列区分。
 */
import { mcpClient } from '@/agent/runtime'
import { listLocalStrategies, type LocalStrategy } from '@/api/modules/local'
import { useUserStore } from '@/stores/user'

export type StrategyOrigin = 'local' | 'shared'

export interface LibraryStrategy {
  /** 跨库唯一键：`local:<id>` / `shared:<id>` */
  key: string
  name: string
  status: string
  version: number | null
  createdAt: string
  description: string
  origin: StrategyOrigin
  /** 本机策略保留原始对象（回测、版本对照要用）；共享策略只读 */
  local?: LocalStrategy
  /** 共享策略的原始行（展开预览源码时用） */
  raw?: Record<string, unknown>
}

export interface LibraryResult {
  items: LibraryStrategy[]
  localCount: number
  sharedCount: number
  /** 某一个库读取失败时带出来；两库互不影响 */
  errors: string[]
  /** 单机模式不连服务端，共享库（云端 MCP）不请求，页面据此把共享部分标成"需在线" */
  sharedLocked?: boolean
}

function sharedRows(raw: unknown): Array<Record<string, unknown>> {
  const r = (raw as { result?: unknown })?.result
  return Array.isArray(r) ? (r as Array<Record<string, unknown>>) : []
}

/** 并行取两库：任一失败不拖垮另一个，失败原因随结果返回给页面提示 */
export async function listLibraryStrategies(): Promise<LibraryResult> {
  const errors: string[] = []
  let localItems: LocalStrategy[] = []
  let rows: Array<Record<string, unknown>> = []

  // 单机模式零出网（2026-11-16）：共享库走云端 MCP（`strategy.get_history`），
  // 单机下不发这次请求，只读本机库；共享部分在页面上标"需在线"，不是错误。
  const standalone = useUserStore().isStandalone
  const [localRes, sharedRes] = await Promise.allSettled([
    listLocalStrategies(),
    standalone
      ? Promise.resolve(null)
      : mcpClient.callTool({ tool: 'strategy.get_history', arguments: {} }),
  ])

  if (localRes.status === 'fulfilled') {
    localItems = localRes.value.items ?? []
  } else {
    errors.push(`本机库读取失败：${(localRes.reason as Error)?.message || '接口异常'}`)
  }

  if (!standalone) {
    if (sharedRes.status === 'fulfilled') {
      rows = sharedRows(sharedRes.value)
    } else {
      errors.push(`共享库读取失败：${(sharedRes.reason as Error)?.message || '接口异常'}`)
    }
  }

  const items: LibraryStrategy[] = [
    ...localItems.map((s) => ({
      key: `local:${s.id}`,
      name: s.name || s.id,
      // 本机状态是小写（draft/verified/simulating/live/stopped），共享库是大写（DRAFT/PUBLISHED）；
      // 保留原始写法，由 `strategyStatusText` 统一映射成人话，避免这里再发明一套状态词
      status: String(s.status || 'draft'),
      version: typeof s.version === 'number' && s.version > 0 ? s.version : null,
      createdAt: s.created_at || '—',
      description: s.description || s.explanation || '—',
      origin: 'local' as StrategyOrigin,
      local: s,
    })),
    ...rows.map((r, i) => ({
      key: `shared:${String(r.id ?? r.strategyId ?? i)}`,
      name: String(r.name ?? r.strategyName ?? r.strategy_name ?? r.id ?? '—'),
      status: String(r.status ?? 'PUBLISHED'),
      // 共享库的 version 常常是 0（表里没版本概念），显示成 v0 反而误导，按无版本处理
      version: typeof r.version === 'number' && r.version > 0 ? r.version : null,
      createdAt: String(r.createTime ?? r.create_time ?? r.createdAt ?? r.created_at ?? '—'),
      description: String(r.remark ?? r.description ?? '—'),
      origin: 'shared' as StrategyOrigin,
      raw: r,
    })),
  ]

  return {
    items,
    localCount: localItems.length,
    sharedCount: rows.length,
    errors,
    ...(standalone ? { sharedLocked: true } : {})
  }
}

/** 来源标签文案 */
export function originText(origin: StrategyOrigin): string {
  return origin === 'local' ? '本机 · 可回测' : '共享 · 复现回测'
}

// --- 共享策略「本机复现回测」（2026-11-13 拍板）-------------------------------
// 硬事实：共享库只存元数据（strategyCode 是标识符、strategyJson 为空、pythonClass 只是类名），
// 没有可执行 Python 代码，本机 backtrader 无法直接跑，企业回测通道也因引擎未就绪而不可用。
// 因此只能做「复现」：把策略族识别出来，用本机内置模板 + 共享库给的参数生成一份可执行策略。
// 认不出策略族就如实说不支持，绝不拿别的策略冒充。

export type LocalTemplate = 'sma_cross' | 'rsi_reversal' | 'boll_breakout' | 'macd_cross' | 'kdj_reversal'

export interface TemplateMapping {
  template: LocalTemplate
  params: Record<string, number>
  /** 复现口径，必须原样展示给用户：结果不等于原实现 */
  note: string
}

const TEMPLATE_LABEL: Record<LocalTemplate, string> = {
  sma_cross: '双均线交叉',
  rsi_reversal: 'RSI 反转',
  boll_breakout: '布林带突破',
  macd_cross: 'MACD 金叉',
  kdj_reversal: 'KDJ 反转',
}

export function templateLabel(t: LocalTemplate): string {
  return TEMPLATE_LABEL[t]
}

function asObject(v: unknown): Record<string, unknown> {
  if (!v) return {}
  if (typeof v === 'string') {
    try {
      const parsed = JSON.parse(v)
      return parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : {}
    } catch {
      return {}
    }
  }
  return typeof v === 'object' ? (v as Record<string, unknown>) : {}
}

/** 参数既可能是裸值，也可能是 {default: 14} 这种带默认值的描述 */
function numberAt(schema: Record<string, unknown>, ...keys: string[]): number | null {
  for (const key of keys) {
    const v = schema[key]
    const candidates = [v, asObject(v).default, asObject(v).value]
    for (const c of candidates) {
      if (typeof c === 'number' && Number.isFinite(c)) return c
      if (typeof c === 'string' && c.trim() !== '' && Number.isFinite(Number(c))) return Number(c)
    }
  }
  return null
}

function cleanParams(params: Record<string, number | null>): Record<string, number> {
  const out: Record<string, number> = {}
  for (const [k, v] of Object.entries(params)) {
    if (v !== null && Number.isFinite(v)) out[k] = v
  }
  return out
}

/**
 * 共享策略 → 本机模板映射。返回 null 表示这个策略族本机复现不了（例如打板/游资/网格）。
 */
export function mapSharedToLocalTemplate(row: LibraryStrategy): TemplateMapping | null {
  if (row.origin !== 'shared') return null
  const raw = row.raw ?? {}
  const text = [
    String(raw.strategyCode ?? raw.strategy_code ?? ''),
    String(raw.pythonClass ?? raw.python_class ?? ''),
    row.name,
    row.description,
  ].join(' ').toUpperCase()
  const schema = asObject(raw.paramsSchema ?? raw.params_schema)
  const ratio = numberAt(schema, 'position_size', 'ratio', 'position_ratio')

  // 顺序要紧：MACD 里也有 "MA"，先判更具体的族
  if (text.includes('MACD')) {
    const fast = numberAt(schema, 'fast_period', 'fast', 'fast_ema')
    const slow = numberAt(schema, 'slow_period', 'slow', 'slow_ema')
    const signal = numberAt(schema, 'signal_period', 'signal')
    const params = cleanParams({ fast, slow, signal, ratio })
    return {
      template: 'macd_cross',
      params,
      note: `按本机 MACD 金叉模板复现${params.fast ? `（快线 ${params.fast}／慢线 ${params.slow ?? 26}／信号 ${params.signal ?? 9}）` : ''}。共享库没有可执行代码，这里是同族算法的复现，不等于原实现。`,
    }
  }
  if (text.includes('RSI')) {
    const period = numberAt(schema, 'rsi_period', 'period')
    const oversold = numberAt(schema, 'oversold_threshold', 'oversold')
    const overbought = numberAt(schema, 'overbought_threshold', 'overbought')
    const params = cleanParams({ period, oversold, overbought, ratio })
    return {
      template: 'rsi_reversal',
      params,
      note: `按本机 RSI 反转模板复现（周期 ${params.period ?? 14}／超卖 ${params.oversold ?? 30}／超买 ${params.overbought ?? 70}）。共享库没有可执行代码，这里是同族算法的复现，不等于原实现。`,
    }
  }
  if (text.includes('BOLL') || text.includes('布林')) {
    const period = numberAt(schema, 'period', 'boll_period')
    const devfactor = numberAt(schema, 'devfactor', 'dev', 'std_dev')
    const params = cleanParams({ period, devfactor, ratio })
    return {
      template: 'boll_breakout',
      params,
      note: `按本机布林带突破模板复现（周期 ${params.period ?? 20}／标准差 ${params.devfactor ?? 2}）。共享库没有可执行代码，这里是同族算法的复现，不等于原实现。`,
    }
  }
  if (text.includes('SMA') || text.includes('EMA') || text.includes('均线') || text.includes('CROSS')) {
    const fast = numberAt(schema, 'fast_period', 'fast', 'short_period', 'short')
    const slow = numberAt(schema, 'slow_period', 'slow', 'long_period', 'long')
    const params = cleanParams({ fast, slow, ratio })
    return {
      template: 'sma_cross',
      params,
      note: `按本机双均线交叉模板复现（快线 ${params.fast ?? 5}／慢线 ${params.slow ?? 20}）。共享库没有可执行代码，这里是同族算法的复现，不等于原实现。`,
    }
  }
  return null
}
