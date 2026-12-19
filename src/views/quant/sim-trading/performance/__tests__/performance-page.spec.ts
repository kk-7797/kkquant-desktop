import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({
  queryPerformance: vi.fn(),
  queryPerformanceSummary: vi.fn(),
}))

vi.mock('@/api/modules/quant-sim-trading', () => api)

import PerformancePage from '../index.vue'

const stubs = {
  PageHeader: {
    props: ['title', 'description'],
    template: '<header class="title-stub">{{ title }}</header>',
  },
  FilterBar: {
    props: ['model'],
    emits: ['search', 'reset'],
    template: '<div class="form-stub"><slot /><button class="btn-stub" @click="$emit(\'search\')">查询</button></div>',
  },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  StatCard: {
    name: 'StatCard',
    props: ['label', 'value', 'unit', 'status', 'decimals'],
    template: '<section class="card-stub">{{ label }}:{{ value }}{{ unit }}</section>',
  },
  StrategySelect: {
    name: 'StrategySelect',
    props: ['modelValue'],
    emits: ['update:modelValue', 'change'],
    template: '<select class="select-stub" :value="modelValue" />',
  },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading', 'density'],
    emits: ['refresh'],
    template: '<div class="table-stub" :data-count="(data || []).length" :data-density="density"><slot name="toolbar" /><slot /></div>',
  },
  TablePrefsControl: {
    name: 'TablePrefsControl',
    props: ['columns', 'hidden', 'density'],
    template: '<div class="table-prefs" />',
  },
  NumberCell: { props: ['value'], template: '<span class="number-cell-stub" />' },
  PnlText: { props: ['value', 'mode'], template: '<span class="pnl-stub" />' },
  PaginationBar: {
    name: 'PaginationBar',
    props: ['currentPage', 'pageSize', 'total'],
    emits: ['update:currentPage', 'update:pageSize', 'change'],
    template: '<div class="pager-stub">{{ total }}</div>',
  },
  StateBlock: {
    props: ['title', 'description'],
    template: '<div class="state-stub">{{ title }}</div>',
  },
  'el-alert': {
    props: ['title'],
    template: '<div class="alert-stub"><span>{{ title }}</span><slot /></div>',
  },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
  'el-row': { template: '<div class="row-stub"><slot /></div>' },
  'el-col': { template: '<div class="col-stub"><slot /></div>' },
  'el-table-column': true,
  'el-form-item': { template: '<div><slot /></div>' },
  'el-icon': true,
}

function pageBody() {
  return mount(PerformancePage, {
    global: { stubs, directives: { loading: {} } },
  })
}

describe('模拟绩效页：汇总、明细与异常态', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.queryPerformance.mockReset().mockResolvedValue({
      data: { data: { records: [{ id: 1, strategyId: 7, totalPnlAmount: 1234.5 }], total: 1 } },
    })
    api.queryPerformanceSummary.mockReset().mockResolvedValue({
      data: {
        data: {
          totalPnlAmount: 1234.5,
          returnRate: 0.1234,
          winRatio: 0.6667,
          maxDrawdown: 0.08,
          sharpeRatio: 1.5,
          annualizedReturn: 0.2,
        },
      },
    })
  })

  it('挂载不写死策略 ID：空态不发请求，提示选择策略', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.queryPerformance).not.toHaveBeenCalled()
    expect(api.queryPerformanceSummary).not.toHaveBeenCalled()
    expect(wrapper.find('.state-stub').text()).toContain('请选择策略')
    wrapper.unmount()
  })

  it('选择策略后查询绩效与汇总，渲染六张汇总卡与明细', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.findComponent({ name: 'StrategySelect' }).vm.$emit('update:modelValue', '7')
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()

    expect(api.queryPerformance).toHaveBeenCalledWith(7, {})
    expect(api.queryPerformanceSummary).toHaveBeenCalledWith(7)
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    expect(wrapper.find('.table-prefs').exists()).toBe(true)
    expect(wrapper.find('.table-stub').attributes('data-density')).toBe('comfortable')
    expect(wrapper.find('.pager-stub').text()).toBe('1')
    // 六张汇总卡 + 一张绩效明细卡
    expect(wrapper.findAll('.card-stub')).toHaveLength(7)
    expect(wrapper.text()).toContain('累计盈亏')
    expect(wrapper.text()).toContain('1234.5')
    expect(wrapper.text()).toContain('12.34%')
    expect(wrapper.text()).toContain('66.67%')
    wrapper.unmount()
  })

  it('清空策略后点击查询不发请求', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.findComponent({ name: 'StrategySelect' }).vm.$emit('update:modelValue', undefined)
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(api.queryPerformance).not.toHaveBeenCalled()
    expect(api.queryPerformanceSummary).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('接口失败展示错误条并清空明细，重试恢复', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.findComponent({ name: 'StrategySelect' }).vm.$emit('update:modelValue', '7')
    api.queryPerformance.mockRejectedValueOnce(new Error('绩效服务 503'))
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()

    expect(wrapper.find('.alert-stub').text()).toContain('绩效加载失败：绩效服务 503')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('0')

    await wrapper.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(api.queryPerformance).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.alert-stub').exists()).toBe(false)
    wrapper.unmount()
  })
})
