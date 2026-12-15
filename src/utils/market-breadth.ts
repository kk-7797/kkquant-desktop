/**
 * 市场宽度文案：涨跌分布只给家数与占比，成交额榜只给金额排序。
 *
 * 两条来自不同来源（东财 push2ex / 新浪 hs_a），所以文案里不出现「合计」这类
 * 把两边加起来的说法——统计范围不同，加起来没有意义。
 */
import type { MarketBreadthSummary, TurnoverRow } from '@/api/modules/data-capability'

export interface BreadthSegment {
  key: 'up' | 'flat' | 'down'
  count: number
  pct: number
}

/** 堆叠条的三段：涨/平/跌，按家数占比。总数为 0 时全部给 0，不画假比例。 */
export function breadthSegments(summary: MarketBreadthSummary | null | undefined): BreadthSegment[] {
  const total = summary?.total ?? 0
  const up = summary?.up ?? 0
  const flat = summary?.flat ?? 0
  const down = summary?.down ?? 0
  const pct = (n: number) => (total > 0 ? Math.round((n / total) * 1000) / 10 : 0)
  return [
    { key: 'up', count: up, pct: pct(up) },
    { key: 'flat', count: flat, pct: pct(flat) },
    { key: 'down', count: down, pct: pct(down) }
  ]
}

/** 一句话：涨/平/跌家数与涨停跌停。没数据时明说没取到。 */
export function breadthHeadline(summary: MarketBreadthSummary | null | undefined): string {
  if (!summary || summary.total <= 0) return '还没有涨跌分布快照'
  const share = summary.upShare === null ? '' : `，上涨占比 ${(summary.upShare * 100).toFixed(1)}%`
  return `上涨 ${summary.up} · 平盘 ${summary.flat} · 下跌 ${summary.down}（共 ${summary.total} 只${share}）`
}

/** 涨停跌停单独一行：这两个数比占比更能说明情绪。 */
export function limitHeadline(summary: MarketBreadthSummary | null | undefined): string {
  if (!summary || summary.total <= 0) return ''
  return `涨停 ${summary.limitUp} · 跌停 ${summary.limitDown}`
}

/** 元 → 亿/万，保留两位；没有值就不编一个 0。 */
export function formatAmount(yuan: number | null | undefined): string {
  if (yuan === null || yuan === undefined || !Number.isFinite(yuan)) return '—'
  if (Math.abs(yuan) >= 1e8) return `${(yuan / 1e8).toFixed(2)} 亿`
  if (Math.abs(yuan) >= 1e4) return `${(yuan / 1e4).toFixed(2)} 万`
  return `${Math.round(yuan)} 元`
}

/** 成交额榜一行：名称 + 金额 + 涨跌幅（缺哪个就省哪个，不补 0）。 */
export function turnoverLine(row: TurnoverRow): string {
  const amount = formatAmount(row.amount)
  const change = row.changePct === null || row.changePct === undefined
    ? ''
    : ` ${row.changePct > 0 ? '+' : ''}${row.changePct.toFixed(2)}%`
  return `${row.name || row.symbol} ${amount}${change}`
}

export function marketCaveat(): string {
  return '涨跌分布来自东财 push2ex（只有家数），成交额榜来自新浪 hs_a（单位元、来源不给日期）；两家统计范围不同，不能拼在一起算。'
}
