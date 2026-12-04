import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

/** ECharts 在 jsdom 里没有 canvas，这里把图组件换成一个纯展示壳，只验标题与空态文案 */
vi.mock('vue-echarts', () => ({ default: { name: 'VChart', template: '<div class="vchart-stub" />' } }))

import BacktestReport from '../BacktestReport.vue'

function mountReport(equityCurve: Array<{ date: string; equity: number; benchmark: number }>, benchmarkName?: string) {
  return mount(BacktestReport, {
    props: {
      benchmarkName,
      result: {
        equityCurve,
        metrics: {
          totalReturn: 0.12,
          annualReturn: 0.08,
          maxDrawdown: 0.06,
          sharpe: 1.2,
          winRate: 0.55,
          sampleIn: 200,
          sampleOut: 0,
        },
        summary: '2024-01-02 → 2024-12-31，初始 10 万 → 期末 11.2 万。',
      } as never,
    },
    global: { stubs: { BacktestReturnChart: false } },
  })
}

describe('回测报告里的两张收益率图', () => {
  it('同时给出「回测收益率曲线」与「基准收益对比」，并带上策略/基准/超额三个数', () => {
    const w = mountReport(
      [
        { date: '2024-01-02', equity: 100000, benchmark: 10000 },
        { date: '2024-12-31', equity: 112000, benchmark: 10500 },
      ],
      '基准（同期买入持有）',
    )
    const titles = w.findAll('.rc-title').map((t) => t.text())
    expect(titles).toEqual(['回测收益率曲线', '基准收益对比'])
    expect(w.text()).toContain('策略 +12.00%')
    expect(w.text()).toContain('基准（同期买入持有） +5.00%')
    expect(w.text()).toContain('超额 +7.00%')
    expect(w.findAll('.vchart-stub')).toHaveLength(2)
  })

  it('没有基准序列时不画假线，改为提示缺 price_curve', () => {
    const w = mountReport([{ date: '2024-01-02', equity: 100000, benchmark: Number.NaN }])
    expect(w.text()).toContain('算不出「同期买入持有」基准')
    // 策略那张图仍然画得出来（只有一条对比图退化成空态）
    expect(w.findAll('.vchart-stub')).toHaveLength(1)
    expect(w.findAll('.rc-title').map((t) => t.text())).toContain('回测收益率曲线')
  })
})
