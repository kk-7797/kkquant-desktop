/**
 * 绩效指标的展示口径（W5-4）
 *
 * 后端在"净值曲线不足两点 / 无波动 / 无回撤"时回 `null`——这几项本来无定义。
 * 界面上必须显示 `—`（缺值），不能显示 `0`，否则读起来就是"夏普 0、年化 0%"。
 */
import { PLACEHOLDER } from '@/utils/placeholder'

export function formatMetric(value: number | null | undefined, suffix = ''): string {
  if (value == null || Number.isNaN(value)) return PLACEHOLDER.metric
  return `${value}${suffix}`
}

/** 三个扩展指标里有任一项缺值：需要在界面上说明口径 */
export function hasMissingMetric(m: {
  annualized_return?: number | null
  sharpe_ratio?: number | null
  calmar_ratio?: number | null
} | null | undefined): boolean {
  if (!m) return false
  return [m.annualized_return, m.sharpe_ratio, m.calmar_ratio].some((v) => v == null)
}
