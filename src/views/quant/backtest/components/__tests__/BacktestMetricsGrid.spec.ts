import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import BacktestMetricsGrid from '../BacktestMetricsGrid.vue'
import { fromCloudBacktestMetrics } from '@/utils/backtestMetrics'

describe('BacktestMetricsGrid 基准与超额收益', () => {
  it('展示基准收益与超额收益（统一口径百分数）', () => {
    const raw = { totalReturn: 0.1234, benchmarkReturn: 0.05 }
    const w = mount(BacktestMetricsGrid, {
      props: { canonical: fromCloudBacktestMetrics(raw), raw },
    })
    const text = w.text()
    expect(text).toContain('基准收益')
    expect(text).toContain('5.00%')
    expect(text).toContain('超额收益')
    expect(text).toContain('7.34%')
  })

  it('基准缺失时显示占位语，不补 0%', () => {
    const raw = { totalReturn: 0.1234, benchmarkReturn: null }
    const w = mount(BacktestMetricsGrid, {
      props: { canonical: fromCloudBacktestMetrics(raw), raw },
    })
    const cards = w.findAll('.metric-card')
    const bench = cards.find((c) => c.text().includes('基准收益'))!
    const excess = cards.find((c) => c.text().includes('超额收益'))!
    expect(bench.text()).not.toContain('0.00%')
    expect(excess.text()).not.toContain('12.34%')
  })
})