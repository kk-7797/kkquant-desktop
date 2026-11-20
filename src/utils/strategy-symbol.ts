/**
 * 从策略参数里取自带标的（走查 B1）。
 * 口径必须与引擎一致：quant-desk /api/strategy/{id}/backtest 用的是
 * params.assumptions.symbol，前端此前只靠用户手填，导致默认策略必败。
 */
export function strategySymbol(
  row: { params?: Record<string, unknown> } | null | undefined
): string {
  const params = row?.params || {}
  const assumptions = (params.assumptions as Record<string, unknown> | undefined) || {}
  const raw = assumptions.symbol ?? params.symbol ?? params.code
  if (raw === undefined || raw === null) return ''
  return String(raw).trim()
}
