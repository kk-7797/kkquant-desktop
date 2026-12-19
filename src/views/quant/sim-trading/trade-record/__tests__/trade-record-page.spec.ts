import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({ queryTradeRecords: vi.fn() }))

vi.mock('@/api/modules/quant-sim-trading', () => api)

import TradeRecordPage from '../index.vue'

const stubs = {
  PageHeader: {
    props: ['title', 'description'],
    template: '<header class="title-stub">{{ title }}</header>',
  },
  FilterBar: {
    props: ['model'],
    emits: ['search', 'reset'],
    template:
      '<div class="form-stub"><slot /><button class="btn-stub" @click="$emit(\'search\')">查询</button><button class="btn-stub" @click="$emit(\'reset\')">重置</button></div>',
  },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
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
  InstanceSelect: {
    name: 'InstanceSelect',
    props: ['modelValue'],
    emits: ['update:modelValue', 'change'],
    template: '<select class="select-stub" :value="modelValue" />',
  },
  PnlText: { props: ['value', 'mode'], template: '<span class="pnl-stub" />' },
  NumberCell: { props: ['value'], template: '<span class="number-cell-stub" />' },
  PaginationBar: {
    name: 'PaginationBar',
    props: ['currentPage', 'pageSize', 'total'],
    emits: ['update:currentPage', 'update:pageSize', 'change'],
    template: '<div class="pager-stub">{{ total }}</div>',
  },
  'el-alert': {
    props: ['title'],
    template: '<div class="alert-stub"><span>{{ title }}</span><slot /></div>',
  },
  'el-input': {
    props: ['modelValue', 'placeholder'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :placeholder="placeholder" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-date-picker': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<button class="range-stub" @click="$emit(\'update:modelValue\', [\'2026-01-01\', \'2026-01-31\'])">选择区间</button>',
  },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
  'el-table-column': true,
  'el-form-item': { template: '<div><slot /></div>' },
  'el-icon': true,
}

function pageBody() {
  return mount(TradeRecordPage, { global: { stubs } })
}

describe('模拟成交记录页：查询、重置与异常态', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.queryTradeRecords.mockReset().mockResolvedValue({
      data: { data: { records: [{ id: 1, symbol: '600000', returnRate: 0.1234 }], total: 1 } },
    })
  })

  it('挂载查询默认分页，records 与 total 正确落到表格和分页', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.queryTradeRecords).toHaveBeenCalledWith({
      symbol: undefined,
      instanceId: undefined,
      strategyId: undefined,
      startTime: undefined,
      endTime: undefined,
      pageNum: 1,
      pageSize: 15,
    })
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    expect(wrapper.find('.table-prefs').exists()).toBe(true)
    expect(wrapper.find('.table-stub').attributes('data-density')).toBe('comfortable')
    expect(wrapper.find('.pager-stub').text()).toBe('1')
    wrapper.unmount()
  })

  it('筛选条件按契约转换：空串转 undefined、策略 ID 转数字、日期区间拆起止', async () => {
    const wrapper = pageBody()
    await flushPromises()

    const inputs = wrapper.findAll('.input-stub')
    await inputs[0].setValue('600000')
    await inputs[1].setValue('42')
    await wrapper.find('.range-stub').trigger('click')
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()

    expect(api.queryTradeRecords).toHaveBeenLastCalledWith({
      symbol: '600000',
      instanceId: undefined,
      strategyId: 42,
      startTime: '2026-01-01',
      endTime: '2026-01-31',
      pageNum: 1,
      pageSize: 15,
    })
    wrapper.unmount()
  })

  it('重置清空筛选并重新查询', async () => {
    const wrapper = pageBody()
    await flushPromises()

    await wrapper.findAll('.input-stub')[0].setValue('600000')
    const buttons = wrapper.findAll('.btn-stub')
    await buttons[1].trigger('click')
    await flushPromises()

    expect((wrapper.findAll('.input-stub')[0].element as HTMLInputElement).value).toBe('')
    expect(api.queryTradeRecords).toHaveBeenLastCalledWith({
      symbol: undefined,
      instanceId: undefined,
      strategyId: undefined,
      startTime: undefined,
      endTime: undefined,
      pageNum: 1,
      pageSize: 15,
    })
    wrapper.unmount()
  })

  it('接口失败展示错误条并清空旧数据，重试恢复', async () => {
    api.queryTradeRecords.mockRejectedValueOnce(new Error('成交服务 503'))
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.find('.alert-stub').text()).toContain('成交记录加载失败：成交服务 503')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('0')

    await wrapper.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(api.queryTradeRecords).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.alert-stub').exists()).toBe(false)
    wrapper.unmount()
  })
})
