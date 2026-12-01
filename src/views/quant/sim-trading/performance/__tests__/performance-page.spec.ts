import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  queryPerformance: vi.fn(),
  queryPerformanceSummary: vi.fn(),
}))

vi.mock('@/api/modules/quant-sim-trading', () => api)

import PerformancePage from '../index.vue'

const stubs = {
  TitleArea: {
    props: ['title', 'subtitle'],
    template: '<div class="title-stub">{{ title }}|{{ subtitle }}</div>',
  },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
  'el-alert': {
    props: ['title'],
    template: '<div class="alert-stub"><span>{{ title }}</span><slot /></div>',
  },
  'el-row': { template: '<div class="row-stub"><slot /></div>' },
  'el-col': { template: '<div class="col-stub"><slot /></div>' },
  'el-card': { template: '<section class="card-stub"><slot /></section>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading'],
    emits: ['refresh'],
    template: '<div class="table-stub" :data-count="data.length"><slot /></div>',
  },
  'el-table-column': true,
  PaginationBar: {
    name: 'PaginationBar',
    props: ['currentPage', 'pageSize', 'total'],
    emits: ['update:currentPage', 'update:pageSize', 'change'],
    template: '<div class="pager-stub">{{ total }}</div>',
  },
  'el-icon': true,
}

function pageBody() {
  return mount(PerformancePage, {
    global: { stubs, directives: { loading: {} } },
  })
}

describe('模拟绩效页：汇总、明细与异常态', () => {
  beforeEach(() => {
    api.queryPerformance.mockReset().mockResolvedValue({
      data: { data: { records: [{ id: 1, strategyId: 1, totalPnlAmount: 1234.5 }], total: 1 } },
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

  it('挂载默认按策略 1 查询绩效与汇总，并渲染六张汇总卡', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.queryPerformance).toHaveBeenCalledWith(1, {})
    expect(api.queryPerformanceSummary).toHaveBeenCalledWith(1)
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    expect(wrapper.find('.pager-stub').text()).toBe('1')
    expect(wrapper.findAll('.card-stub')).toHaveLength(7)
    expect(wrapper.text()).toContain('累计盈亏')
    expect(wrapper.text()).toContain('1,234.50')
    expect(wrapper.text()).toContain('12.34%')
    expect(wrapper.text()).toContain('66.67%')
    wrapper.unmount()
  })

  it('没有策略 ID 时不发请求', async () => {
    const wrapper = pageBody()
    await flushPromises()
    expect(api.queryPerformance).toHaveBeenCalledTimes(1)

    await wrapper.find('.input-stub').setValue('')
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(api.queryPerformance).toHaveBeenCalledTimes(1)
    expect(api.queryPerformanceSummary).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('接口失败展示错误条并清空明细，重试恢复', async () => {
    api.queryPerformance.mockRejectedValueOnce(new Error('绩效服务 503'))
    const wrapper = pageBody()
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
