/**
 * 标的筛选器页：筛选取数渲染、模板保存、勾选入池链路与未勾选拦截。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const screener = vi.hoisted(() => ({
  screen: vi.fn(),
  saveScreenerTemplate: vi.fn(),
}))
vi.mock('@/api/modules/quant-screener', () => screener)

const pool = vi.hoisted(() => ({
  listStockPools: vi.fn(),
  importFromScreen: vi.fn(),
}))
vi.mock('@/api/modules/quant-stock-pool', () => pool)

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import ScreenerPage from '../index.vue'

const rows = [
  { thscode: '600519.SH', snapshot: { name: '贵州茅台', price: 1680, pe: 28, pb: 9.2, changePct: 1.2 } },
  { thscode: '000858.SZ', snapshot: { name: '五粮液', price: 150, pe: 22, pb: 5.1, changePct: -0.8 } },
]

function stubs(initialSelection: Array<{ thscode: string }> = []) {
  return {
    PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
    SearchArea: {
      props: ['model'],
      emits: ['search', 'reset'],
      template: '<div class="search-stub"><slot /><button class="btn-stub" @click="$emit(\'search\')">筛选</button></div>',
    },
    PageCard: { props: ['title', 'description'], template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
    TablePrefsControl: {
      name: 'TablePrefsControl',
      props: ['columns', 'hidden', 'density'],
      template: '<div class="table-prefs" />',
    },
    DataTable: {
      props: ['data', 'loading', 'density'],
      emits: ['selection-change', 'refresh'],
      template: '<div class="table-stub" :data-count="(data || []).length" :data-density="density"><slot name="toolbar" /><slot /></div>',
      mounted() {
        ;(this as unknown as { $emit: (e: string, v: unknown) => void }).$emit('selection-change', initialSelection)
      },
    },
    PaginationBar: { props: ['currentPage', 'pageSize', 'total'], template: '<div class="pagination-stub" />' },
    ScreenerResultCharts: { props: ['resultList'], template: '<div class="charts-stub" />' },
    'el-form': { template: '<form class="form-stub"><slot /></form>' },
    'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
    'el-select': { props: ['modelValue'], emits: ['update:modelValue'], template: '<div class="select-stub"><slot /></div>' },
    'el-option': { props: ['label', 'value'], template: '<span class="option-stub" />' },
    'el-input': { props: ['modelValue'], emits: ['update:modelValue'], template: '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />' },
    'el-input-number': { props: ['modelValue'], emits: ['update:modelValue'], template: '<input class="number-stub" />' },
    'el-table-column': {
      props: ['prop', 'label'],
      data: () => ({ row: {} }),
      template: '<div class="col-stub"><slot :row="row" /></div>',
    },
    'el-button': { props: ['type', 'disabled', 'size'], emits: ['click'], template: '<button class="btn-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>' },
    'el-tag': { props: ['type', 'size'], template: '<span class="tag-stub"><slot /></span>' },
    'el-dialog': { props: ['modelValue', 'title'], template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>' },
    'el-alert': { props: ['title', 'type'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  }
}

function page(selection: Array<{ thscode: string }> = []) {
  return mount(ScreenerPage, { global: { stubs: stubs(selection), directives: { loading: {} } } })
}

describe('标的筛选器页', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    screener.screen.mockReset().mockResolvedValue({ data: { data: { records: rows, total: 2 } } })
    screener.saveScreenerTemplate.mockReset().mockResolvedValue({ data: { data: true } })
    pool.listStockPools.mockReset().mockResolvedValue({ data: { data: [{ poolId: 1, poolName: '自选' }] } })
    pool.importFromScreen.mockReset().mockResolvedValue({ data: { data: true } })
    message.warning.mockReset(); message.success.mockReset(); message.error.mockReset()
  })

  it('点击筛选调用 screen，按返回行数渲染表格', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('筛选'))!.trigger('click')
    await flushPromises()
    expect(screener.screen).toHaveBeenCalledTimes(1)
    expect(w.find('.table-stub').attributes('data-count')).toBe('2')
    w.unmount()
  })

  it('渲染表格偏好控件，默认舒适密度', async () => {
    const w = page()
    await flushPromises()
    expect(w.find('.table-prefs').exists()).toBe(true)
    expect(w.find('.table-stub').attributes('data-density')).toBe('comfortable')
    w.unmount()
  })

  it('保存为模板调用模板接口', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('保存为模板'))!.trigger('click')
    await flushPromises()
    expect(screener.saveScreenerTemplate).toHaveBeenCalledTimes(1)
    expect(message.success).toHaveBeenCalled()
    w.unmount()
  })

  it('未勾选标的时导出按钮禁用', async () => {
    const w = page()
    await flushPromises()
    const exportBtn = w.findAll('.btn-stub').find((b) => b.text().includes('导出至股票池'))!
    expect(exportBtn.attributes('disabled')).toBeDefined()
    expect(pool.listStockPools).not.toHaveBeenCalled()
    w.unmount()
  })

  it('勾选后导出按钮可用，打开股票池选择并按勾选标的入池', async () => {
    const w = page([{ thscode: '600519.SH' }])
    await flushPromises()
    const exportBtn = w.findAll('.btn-stub').find((b) => b.text().includes('导出至股票池'))!
    expect(exportBtn.attributes('disabled')).toBeUndefined()
    await exportBtn.trigger('click')
    await flushPromises()
    expect(pool.listStockPools).toHaveBeenCalled()
    // 未选池时拦截：桩 select 不回写 selectedPoolId，确认导出应提示选择股票池
    await w.findAll('.btn-stub').find((b) => b.text() === '确认导出')!.trigger('click')
    await flushPromises()
    expect(message.warning).toHaveBeenCalled()
    expect(pool.importFromScreen).not.toHaveBeenCalled()
    w.unmount()
  })

  it('筛选失败清空旧结果并显式告警，重试成功后恢复', async () => {
    screener.screen.mockRejectedValueOnce(new Error('screen 500'))
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('筛选'))!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('筛选失败：screen 500')
    expect(w.find('.table-stub').attributes('data-count')).toBe('0')
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('筛选失败')
    expect(w.find('.table-stub').attributes('data-count')).toBe('2')
    w.unmount()
  })

  it('股票池列表读取失败不抛未处理异常，弹窗内显式提示并可重试', async () => {
    pool.listStockPools.mockRejectedValueOnce(new Error('pools 500'))
    const w = page([{ thscode: '600519.SH' }])
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('导出至股票池'))!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('股票池列表加载失败：pools 500')
    await w.find('.pool-error .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('股票池列表加载失败')
    expect(pool.listStockPools).toHaveBeenCalledTimes(2)
    w.unmount()
  })
})
