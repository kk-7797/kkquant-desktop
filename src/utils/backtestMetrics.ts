/**
 * 回测指标的唯一口径（P0-3）。
 *
 * <p>背景：本机回测 `/api/backtest` 的字段是 snake_case + **百分数**
 * （`return_pct: 12.34` 表示 +12.34%），云端 `/quant/backtest` 的 `resultMetrics`
 * 是 camelCase + **比率**（`totalReturn: 0.1234`）。两边页面各自 ×100 / ÷100，
 * 单看没错，但一旦把两份结果放在一起比较（或复用同一个图表组件）就会差 100 倍。
 *
 * <p>约定：**进入本模块后一律是百分数，字段名必须带 `Pct` 后缀**；
 * 需要比率时只能调 {@link pctToRatio}，不允许在页面里再散落 ×100 / ÷100。
 */

export type BacktestUnit = 'pct' | 'ratio'

export interface BacktestMetrics {
  /** 总收益，百分数（12.34 = +12.34%） */
  totalReturnPct: number | null
  /** 年化收益，百分数 */
  annualReturnPct: number | null
  /** 最大回撤，百分数，**正数**（12.34 = 回撤 12.34%） */
  maxDrawdownPct: number | null
  /** 胜率，百分数（55 = 55%） */
  winRatePct: number | null
  /** 年化波动率，百分数 */
  annualVolatilityPct: number | null
  /** 月度胜率，百分数 */
  monthlyWinRatePct: number | null
  /** 基准同期收益，百分数；没有基准行情时为 null（不补 0） */
  benchmarkReturnPct: number | null
  /** 超额收益（策略 − 基准），百分数；任一侧缺失时为 null */
  excessReturnPct: number | null
  sharpeRatio: number | null
  calmarRatio: number | null
  profitLossRatio: number | null
  tradeCount: number | null
  barCount: number | null
  /** 数据来源：本机引擎 / 云端回测服务 */
  source: 'local' | 'cloud'
  /** 原始单位（排查用，不参与计算） */
  rawUnit: BacktestUnit
}

/** 本机 `/api/backtest` 的返回形状（只取指标相关字段，避免耦合完整类型） */
export interface LocalBacktestLike {
  return_pct?: number | null
  max_drawdown_pct?: number | null
  sharpe_ratio?: number | null
  calmar_ratio?: number | null
  profit_loss_ratio?: number | null
  annualized_return?: number | null
  benchmark_return?: number | null
  benchmark_return_pct?: number | null
  excess_return?: number | null
  excess_return_pct?: number | null
  bars?: number | null
  trades?: { total?: number | null; win_rate?: number | null } | null
}

function num(v: unknown): number | null {
  if (v === null || v === undefined || v === '') return null
  const n = Number(v)
  return Number.isFinite(n) ? n : null
}

/** 百分数 → 比率。图表组件只认比率，且**只能**通过这里转换。 */
export function pctToRatio(pct: number | null | undefined): number {
  return pct == null ? 0 : pct / 100
}

/** 百分数展示（金额/百分比统一两位小数，负号保留）。 */
export function fmtPct(pct: number | null | undefined, digits = 2): string {
  if (pct == null) return '—'
  return `${pct.toFixed(digits)}%`
}

/** 本机回测指标：字段本身就是百分数，直接映射，不做任何换算。 */
export function fromLocalBacktest(r: LocalBacktestLike | null | undefined): BacktestMetrics | null {
  if (!r) return null
  const totalReturnPct = num(r.return_pct)
  const benchmarkReturnPct = num(r.benchmark_return_pct) ?? num(r.benchmark_return)
  const excessReturnPct = num(r.excess_return_pct) ?? num(r.excess_return)
    ?? (totalReturnPct !== null && benchmarkReturnPct !== null ? totalReturnPct - benchmarkReturnPct : null)
  return {
    totalReturnPct,
    annualReturnPct: num(r.annualized_return),
    maxDrawdownPct: num(r.max_drawdown_pct),
    winRatePct: num(r.trades?.win_rate),
    annualVolatilityPct: null,
    monthlyWinRatePct: null,
    benchmarkReturnPct,
    excessReturnPct,
    sharpeRatio: num(r.sharpe_ratio),
    calmarRatio: num(r.calmar_ratio),
    profitLossRatio: num(r.profit_loss_ratio),
    tradeCount: num(r.trades?.total),
    barCount: num(r.bars),
    source: 'local',
    rawUnit: 'pct',
  }
}

