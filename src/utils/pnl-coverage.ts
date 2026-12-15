/**
 * 今日盈亏的「覆盖范围」说明。
 *
 * 服务端在算今日盈亏时已经剔除了**停牌 / 报价陈旧**的持仓：这类票的现价恒等于昨收，
 * 算进去会让当日盈亏假装成 0，和「今天真的没动」完全分不开。剔除之后它只把数量写在
 * `today_pnl.excluded_stale` 里，界面若不显示这句话，用户看到的就是一个比持仓更小的
 * 数字，却不知道少算了谁——这和「悄悄用成本价补位」是同一类错。
 *
 * 口径：值不可用时不在这里解释（那是 reason 与「不可用」的事）；有剔除就先说剔除，
 * 再说「只覆盖到几只有现价的」。
 */
export interface PnlCoverage {
  value: number | null
  pct?: number | null
  covered: number
  total: number
  excluded_stale?: number
  reason?: string | null
}

export function pnlCoverageNote(pnl: PnlCoverage | null | undefined): string | null {
  if (!pnl) return null
  if (pnl.value === null) return null
  const total = Number(pnl.total) || 0
  const covered = Number(pnl.covered) || 0
  const stale = Number(pnl.excluded_stale) || 0
  if (stale > 0) {
    return `今日盈亏按 ${covered}/${total} 只计算，${stale} 只停牌或报价陈旧已排除`
  }
  if (total > 0 && covered < total) {
    return `今日盈亏按 ${covered}/${total} 只计算（其余缺现价或昨收）`
  }
  return null
}
