import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

vi.mock('vue-echarts', () => ({ default: { name: 'VChart', template: '<div class="vchart-stub" />' } }))
vi.mock('@/config/echarts', () => ({}))

import BacktestCharts from '../BacktestCharts.vue'

const stubs = {
  TermBubble: { template: '<span><slot /></span>' },
  StateBlock: { template: '<div class="state-stub" />' },
  'el-icon': { template: '<i><slot /></i>' },
}

describe('BacktestCharts 基准收益对比', () => {
  it('有基准净值时给出策略/基准累计收益率与超额收益', () => {
    const w = mount(BacktestCharts, {
      props: {
        equityData: [
          { date: '2026-01-02', equity: 1000000, nav: 1, benchmark: 1 },
          { date: '2026-06-30', equity: 1120000, nav: 1.12, benchmark: 1.05 },
        ],
        signals: [],
        metrics: {},
      },
      global: { stubs },
    })
    const text = w.text()
    expect(text).toContain('基准收益对比')
    expect(text).toContain('策略 +12.00%')
    expect(text).toContain('基准 +5.00%')
    expect(text).toContain('超额 +7.00%')
  })

  it('没有基准序列时不画假线，提示基准缺失', () => {
    const w = mount(BacktestCharts, {
      props: {
        equityData: [
          { date: '2026-01-02', equity: 1000000, nav: 1, benchmark: null },
          { date: '2026-06-30', equity: 1120000, nav: 1.12, benchmark: null },
        ],
        signals: [],
        metrics: {},
      },
      global: { stubs },
    })
    expect(w.text()).toContain('没有基准净值序列')
  })
})