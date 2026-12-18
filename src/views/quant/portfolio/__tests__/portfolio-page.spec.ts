/**
 * 投资组合页：列表 + 净值/Brinson 两块图表 + 构建组合弹窗。
 * 审计表 6 第 3 条要求"持仓类页面一条冒烟 + 一条关键交互"，这里锁住
 * 组合选中后必须同时拉净值与归因、以及权重和不为 1 时不允许提交。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const request = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/api/base', () => ({ default: request }))

const chart = vi.hoisted(() => ({ setOption: vi.fn(), dispose: vi.fn() }))
vi.mock('echarts/core', () => ({ use: vi.fn(), init: vi.fn(() => chart) }))
vi.mock('echarts/charts', () => ({ LineChart: {}, BarChart: {} }))
vi.mock('echarts/components', () => ({
  GridComponent: {}, TooltipComponent: {}, LegendComponent: {}, DataZoomComponent: {},
}))
vi.mock('echarts/renderers', () => ({ CanvasRenderer: {} }))

const message = vi.hoisted(() => ({ success: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import PortfolioPage from '../index.vue'

const stubs = {
  PageHeader: { props: ['title'], template: '<header class="title-stub"><slot name="actions" /></header>' },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  ChartCard: {
    name: 'ChartCard',
    props: ['title'],
    template: '<section class="chart-stub"><slot name="actions" /><slot /></section>',
  },
  DataTable: {
    name: 'DataTable',
    props: ['data'],
    emits: ['current-change'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  NumberCell: { props: ['value'], template: '<span class="number-cell-stub" />' },
  'el-button': {
    props: ['disabled'],
    template: '<button class="btn-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  'el-table-column': true,
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-select': { props: ['modelValue'], template: '<div class="select-stub"><slot /></div>' },
  'el-option': true,
  'el-dialog': { props: ['modelValue', 'title'], template: '<div class="dialog-stub">{{ title }}<slot /><slot name="footer" /></div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item">{{ label }}<slot /></div>' },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-input-number': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="num-stub" :value="modelValue" @input="$emit(\'update:modelValue\', Number($event.target.value))" />',
  },
  'el-text': { template: '<span class="text-stub"><slot /></span>' },
}

function page() {
  return mount(PortfolioPage, { global: { stubs, directives: { loading: {} } } })
}

const listRow = { id: 7, name: '核心组合', benchmark: '000300.SH', nav: 1.12, dailyReturn: 0.8, createTime: '2026-11-01' }

describe('投资组合页', () => {
  beforeEach(() => {
    request.get.mockReset().mockResolvedValue({ data: { data: [listRow] } })
    request.post.mockReset().mockResolvedValue({ data: { data: {} } })
    chart.setOption.mockReset()
    message.success.mockReset()
  })

  it('挂载即拉组合列表并渲染行数', async () => {
    const wrapper = page()
    await flushPromises()

    expect(request.get).toHaveBeenCalledWith('/quant/portfolio/list')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    wrapper.unmount()
  })

  it('选中组合后同时拉净值与 Brinson 归因', async () => {
    const wrapper = page()
    await flushPromises()

    const table = wrapper.findComponent({ name: 'DataTable' })
    // findComponent 的返回类型是 WrapperLike，运行时确有 vm；断言里显式收窄，避免 vue-tsc 报 TS2339。
    ;(table as unknown as { vm: { $emit: (event: string, payload: unknown) => void } }).vm.$emit(
      'current-change',
      listRow,
    )
    await flushPromises()

    const urls = request.get.mock.calls.map((c) => c[0])
    expect(urls).toContain('/quant/portfolio/7/nav')
    expect(request.post).toHaveBeenCalledWith(
      '/quant/attribution/brinson',
      expect.objectContaining({ portfolioId: 7 }),
    )
    expect(chart.setOption).toHaveBeenCalled()
    wrapper.unmount()
  })

  it('权重和不为 1 时确定按钮禁用，凑够 1 才提交', async () => {
    const wrapper = page()
    await flushPromises()

    await wrapper.findAll('.btn-stub').find((b) => b.text() === '构建组合')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.dialog-stub').exists()).toBe(true)

    const submit = () => wrapper.findAll('.btn-stub').find((b) => b.text() === '确定')!
    expect(submit().attributes('disabled')).toBeDefined()

    await wrapper.find('.num-stub').setValue('1')
    await flushPromises()
    expect(submit().attributes('disabled')).toBeUndefined()

    await submit().trigger('click')
    await flushPromises()
    expect(request.post).toHaveBeenCalledWith(
      '/quant/portfolio/create',
      expect.objectContaining({ holdings: [{ symbol: '', weight: 1 }] }),
    )
    expect(message.success).toHaveBeenCalledWith('组合创建成功')
    wrapper.unmount()
  })
})
