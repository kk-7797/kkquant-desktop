import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getRiskPnl: vi.fn(),
  getRiskDrawdown: vi.fn(),
  getRiskExposure: vi.fn(),
  getRiskAlerts: vi.fn(),
  getRiskTca: vi.fn(),
}))

vi.mock('@/api/modules/quant-risk', () => api)

import RiskPage from '../index.vue'

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  PageCard: { template: '<section class="card-stub"><slot /></section>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length" />',
  },
  PnlText: { props: ['value', 'mode'], template: '<span class="pnl-stub" />' },
  NumberCell: { props: ['value', 'formatter'], template: '<span class="number-stub" />' },
  'el-tabs': {
    props: ['modelValue'],
    emits: ['update:modelValue', 'tab-change'],
    template: `
      <div class="tabs-stub">
        <button class="tab-drawdown" @click="$emit('update:modelValue', 'drawdown'); $emit('tab-change', 'drawdown')">回撤</button>
        <button class="tab-exposure" @click="$emit('update:modelValue', 'exposure'); $emit('tab-change', 'exposure')">敞口</button>
        <button class="tab-alerts" @click="$emit('update:modelValue', 'alerts'); $emit('tab-change', 'alerts')">告警</button>
        <button class="tab-tca" @click="$emit('update:modelValue', 'tca'); $emit('tab-change', 'tca')">TCA</button>
        <slot />
      </div>
    `,
  },
  'el-tab-pane': { template: '<div class="tab-pane"><slot /></div>' },
  'el-table-column': true,
  'el-alert': {
    props: ['title'],
    template: '<div class="alert-stub"><span class="alert-title">{{ title }}</span><slot /></div>',
  },
  'el-result': {
    props: ['title', 'sub-title'],
    template: '<div class="result-stub">{{ title }}|{{ subTitle }}<slot name="extra" /></div>',
  },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
}

function pageBody() {
  return mount(RiskPage, {
    global: { stubs, directives: { loading: {} } },
  })
}

describe('风控监控页：挂载、切换与异常态', () => {
  beforeEach(() => {
    api.getRiskPnl.mockReset().mockResolvedValue({
      data: [{ instanceId: 'inst-1', dailyPnl: 12.345, totalPnl: -2.5, equity: 100000, initialCapital: 100000 }],
    })
    api.getRiskDrawdown.mockReset().mockResolvedValue({
      data: [{ instanceId: 'inst-1', maxDrawdown: 0.1234, currentDrawdown: 0.05 }],
    })
    api.getRiskExposure.mockReset().mockResolvedValue({
      data: { greeks: 'delta 0.8', positions: [{ instanceId: 'inst-1', symbol: '600000', quantity: 100 }] },
    })
    api.getRiskAlerts.mockReset().mockResolvedValue({
      data: [{ ruleName: '单票集中度', triggerValue: 0.31, threshold: 0.3 }],
    })
    api.getRiskTca.mockReset().mockResolvedValue({
      data: { plannedFeatures: ['佣金', '滑点', '市场冲击'] },
    })
  })

  it('挂载即拉实时 P&L，并把行数据交给表格', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.getRiskPnl).toHaveBeenCalledTimes(1)
    const tables = wrapper.findAllComponents({ name: 'DataTable' })
    expect(tables.length).toBeGreaterThanOrEqual(1)
    expect(tables[0].props('data')).toHaveLength(1)
    expect(wrapper.find('.alert-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('接口失败：展示错误原因和重试，不把失败伪装成空表', async () => {
    api.getRiskPnl.mockRejectedValueOnce(new Error('网关 502'))
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.text()).toContain('风控数据加载失败：网关 502')
    const retry = wrapper.findAll('.btn-stub').find((b) => b.text().includes('重试'))!
    expect(retry.text()).toContain('重试')

    await retry.trigger('click')
    await flushPromises()
    expect(api.getRiskPnl).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).not.toContain('网关 502')
    wrapper.unmount()
  })

  it('切换回撤页按接口取数，表格收到回撤行', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.find('.tab-drawdown').trigger('click')
    await flushPromises()

    expect(api.getRiskDrawdown).toHaveBeenCalledTimes(1)
    const tables = wrapper.findAllComponents({ name: 'DataTable' })
    expect(tables[1].props('data')).toHaveLength(1)
    wrapper.unmount()
  })

  it('切换敞口页展示 Greeks 与持仓；告警页按 limit=50 取数', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.find('.tab-exposure').trigger('click')
    await flushPromises()
    expect(api.getRiskExposure).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('Greeks: delta 0.8')
    const tables = wrapper.findAllComponents({ name: 'DataTable' })
    expect(tables[2].props('data')).toHaveLength(1)

    await wrapper.find('.tab-alerts').trigger('click')
    await flushPromises()
    expect(api.getRiskAlerts).toHaveBeenCalledWith({ limit: 50 })
    expect(wrapper.findAllComponents({ name: 'DataTable' })[3].props('data')).toHaveLength(1)
    wrapper.unmount()
  })

  it('TCA 页展示规划项，不把未实现能力说成已上线', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.find('.tab-tca').trigger('click')
    await flushPromises()

    expect(api.getRiskTca).toHaveBeenCalledWith({})
    expect(wrapper.text()).toContain('TCA 交易成本分析')
    expect(wrapper.text()).toContain('Phase 3 实现')
    expect(wrapper.text()).toContain('佣金')
    expect(wrapper.text()).toContain('滑点')
    wrapper.unmount()
  })

  it('切换页签失败时错误条仍可见，重试按当前页签重新取数', async () => {
    const wrapper = pageBody()
    await flushPromises()

    api.getRiskDrawdown.mockRejectedValueOnce(new Error('回撤服务 503'))
    await wrapper.find('.tab-drawdown').trigger('click')
    await flushPromises()

    expect(wrapper.text()).toContain('风控数据加载失败：回撤服务 503')
    await wrapper.findAll('.btn-stub').find((b) => b.text().includes('重试'))!.trigger('click')
    await flushPromises()
    expect(api.getRiskDrawdown).toHaveBeenCalledTimes(2)
    expect(wrapper.text()).not.toContain('回撤服务 503')
    wrapper.unmount()
  })
})

