/**
 * 参数扫描结果的「怎么读」。
 *
 * 参数扫描回答的是「参数稍微换一下，结论还在不在」，不是「哪组参数最好」。
 * 所以这里刻意不提供任何「挑最优」的辅助函数：没有 maxBy、没有 best、没有排序。
 * 界面上「收益最高的一格」不会被高亮、不会被提到结果表上方。
 */

export interface SweepCellLike {
  params: Record<string, number>
  status: 'ok' | 'invalid' | 'error'
  reason?: string | null | undefined
  return_pct?: number | null | undefined
  max_drawdown_pct?: number | null | undefined
  sharpe_ratio?: number | null | undefined
  win_rate?: number | null | undefined
}

export interface SweepSummaryLike {
  cells: number
  ok: number
  invalid: number
  error: number
  positive_share: number | null
  return_min: number | null
  return_max: number | null
  complete: boolean
}

const STATUS_LABELS: Record<string, string> = {
  ok: '跑出',
  invalid: '参数不成立',
  error: '没跑出来',
}

/** 网格里一格的参数文字，如 `fast=5 · slow=20`（按传入顺序，不重排）。 */
export function paramText(params: Record<string, number>): string {
  return Object.entries(params)
    .map(([k, v]) => `${k}=${v}`)
    .join(' · ')
}

/** 状态标签。invalid 与 error 必须能看见，不能和「跑出 0%」混在一起。 */
export function cellStatusLabel(cell: SweepCellLike): string {
  return STATUS_LABELS[cell.status] ?? cell.status
}

/** 这一格能不能读数：invalid/error 没有值，界面显示原因而不是 0。 */
export function cellReadable(cell: SweepCellLike): boolean {
  return cell.status === 'ok'
}

function pct(v: number | null | undefined): string {
  if (v == null || Number.isNaN(v)) return '判不了'
  const sign = v > 0 ? '+' : ''
  return `${sign}${v.toFixed(2)}%`
}

/**
 * 结果表上面那句话：整张网格跑成什么样。
 * 例：「9 格全部跑出；5 格为正，收益 -3.20% ~ +8.10%」
 */
export function sweepHeadline(summary: SweepSummaryLike): string {
  if (!summary.cells) return '这张网格是空的'
  const head = summary.ok === summary.cells
    ? `${summary.cells} 格全部跑出`
    : `${summary.cells} 格里 ${summary.ok} 格跑出`
  const rest: string[] = []
  if (summary.invalid > 0) rest.push(`${summary.invalid} 格参数不成立`)
  if (summary.error > 0) rest.push(`${summary.error} 格没跑出来`)
  if (summary.positive_share != null && summary.ok > 0) {
    rest.push(`${Math.round(summary.positive_share * summary.ok)} 格为正`)
  }
  if (summary.return_min != null && summary.return_max != null) {
    rest.push(`收益 ${pct(summary.return_min)} ~ ${pct(summary.return_max)}`)
  }
  return rest.length ? `${head}；${rest.join('，')}` : head
}

/** 结果表附近固定的那句提醒：不给「最优参数」。 */
export function sweepCaveat(): string {
  return '按网格顺序排列，不排序也不标最优：同一段历史上表现最好的那一格，换个参数就可能不成立——挑它出来正是过拟合。'
}

/** 网格没跑全时的提醒；跑全了返回 null（不打扰）。 */
export function sweepIncompleteNote(summary: SweepSummaryLike): string | null {
  if (summary.complete) return null
  return `有 ${summary.error} 格没跑出来，这张网格不完整，别当成「其余格里没有更好的」。`
}

/** 某一格的说明：跑出的给原因空，不成立的给原因。 */
export function cellNote(cell: SweepCellLike): string {
  if (cell.status === 'ok') return ''
  return cell.reason?.trim() || cellStatusLabel(cell)
}
