/**
 * 回测收益率的换算口径（纯函数，便于单测）。
 *
 * 引擎给的 `equityCurve` 是两条不同量纲的序列：
 * - `equity`    账户权益（元），起点是初始资金；
 * - `benchmark` 基准（本地回测里是以首日归一化的指数，起点 10000）。
 *
 * 要放在一张图上比较，必须先各自除以自己的起点换成「累计收益率 %」，
 * 否则就是在拿元跟指数点位比大小（旧版把两条原始值画在一起，读数没有意义）。
 */

export interface EquityPointLike {
  date?: string
  equity: number
  benchmark?: number | null
}

/** 累计收益率（%）：以序列里第一个有限的非零值为基准；没有可用基准时返回空数组 */
export function toCumulativeReturns(values: number[]): number[] {
  const base = values.find((v) => Number.isFinite(v) && v !== 0)
  if (base === undefined) return []
  return values.map((v) => (Number.isFinite(v) ? (v / base - 1) * 100 : Number.NaN))
}

/** 取最后一个有效值（尾部可能有 NaN），没有就返回 null */
export function lastFinite(values: number[]): number | null {
  for (let i = values.length - 1; i >= 0; i--) {
    if (Number.isFinite(values[i])) return values[i]
  }
  return null
}

export interface ReturnSeries {
  strategy: number[]
  benchmark: number[]
  /** 基准序列里有没有能用的起点（没有就不该画对比图） */
  hasBenchmark: boolean
}

export function buildReturnSeries(curve: EquityPointLike[]): ReturnSeries {
  const equity = curve.map((p) => Number(p.equity))
  const benchmark = curve.map((p) => Number(p.benchmark))
  const strategy = toCumulativeReturns(equity)
  const bench = toCumulativeReturns(benchmark)
  return { strategy, benchmark: bench, hasBenchmark: bench.length > 0 }
}

/** 超额收益（策略 − 基准），任一侧缺失时返回 null */
export function excessReturn(series: ReturnSeries): number | null {
  const s = lastFinite(series.strategy)
  const b = lastFinite(series.benchmark)
  if (s === null || b === null) return null
  return s - b
}

/** 百分比文案：带正负号，两位小数 */
export function formatPct(v: number | null): string {
  if (v === null || !Number.isFinite(v)) return '—'
  const sign = v > 0 ? '+' : ''
  return `${sign}${v.toFixed(2)}%`
}
