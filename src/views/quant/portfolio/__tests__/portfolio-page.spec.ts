/**
 * 投资组合页：列表 + 净值/超额曲线 + 构建组合弹窗。
 * 锁住组合选中后按后端契约拉净值、创建提交后端实体字段、
 * 以及权重和不为 1 时不允许提交。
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

const message = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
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
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}</div>' },
}

function page() {
  return mount(PortfolioPage, { global: { stubs, directives: { loading: {} } } })
}

const listRow = { portfolioId: 7, portfolioName: '核心组合', benchmark: '000300.SH', status: 'ACTIVE', holdingsJson: '[{"symbol":"600519","weight":1}]', createTime: '2026-11-01' }
const normalizedRow = { id: 7, name: '核心组合', benchmark: '000300.SH', status: 'ACTIVE', holdingsJson: '[{"symbol":"600519","weight":1}]', createTime: '2026-11-01' }

describe('投资组合页', () => {
  beforeEach(() => {
    request.get.mockReset().mockImplementation((url: string) => {
      if (url === '/quant/portfolio/list') return Promise.resolve({ data: { data: [listRow] } })
      if (url === '/quant/portfolio/7/nav') {
        return Promise.resolve({ data: { data: [{ tradeDate: '2026-11-01', nav: 1.0, excessReturn: 0.01 }, { tradeDate: '2026-11-02', nav: 1.02, excessReturn: 0.02 }] } })
      }
      return Promise.resolve({ data: { data: [] } })
    })
    request.post.mockReset().mockResolvedValue({ data: { data: { portfolioId: 9 } } })
    chart.setOption.mockReset()
    chart.dispose.mockReset()
    ;(chart as unknown as { clear: () => void }).clear = vi.fn()
    message.success.mockReset()
    message.error.mockReset()
  })

  it('挂载即拉组合列表并渲染行数', async () => {
    const wrapper = page()
    await flushPromises()

    expect(request.get).toHaveBeenCalledWith('/quant/portfolio/list')
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('1')
    wrapper.unmount()
  })

  it('选中组合后按后端真实字段拉净值并渲染曲线，不再发送无效 Brinson 请求', async () => {
    const wrapper = page()
    await flushPromises()

    const table = wrapper.findComponent({ name: 'DataTable' })
    ;(table as unknown as { vm: { $emit: (event: string, payload: unknown) => void } }).vm.$emit(
      'current-change',
      normalizedRow,
    )
    await flushPromises()

    const urls = request.get.mock.calls.map((c) => c[0])
    expect(urls).toContain('/quant/portfolio/7/nav')
    expect(request.post).not.toHaveBeenCalled()
    expect(chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        series: expect.arrayContaining([
          expect.objectContaining({ name: '组合净值', data: [1, 1.02] }),
        ]),
      }),
      true,
    )
    wrapper.unmount()
  })

  it('重复标的在前端拦截，不提交创建请求', async () => {
    const wrapper = page()
    await flushPromises()
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '构建组合')!.trigger('click')
    await flushPromises()
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '添加持仓')!.trigger('click')
    await flushPromises()
    const inputs = wrapper.findAll('.input-stub')
    await inputs[0].setValue('重复组合')
    await inputs[1].setValue('600519')
    await inputs[2].setValue('600519')
    const nums = wrapper.findAll('.num-stub')
    await nums[0].setValue('0.5')
    await nums[1].setValue('0.5')
    await flushPromises()
    const submit = wrapper.findAll('.btn-stub').find((b) => b.text() === '确定')!
    expect(submit.attributes('disabled')).toBeUndefined()
    await submit.trigger('click')
    await flushPromises()
    expect(message.error).toHaveBeenCalledWith('持仓存在重复标的：600519')
    expect(request.post).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('权重和不为 1 时确定按钮禁用，凑够 1 且填写标的后按后端字段提交', async () => {
    const wrapper = page()
    await flushPromises()

    await wrapper.findAll('.btn-stub').find((b) => b.text() === '构建组合')!.trigger('click')
    await flushPromises()
    expect(wrapper.find('.dialog-stub').exists()).toBe(true)

    const submit = () => wrapper.findAll('.btn-stub').find((b) => b.text() === '确定')!
    expect(submit().attributes('disabled')).toBeDefined()

    const inputs = wrapper.findAll('.input-stub')
    await inputs[inputs.length - 2].setValue('稳健组合')
    await inputs[inputs.length - 1].setValue('600519')
    await wrapper.find('.num-stub').setValue('1')
    await flushPromises()
    expect(submit().attributes('disabled')).toBeUndefined()

    await submit().trigger('click')
    await flushPromises()
    expect(request.post).toHaveBeenCalledWith(
      '/quant/portfolio/create',
      expect.objectContaining({
        portfolioName: '稳健组合',
        benchmark: '000300.SH',
        status: 'ACTIVE',
        holdingsJson: '[{"symbol":"600519","weight":1}]',
      }),
    )
    expect(message.success).toHaveBeenCalledWith('组合创建成功')
    wrapper.unmount()
  })
})
