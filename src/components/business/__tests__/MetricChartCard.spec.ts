import { describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import StatCard from '../StatCard.vue'
import MetricCard from '../MetricCard.vue'
import ChartCard from '../ChartCard.vue'
import OptionChart from '@/components/quant/charts/OptionChart.vue'

vi.mock('vue-echarts', () => ({ default: { name: 'VChart', template: '<div class="vchart-stub" />' } }))

const stubs = {
  'el-card': { template: '<section class="card-stub"><slot /></section>' },
  'el-icon': { template: '<span class="el-icon-stub"><slot /></span>' },
  'el-button': { template: '<button class="el-btn-stub"><slot /></button>' },
}

describe('StatCard 指标卡', () => {
  it('渲染标签、数值与单位，数值按小数位格式化', () => {
    const wrapper = mount(StatCard, {
      props: { label: '总收益', value: 1234.567, unit: '元', decimals: 2 },
      global: { stubs },
    })
    expect(wrapper.find('.stat-card__label').text()).toBe('总收益')
    expect(wrapper.find('.stat-card__value').text()).toBe('1234.57')
    expect(wrapper.find('.stat-card__unit').text()).toBe('元')
    wrapper.unmount()
  })

  it('缺值走占位语，不补 0', () => {
    const wrapper = mount(StatCard, {
      props: { label: '胜率', value: null },
      global: { stubs },
    })
    expect(wrapper.find('.ph').exists()).toBe(true)
    expect(wrapper.find('.stat-card__trend').exists()).toBe(false)
    wrapper.unmount()
  })

  it('正趋势显示 ▲ 与加号，负趋势显示 ▼', () => {
    const up = mount(StatCard, { props: { label: '收益', value: 100, trend: 12.34 }, global: { stubs } })
    expect(up.find('.stat-card__trend').classes()).toContain('stat-card__trend--up')
    expect(up.text()).toContain('▲')
    expect(up.text()).toContain('+12.34')
    up.unmount()

    const down = mount(StatCard, { props: { label: '收益', value: 100, trend: -3.21 }, global: { stubs } })
    expect(down.find('.stat-card__trend').classes()).toContain('stat-card__trend--down')
    expect(down.text()).toContain('▼')
    down.unmount()
  })

  it('trend 槽优先于默认趋势渲染', () => {
    const wrapper = mount(StatCard, {
      props: { label: '收益', value: 100, trend: 1 },
      slots: { trend: '<span class="custom-trend">自定义</span>' },
      global: { stubs },
    })
    expect(wrapper.find('.custom-trend').text()).toBe('自定义')
    wrapper.unmount()
  })
})

describe('MetricCard 格式化指标卡', () => {
  it('formatter 对数值做自定义格式化', () => {
    const wrapper = mount(MetricCard, {
      props: { label: '年化', value: 0.1234, formatter: (v) => `${(Number(v) * 100).toFixed(1)}%` },
      global: { stubs },
    })
    expect(wrapper.find('.stat-card__value').text()).toBe('12.3%')
    wrapper.unmount()
  })
})

describe('ChartCard 图表卡', () => {
  it('渲染标题/描述/操作槽与正文槽', () => {
    const wrapper = mount(ChartCard, {
      props: { title: '净值', description: '策略净值曲线' },
      slots: { actions: '<span class="act">放大</span>', default: '<div class="body">图表</div>' },
      global: { stubs },
    })
    expect(wrapper.find('.chart-card__title').text()).toBe('净值')
    expect(wrapper.find('.chart-card__desc').text()).toBe('策略净值曲线')
    expect(wrapper.find('.act').text()).toBe('放大')
    expect(wrapper.find('.body').text()).toBe('图表')
    wrapper.unmount()
  })

  it('loading 优先渲染加载态', () => {
    const wrapper = mount(ChartCard, { props: { loading: true }, global: { stubs } })
    expect(wrapper.text()).toContain('图表加载中')
    wrapper.unmount()
  })

  it('error 优先渲染错误态，空态可传自定义文案', () => {
    const err = mount(ChartCard, { props: { error: '图表接口失败' }, global: { stubs } })
    expect(err.text()).toContain('图表接口失败')
    err.unmount()

    const empty = mount(ChartCard, { props: { empty: '暂无可比标的' }, global: { stubs } })
    expect(empty.text()).toContain('暂无可比标的')
    empty.unmount()
  })
})

describe('OptionChart 通用图表封装', () => {
  it('有数据时挂载 VChart，空 series 走空态', () => {
    const withData = mount(OptionChart, {
      props: { option: { series: [{ type: 'line' }] } },
      global: { stubs },
    })
    expect(withData.find('.vchart-stub').exists()).toBe(true)
    withData.unmount()

    const empty = mount(OptionChart, {
      props: { option: { series: [] } },
      global: { stubs },
    })
    expect(empty.find('.vchart-stub').exists()).toBe(false)
    expect(empty.text()).toContain('暂无图表数据')
    empty.unmount()
  })
})
