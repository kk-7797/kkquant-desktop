/**
 * 命令面板实体检索源（B3-6）。
 *
 * 在菜单/快捷命令之外，把策略、实例、回测、研报等实时列表抽成可检索命令：
 * - 每个源独立加载，Promise.allSettled：单个源失败/离线直接跳过，不抛错、不伪造实体；
 * - 响应取 `records/rows/list` 数组（兼容直接数组），字段缺失回退占位文案，不补 0；
 * - 实体命令跳转到对应列表页（深链定位随列表页查询参数能力后续铺开）。
 */
import type { CommandItem } from './useCommandPalette'
import { getStrategyList, getInstanceList, getBacktestList } from '@/api/modules/quant'
import { listReports } from '@/api/modules/quant-report'

export interface NormalizedEntity {
  id: string
  title: string
  sub?: string
  category: string
  path: string
  keywords?: string
}

type RawRow = Record<string, unknown>

/** 从 R<{records|rows|list}> 或直接数组里取行数组，非法结构返回空 */
function extractArray(payload: unknown): RawRow[] {
  if (!payload || typeof payload !== 'object') return []
  if (Array.isArray(payload)) return payload as RawRow[]
  const p = payload as Record<string, unknown>
  const arr = p.records ?? p.rows ?? p.list
  return Array.isArray(arr) ? (arr as RawRow[]) : []
}

/** 剥掉 R 包裹：res.data?.data ?? res.data */
function unwrap(res: unknown): unknown {
  const body = res as { data?: unknown } | null
  const data = body?.data
  if (data && typeof data === 'object') {
    const inner = data as { data?: unknown }
    if (inner.data && typeof inner.data === 'object') return inner.data
    return data
  }
  return res
}

function text(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
}

async function loadStrategies(): Promise<NormalizedEntity[]> {
  const res = await getStrategyList({ pageNum: 1, pageSize: 20 })
  return extractArray(unwrap(res))
    .map((r) => ({
      id: text(r.strategyId ?? r.strategyCode),
      title: text(r.strategyName ?? r.strategyCode) || '未命名策略',
      sub: text(r.status),
      category: '策略',
      path: `/quant/strategy?strategyId=${encodeURIComponent(text(r.strategyId ?? r.strategyCode))}`,
      keywords: text(r.strategyCode)
    }))
    .filter((e) => e.id)
}

async function loadInstances(): Promise<NormalizedEntity[]> {
  const res = await getInstanceList({ pageNum: 1, pageSize: 20 })
  return extractArray(unwrap(res))
    .map((r) => ({
      id: text(r.instanceId ?? r.id),
      title: text(r.strategyName ?? r.instanceId ?? r.id) || '运行实例',
      sub: text(r.status),
      category: '实例',
      path: `/quant/instance?instanceId=${encodeURIComponent(text(r.instanceId ?? r.id))}`,
      keywords: text(r.strategyId)
    }))
    .filter((e) => e.id)
}

async function loadBacktests(): Promise<NormalizedEntity[]> {
  const res = await getBacktestList({ pageNum: 1, pageSize: 20 })
  return extractArray(unwrap(res))
    .map((r) => ({
      id: text(r.taskId),
      title: `回测 #${text(r.taskId) || '?'}${r.strategyVersion ? ` · ${text(r.strategyVersion)}` : ''}`,
      sub: text(r.status),
      category: '回测',
      path: `/quant/backtest?taskId=${encodeURIComponent(text(r.taskId))}`,
      keywords: text(r.strategyId)
    }))
    .filter((e) => e.id)
}

async function loadReports(): Promise<NormalizedEntity[]> {
  const res = await listReports({ pageNum: 1, pageSize: 20 })
  return extractArray(unwrap(res))
    .map((r) => ({
      id: text(r.reportId),
      title: text(r.title) || '未命名研报',
      sub: text(r.status),
      category: '研报',
      path: `/quant/report/detail/${encodeURIComponent(text(r.reportId))}`,
      keywords: text(r.relatedTickers)
    }))
    .filter((e) => e.id)
}

const SOURCES: Array<() => Promise<NormalizedEntity[]>> = [
  loadStrategies,
  loadInstances,
  loadBacktests,
  loadReports
]

/** 归一化实体为命令项；同页多个实体共享列表路径，按实体 id 去重 */
export function entitiesToCommands(entities: NormalizedEntity[]): CommandItem[] {
  const seen = new Set<string>()
  const out: CommandItem[] = []
  for (const e of entities) {
    const id = `entity-${e.category}-${e.id}`
    if (seen.has(id)) continue
    seen.add(id)
    out.push({
      id,
      title: e.title,
      path: e.path,
      category: e.category,
      description: e.sub || e.path,
      keywords: e.keywords
    })
  }
  return out
}

/**
 * 加载全部实体源。任一源失败都被隔离，整体返回已成功源的命令；
 * 离线/单机模式下在线源 reject，返回空数组（不抛错进面板）。
 */
export async function loadEntityCommands(): Promise<CommandItem[]> {
  const settled = await Promise.allSettled(SOURCES.map((source) => source()))
  const entities: NormalizedEntity[] = []
  for (const result of settled) {
    if (result.status === 'fulfilled') entities.push(...result.value)
  }
  return entitiesToCommands(entities)
}
