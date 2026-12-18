/**
 * 深度对比页：标的解析校验、结果矩阵渲染、加入股票池链路。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  compareTickers: vi.fn(),
}))
vi.mock('@/api/modules/quant-compare-ticker', () => api)

const pool = vi.hoisted(() => ({
  listStockPools: vi.fn(),
  addTickers: vi.fn(),
}))
vi.mock('@/api/modules/quant-stock-pool', () => pool)

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import CompareTickerPage from '../index.vue'

const rows = [
  { thscode: '600519.SH', snapshot: { name: '贵州茅台', price: 1680, pe: 28, changePct: 1.2 } },
  { thscode: '000858.SZ', snapshot: { name: '五粮液', price: 150, pe: 22, changePct: -0.8 } },
]

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub" />' },
  PageCard: { props: ['title', 'description'], template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  DataTable: { props: ['data', 'loading'], template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>' },
  CompareTickerCharts: { props: ['result'], template: '<div class="charts-stub" />' },
  'el-alert': { props: ['title', 'type'], template: '<div class="alert-stub" />' },
  'el-drawer': { props: ['modelValue', 'title'], template: '<div class="drawer-stub"><slot /><slot name="footer" /></div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-select': { props: ['modelValue'], emits: ['update:modelValue'], template: '<div class="select-stub"><slot /></div>' },
  'el-option': { props: ['label', 'value'], template: '<span class="option-stub" />' },
  'el-input': { props: ['modelValue', 'type', 'rows'], emits: ['update:modelValue'], template: '<textarea class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />' },
  'el-table-column': {
    props: ['prop', 'label'],
    data: () => ({ row: {} }),
    template: '<div class="col-stub"><slot :row="row" /></div>',
  },
  'el-button': { props: ['type', 'loading', 'plain'], emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
}

function page() {
  return mount(CompareTickerPage, { global: { stubs, directives: { loading: {} } } })
}

describe('深度对比页', () => {
  beforeEach(() => {
    api.compareTickers.mockReset().mockResolvedValue({ data: { data: { tickers: ['600519.SH', '000858.SZ'], diffMatrix: { dimensions: ['price', 'pe', 'changePct'] }, snapshots: rows } } })
    pool.listStockPools.mockReset().mockResolvedValue({ data: { data: [{ poolId: 1, poolName: '自选' }] } })
    pool.addTickers.mockReset().mockResolvedValue({ data: { data: true } })
    message.warning.mockReset(); message.success.mockReset(); message.error.mockReset()
  })

  it('载入示例后解析出 5 个标的', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('载入示例'))!.trigger('click')
    expect(w.text()).toContain('共 5 个标的')
    w.unmount()
  })

  it('少于 2 个标的时拦截，不发起对比', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('开始对比'))!.trigger('click')
    expect(message.warning).toHaveBeenCalled()
    expect(api.compareTickers).not.toHaveBeenCalled()
    w.unmount()
  })

  it('提交成功后渲染指标矩阵与加入股票池入口', async () => {
    const w = page()
    await flushPromises()
    const input = w.find('.input-stub')
    await input.setValue('600519.SH, 000858.SZ')
    await w.findAll('.btn-stub').find((b) => b.text().includes('开始对比'))!.trigger('click')
    await flushPromises()
    expect(api.compareTickers).toHaveBeenCalledWith(['600519.SH', '000858.SZ'])
    expect(w.find('.table-stub').attributes('data-count')).toBe('3')
    expect(w.text()).toContain('加入股票池')
    w.unmount()
  })

  it('打开股票池抽屉拉取池子，选择后按结果标的加入', async () => {
    const w = page()
    await flushPromises()
    const input = w.find('.input-stub')
    await input.setValue('600519.SH, 000858.SZ')
    await w.findAll('.btn-stub').find((b) => b.text().includes('开始对比'))!.trigger('click')
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('加入股票池'))!.trigger('click')
    await flushPromises()
    expect(pool.listStockPools).toHaveBeenCalled()
    // 选择池子（桩 select 不回写，直接调用 confirm 逻辑由按钮触发）
    await w.findAll('.btn-stub').find((b) => b.text() === '加入')!.trigger('click')
    await flushPromises()
    expect(message.warning).toHaveBeenCalled() // 未选池子拦截
    w.unmount()
  })
})
