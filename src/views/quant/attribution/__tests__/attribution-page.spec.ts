/**
 * 绩效归因页：按后端真实字段加载研究员排名、组合对比与差异矩阵。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const request = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/api/base', () => ({ default: request }))

const chart = vi.hoisted(() => ({ setOption: vi.fn(), clear: vi.fn(), dispose: vi.fn() }))
vi.mock('echarts/core', () => ({ use: vi.fn(), init: vi.fn(() => chart) }))
vi.mock('echarts/charts', () => ({ LineChart: {}, HeatmapChart: {} }))
vi.mock('echarts/components', () => ({
  GridComponent: {}, TooltipComponent: {}, LegendComponent: {}, VisualMapComponent: {},
}))
vi.mock('echarts/renderers', () => ({ CanvasRenderer: {} }))

import AttributionPage from '../index.vue'

const stubs = {
  PageHeader: { props: ['title'], template: '<header class="title-stub"><slot name="actions" /></header>' },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  ChartCard: { props: ['title', 'empty'], template: '<section class="chart-stub" :data-empty="empty"><slot /></section>' },
  DataTable: { props: ['data'], template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>' },
  NumberCell: { props: ['value'], template: '<span class="number-cell-stub">{{ value }}</span>' },
  'el-tabs': { template: '<div class="tabs-stub"><slot /></div>' },
  'el-tab-pane': { props: ['label'], template: '<div class="tab-pane-stub"><slot /></div>' },
  'el-button': { template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': { props: ['prop', 'label'], template: '<div class="col-stub" />' },
  'el-select': {
    props: ['modelValue', 'multiple'],
    emits: ['update:modelValue', 'change'],
    template: '<div class="select-stub" @click.multiple="$emit(\'update:modelValue\', [7, 8]); $emit(\'change\', [7, 8])"><slot /></div>',
  },
  'el-option': true,
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-dialog': { props: ['modelValue', 'title'], template: '<div class="dialog-stub">{{ title }}<slot /></div>' },
}

function page() {
  setActivePinia(createPinia())
  return mount(AttributionPage, { global: { stubs, directives: { loading: {} } } })
}

describe('绩效归因页', () => {
  beforeEach(() => {
    chart.setOption.mockReset()
    chart.clear.mockReset()
    request.post.mockReset()
    request.get.mockReset().mockImplementation((url: string) => {
      if (url === '/quant/attribution/ranking') {
        return Promise.resolve({ data: { data: [{ researcherId: 10, reportCount: 3, score: 30 }] } })
      }
      if (url === '/quant/portfolio/list') {
        return Promise.resolve({ data: { data: [{ portfolioId: 7, portfolioName: '核心组合' }] } })
      }
      if (url === '/quant/attribution/diff-matrix') {
        return Promise.resolve({
          data: { data: { portfolios: ['研究员#10', '研究员#20'], effects: ['reportCountDiff'], matrix: [[0, 2], [2, 0]] } },
        })
      }
      return Promise.resolve({ data: { data: [] } })
    })
  })

  it('挂载加载排名、组合选项与差异矩阵，方阵转换为热力图三元组', async () => {
    const w = page()
    await flushPromises()
    expect(request.get).toHaveBeenCalledWith('/quant/attribution/ranking', { params: { period: 'QUARTERLY' } })
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    expect(chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        xAxis: { type: 'category', data: ['研究员#10', '研究员#20'] },
        yAxis: { type: 'category', data: ['研究员#10', '研究员#20'] },
        series: [expect.objectContaining({ type: 'heatmap', data: [[0, 0, 0], [1, 0, 2], [0, 1, 2], [1, 1, 0]] })],
      }),
      true,
    )
    w.unmount()
  })

  it('组合对比按后端 series[].values 映射 ECharts data，并按所选组合过滤', async () => {
    request.post.mockResolvedValue({
      data: {
        data: {
          names: ['A', 'B'],
          dates: ['2026-11-01', '2026-11-02'],
          series: [
            { portfolioId: 7, name: 'A', values: [1, 1.01] },
            { portfolioId: 8, name: 'B', values: [1, 0.99] },
          ],
        },
      },
    })
    const w = page()
    await flushPromises()
    const selects = w.findAll('.select-stub')
    await selects[1].trigger('click')
    await flushPromises()
    expect(chart.setOption).toHaveBeenCalledWith(
      expect.objectContaining({
        series: [
          expect.objectContaining({ name: 'A', data: [1, 1.01] }),
          expect.objectContaining({ name: 'B', data: [1, 0.99] }),
        ],
      }),
      true,
    )
    w.unmount()
  })
})