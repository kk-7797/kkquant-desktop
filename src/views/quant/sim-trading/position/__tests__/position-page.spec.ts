import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({ queryPositions: vi.fn() }))

vi.mock('@/api/modules/quant-sim-trading', () => api)

import PositionPage from '../index.vue'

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
  DataTable: {
    name: 'DataTable',
    props: ['data', 'density'],
    template: '<div class="table-stub" :data-count="(data || []).length" :data-density="density"><slot name="toolbar" /></div>',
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
    template: '<select class="select-stub" :value="modelValue"><slot /></select>',
  },
  NumberCell: { props: ['value'], template: '<span class="number-cell-stub" />' },
  'el-alert': {
    props: ['title'],
    template: '<div class="alert-stub"><span>{{ title }}</span><slot /></div>',
  },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
  'el-empty': { props: ['description'], template: '<div class="empty-stub">{{ description }}</div>' },
  'el-table-column': true,
  'el-form-item': { template: '<div><slot /></div>' },
  'el-icon': true,
}

function pageBody() {
  return mount(PositionPage, {
    global: { stubs, directives: { loading: {} } },
  })
}

describe('模拟持仓页：挂载、空态与异常态', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.queryPositions.mockReset().mockResolvedValue({ data: { data: [] } })
  })

  it('挂载即查询全部持仓，空列表展示空态', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.queryPositions).toHaveBeenCalledWith(undefined)
    expect(wrapper.find('.title-stub').text()).toContain('模拟持仓')
    expect(wrapper.find('.empty-stub').text()).toContain('暂无持仓数据')
    expect(wrapper.find('.table-stub').exists()).toBe(false)
    wrapper.unmount()
  })

  it('有持仓时渲染表格，查询条件按实例 ID 透传', async () => {
    api.queryPositions.mockResolvedValueOnce({
      data: { data: [{ instanceId: 'sim-1', symbol: '600000', quantity: 100 }] },
    })
    const wrapper = pageBody()
    await flushPromises()
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    expect(wrapper.find('.table-prefs').exists()).toBe(true)
    expect(wrapper.find('.table-stub').attributes('data-density')).toBe('comfortable')

    await wrapper.findComponent({ name: 'InstanceSelect' }).vm.$emit('update:modelValue', 'sim-9')
    await wrapper.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(api.queryPositions).toHaveBeenLastCalledWith('sim-9')
    wrapper.unmount()
  })

  it('加载失败展示错误原因与重试，不冒充空仓', async () => {
    api.queryPositions.mockRejectedValueOnce(new Error('网关 502'))
    const wrapper = pageBody()
    await flushPromises()

    expect(wrapper.find('.alert-stub').text()).toContain('持仓加载失败：网关 502')
    expect(wrapper.find('.empty-stub').text()).toContain('暂无持仓数据')

    await wrapper.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(api.queryPositions).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.alert-stub').exists()).toBe(false)
    wrapper.unmount()
  })
})
