/**
 * 「佣金吃掉多少」的读法。
 *
 * 这台引擎里账上真扣的只有佣金；印花税与滑点在成本构成里是估算、没进净值。
 * 所以界面上只能写「佣金吃掉」，估算项单独一行标「未进净值」——把两者并成
 * 一个「成本吃掉多少」，数字会偏大。
 */

export interface CostDragLike {
  actual?: { return_pct: number; fee: number | null; trades: number }
  cost_free?: { return_pct: number; trades: number }
  commission_drag?: { return_pct: number; amount: number }
  estimated_only?: { stamp_tax: number; slippage: number; total: number; pct_of_cash: number | null }
  trades_differ?: boolean
}

function money(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return '判不了'
  return v.toLocaleString('zh-CN', { maximumFractionDigits: 2 })
}

function pct(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return '判不了'
  return `${v > 0 ? '+' : ''}${v.toFixed(2)}%`
}

/** 一句话结论：佣金吃掉多少。 */
export function costDragHeadline(result: CostDragLike): string {
  const drag = result.commission_drag
  if (!drag) return '这次没有对照'
  return `佣金吃掉 ${drag.return_pct.toFixed(2)} 个百分点（${money(drag.amount)} 元）`
}

/** 算不出来的情况：说明为什么没给，而不是显示 0。 */
export function costDragHeadlineOrReason(result: CostDragLike, error?: string): string {
  if (error) return error
  return costDragHeadline(result)
}

/** 估算项那一行：印花税与滑点没进净值，单独说。 */
export function estimateLine(result: CostDragLike): string {
  const est = result.estimated_only
  if (!est) return ''
  const share = est.pct_of_cash == null ? '' : `，占期初 ${est.pct_of_cash.toFixed(2)}%`
  return `估算（未进净值）：印花税 ${money(est.stamp_tax)} + 滑点 ${money(est.slippage)} = ${money(est.total)} 元${share}`
}

/** 需要提醒的地方：笔数不同、对照口径边界。返回空数组表示不打扰。 */
export function costDragCaveats(result: CostDragLike): string[] {
  const notes: string[] = []
  if (result.trades_differ) {
    notes.push('两次成交笔数不同（整手取整），差额里含这一部分。')
  }
  notes.push('不计佣金那次不代表能做到的收益：现实里没有零成本。')
  return notes
}

/** 主回测与实际对照的收益并列，便于核对。 */
export function costDragPairs(result: CostDragLike): Array<{ label: string; value: string }> {
  const pairs: Array<{ label: string; value: string }> = []
  if (result.actual) pairs.push({ label: '实际（含佣金）', value: pct(result.actual.return_pct) })
  if (result.cost_free) pairs.push({ label: '不计佣金', value: pct(result.cost_free.return_pct) })
  if (result.actual) pairs.push({ label: '佣金合计', value: `${money(result.actual.fee)} 元` })
  return pairs
}
