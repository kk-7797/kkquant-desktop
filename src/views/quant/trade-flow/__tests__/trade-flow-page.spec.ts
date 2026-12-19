/**
 * 交易流水页：只读审计视图。
 * 这里要锁两件事——筛选条件别被页面吞掉（空串必须变成不传），
 * 以及接口失败时只能提示、不能清空已看到的流水或抛到控制台。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({
  listOrderLogs: vi.fn(),
  listFillLogs: vi.fn(),
}))

vi.mock('@/api/modules/quant-trade-flow', () => api)

const message = vi.hoisted(() => ({ error: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import TradeFlowPage from '../index.vue'

function ok(records: unknown[] = [], total = 0) {
  return { data: { data: { records, total } } }
}

const stubs = {
  PlaceholderText: { props: ['value'], template: '<span class="placeholder-stub" />' },
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  FilterBar: {
    props: ['model'],
    emits: ['search', 'reset'],
    template:
      '<div class="form-stub"><slot />' +
      '<button class="btn-stub" @click="$emit(\'search\')">查询</button>' +
      '<button class="btn-stub" @click="$emit(\'reset\')">重置</button></div>',
  },
  PageCard: { template: '<section class="card-stub"><slot /></section>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub"><slot /></span>' },
  PaginationBar: { props: ['currentPage', 'pageSize', 'total'], emits: ['change'], template: '<div class="pagination-stub" />' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-form-item': { template: '<div class="form-item"><slot /></div>' },
  'el-input': {
    props: ['modelValue', 'placeholder'],
    emits: ['update:modelValue'],
    template:
      '<input class="input-stub" :data-placeholder="placeholder" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-select': {
    props: ['modelValue'],
    emits: ['update:modelValue', 'change'],
    template:
      '<select class="select-stub" :value="modelValue" @change="$emit(\'update:modelValue\', $event.target.value); $emit(\'change\')"><slot /></select>',
  },
  'el-option': { props: ['label', 'value'], template: '<option :value="value">{{ label }}</option>' },
  'el-date-picker': true,
  'el-tabs': {
    props: ['modelValue'],
    emits: ['update:modelValue', 'tab-change'],
    template:
      '<div class="tabs-stub">' +
      '<button class="tab-order" @click="$emit(\'update:modelValue\', \'order\'); $emit(\'tab-change\', \'order\')">委托</button>' +
      '<button class="tab-fill" @click="$emit(\'update:modelValue\', \'fill\'); $emit(\'tab-change\', \'fill\')">成交</button>' +
      '<slot /></div>',
  },
  'el-tab-pane': { props: ['name'], template: '<section class="pane-stub"><slot /></section>' },
  'el-table-column': true,
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-button': {
    inheritAttrs: false,
    template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>',
  },
}

function page() {
  setActivePinia(createPinia())
  return mount(TradeFlowPage, { global: { stubs, directives: { loading: {} } } })
}

describe('交易流水页', () => {
  beforeEach(() => {
    api.listOrderLogs.mockReset().mockResolvedValue(ok())
    api.listFillLogs.mockReset().mockResolvedValue(ok())
    message.error.mockReset()
  })

  it('挂载即按默认分页拉取委托，空筛选不传空串', async () => {
    const wrapper = page()
    await flushPromises()

    expect(api.listOrderLogs).toHaveBeenCalledTimes(1)
    const params = api.listOrderLogs.mock.calls[0][0]
    expect(params.pageNum).toBe(1)
    expect(params.pageSize).toBe(20)
    expect(params.instanceId).toBeUndefined()
    expect(params.symbol).toBeUndefined()
    expect(params.market).toBeUndefined()
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('0')
    wrapper.unmount()
  })

  it('填了筛选条件后点查询：文本条件透传，账户 ID 转数字，市场口径照抄', async () => {
    const wrapper = page()
    await flushPromises()

    const inputs = wrapper.findAll('.input-stub')
    await inputs[0].setValue('7')
    await inputs[1].setValue('sim-1')
    await inputs[2].setValue('600000')
    await wrapper.find('.select-stub').setValue('SIM')
    await wrapper.findAll('.btn-stub')[1].trigger('click')
    await flushPromises()

    const last = api.listOrderLogs.mock.calls.at(-1)?.[0]
    expect(last.instanceId).toBe('sim-1')
    expect(last.symbol).toBe('600000')
    expect(last.accountId).toBe(7)
    expect(last.market).toBe('SIM')
    wrapper.unmount()
  })

  it('委托接口失败只提示，不清空流水分页状态也不崩', async () => {
    api.listOrderLogs.mockRejectedValueOnce(new Error('网关 502'))
    const wrapper = page()
    await flushPromises()

    expect(message.error).toHaveBeenCalledWith('网关 502')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('0')
    expect(wrapper.find('.card-stub').exists()).toBe(true)

    await wrapper.findAll('.btn-stub')[1].trigger('click')
    await flushPromises()
    expect(api.listOrderLogs).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('切到成交页签后改查成交接口，且默认不按委托收敛', async () => {
    const wrapper = page()
    await flushPromises()

    await wrapper.find('.tab-fill').trigger('click')
    await flushPromises()

    expect(api.listFillLogs).toHaveBeenCalledTimes(1)
    expect(api.listFillLogs.mock.calls[0][0].orderLogId).toBeUndefined()
    expect(api.listOrderLogs).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