/**
 * 云端 `resultMetrics`：**契约单位是比率**（`totalReturn: 0.1234`）。
 *
 * <p>兼容两类历史写法，优先级从高到低：
 * 1. 显式百分数字段（任意大小写 + `pct` 后缀，如 `totalReturnPct`）：直接采用；
 * 2. 比率字段（`totalReturn` / `maxDrawdown` / `winRate` / `annualReturn`）：×100。
 *
 * <p>不做"数值小于 1 就当比率"的猜测——那会把 0.8% 的真实收益误判成 80%。
 * 如果上游将来改单位，必须同时把字段名改成 `*Pct`，让这里能识别。
 */
export function fromCloudBacktestMetrics(raw: unknown): BacktestMetrics | null {
  if (raw == null) return null
  let obj: Record<string, unknown>
  if (typeof raw === 'string') {
    if (!raw.trim()) return null
    try {
      const parsed = JSON.parse(raw)
      if (!parsed || typeof parsed !== 'object') return null
      obj = parsed as Record<string, unknown>
    } catch {
      return null
    }
  } else if (typeof raw === 'object') {
    obj = raw as Record<string, unknown>
  } else {
    return null
  }

  const pickPct = (...names: string[]): number | null => {
    for (const n of names) {
      const v = num(obj[n])
      if (v !== null) return v
    }
    return null
  }
  const pickRatio = (...names: string[]): number | null => {
    for (const n of names) {
      const v = num(obj[n])
      if (v !== null) return v * 100
    }
    return null
  }

  // 显式 pct 字段优先；没有再按比率折算
  const totalReturnPct = pickPct('totalReturnPct', 'total_return_pct', 'returnPct', 'return_pct')
    ?? pickRatio('totalReturn', 'returnRate')
  const annualReturnPct = pickPct('annualReturnPct', 'annual_return_pct', 'annualizedReturnPct')
    ?? pickRatio('annualReturn', 'annualizedReturn')
  const maxDrawdownPct = pickPct('maxDrawdownPct', 'max_drawdown_pct')
    ?? pickRatio('maxDrawdown', 'max_drawdown')
  const winRatePct = pickPct('winRatePct', 'win_rate_pct')
    ?? pickRatio('winRate', 'win_rate')
  const annualVolatilityPct = pickPct('annualVolatilityPct', 'annual_volatility_pct')
    ?? pickRatio('annualVolatility', 'annual_volatility')
  const monthlyWinRatePct = pickPct('monthlyWinRatePct', 'monthly_win_rate_pct')
    ?? pickRatio('monthlyWinRate', 'monthly_win_rate')
  const benchmarkReturnPct = pickPct('benchmarkReturnPct', 'benchmark_return_pct')
    ?? pickRatio('benchmarkReturn', 'benchmark_return')
  const excessReturnPct = pickPct('excessReturnPct', 'excess_return_pct')
    ?? pickRatio('excessReturn', 'excess_return')
    ?? (totalReturnPct !== null && benchmarkReturnPct !== null ? totalReturnPct - benchmarkReturnPct : null)

  return {
    totalReturnPct,
    annualReturnPct,
    maxDrawdownPct,
    winRatePct,
    annualVolatilityPct,
    monthlyWinRatePct,
    benchmarkReturnPct,
    excessReturnPct,
    sharpeRatio: pickPct('sharpeRatio', 'sharpe_ratio', 'sharpe'),
    calmarRatio: pickPct('calmarRatio', 'calmar_ratio', 'calmar'),
    profitLossRatio: pickPct('profitLossRatio', 'profit_loss_ratio'),
    tradeCount: pickPct('tradeCount', 'trade_count', 'trades'),
    barCount: pickPct('barCount', 'bar_count', 'bars'),
    source: 'cloud',
    rawUnit: 'ratio',
  }
}

/**
 * 从任意一侧取统一口径。调用方只需知道自己拿的是本机报告还是云端 metrics JSON。
 */
export function toCanonicalMetrics(
  source: 'local' | 'cloud',
  raw: unknown
): BacktestMetrics | null {
  return source === 'local'
    ? fromLocalBacktest(raw as LocalBacktestLike)
    : fromCloudBacktestMetrics(raw)
}
