/**
 * Workbench 持仓 / 运行记录展示映射纯函数（B3-4-2c 下沉）。
 *
 * 只做结构映射与过滤，无副作用、不碰响应式状态与 stores；
 * composable 内的 computed 包装层保留，仅把入参传给这里的纯函数。
 */
import type { LocalRun } from '@/api/modules/local'
import { strAt, numAt } from './workbench-format'

/** 持仓展示行：avgCost 缺现价成本时为 null（不补 0）。 */
export interface WorkbenchPosition {
  symbol: string
  qty: number
  avgCost: number | null
}

/**
 * 运行中记录过滤：`running` 或 `waiting_open` 视为在跑；
 * 实盘只看 live，模拟只看 sim（切到实盘不再显示模拟策略在跑）。
 */
export function runningRunsOf(runs: LocalRun[], isLive: boolean): LocalRun[] {
  return runs.filter((r) => {
    if (!(r.status === 'running' || r.phase === 'waiting_open')) return false
    return isLive ? r.mode === 'live' : r.mode !== 'live'
  })
}

/** 模拟台账持仓映射为展示行；avg_cost 非有限 → null。 */
export function paperPositionsOf(
  positions: Record<string, { qty?: unknown; avg_cost?: unknown }> | null | undefined,
): WorkbenchPosition[] {
  return Object.entries(positions ?? {}).map(([symbol, p]) => ({
    symbol,
    qty: Number(p.qty ?? 0),
    avgCost: Number.isFinite(Number(p.avg_cost)) ? Number(p.avg_cost) : null,
  }))
}

/** 券商持仓多键名兼容映射；缺数量且无标的代码的行过滤掉。 */
export function livePositionsOf(raw: unknown[]): WorkbenchPosition[] {
  return raw
    .map((item) => {
      const row = (item ?? {}) as Record<string, unknown>
      const symbol = strAt(row, 'symbol', 'code', 'stockCode', 'secCode')
      const qty = numAt(row, 'qty', 'quantity', 'volume', 'holdQty', 'position') ?? 0
      return {
        symbol: symbol || '—',
        qty,
        avgCost: numAt(row, 'avgCost', 'avg_cost', 'costPrice', 'cost', 'openPrice'),
      }
    })
    .filter((p) => p.qty > 0 || p.symbol !== '—')
}
