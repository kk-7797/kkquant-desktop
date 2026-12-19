/**
 * 股票池页：池列表加载与选中明细、勾选多选移除、批量添加标的。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const poolApi = vi.hoisted(() => ({
  listStockPools: vi.fn(),
  saveStockPool: vi.fn(),
  deleteStockPool: vi.fn(),
  listPoolItems: vi.fn(),
  addTickers: vi.fn(),
  removeTickers: vi.fn(),
}))
vi.mock('@/api/modules/quant-stock-pool', () => poolApi)

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
const confirm = vi.hoisted(() => vi.fn().mockResolvedValue('confirm'))
vi.mock('element-plus', () => ({
  ElMessage: message,
  ElMessageBox: { confirm },
}))

import StockPoolPage from '../index.vue'

const pools = [
  { poolId: 1, poolName: '核心池', poolType: 'CORE', description: '龙头', isPublic: 1 },
]
const items = [
  { thscode: '600519.SH', tickerName: '贵州茅台', weight: 0.5, addedReason: '龙头' },
]

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  FilterBar: { props: ['model'], emits: ['search', 'reset'], template: '<div class="filter-stub"><slot /></div>' },
  PageCard: { props: ['title', 'description'], template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading'],
    emits: ['selection-change', 'row-click', 'refresh'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StockPoolOverview: { props: ['poolList', 'items', 'selectedPool'], template: '<div class="overview-stub" />' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-radio-group': { props: ['modelValue'], emits: ['update:modelValue'], template: '<div class="radio-group-stub"><slot /></div>' },
  'el-radio-button': { props: ['value'], template: '<label class="radio-btn-stub"><slot /></label>' },
  'el-radio': { props: ['value'], template: '<label class="radio-stub"><slot /></label>' },
  'el-select': { props: ['modelValue'], emits: ['update:modelValue'], template: '<div class="select-stub"><slot /></div>' },
  'el-option': { props: ['label', 'value'], template: '<span class="option-stub" />' },
  'el-input': { props: ['modelValue'], emits: ['update:modelValue'], template: '<textarea class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />' },
  'el-table-column': {
    props: ['prop', 'label'],
    data: () => ({ row: {} }),
    template: '<div class="col-stub"><slot :row="row" /></div>',
  },
  'el-button': { props: ['type', 'disabled', 'link', 'size'], emits: ['click'], template: '<button class="btn-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>' },
  'el-tag': { props: ['type', 'size'], template: '<span class="tag-stub"><slot /></span>' },
  'el-dialog': { props: ['modelValue', 'title'], template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>' },
  'el-alert': { props: ['title', 'type'], template: '<div class="alert-stub" />' },
}

function page() {
  setActivePinia(createPinia())
  return mount(StockPoolPage, { global: { stubs, directives: { loading: {} } } })
}

async function selectPool(w: ReturnType<typeof page>) {
  const tables = w.findAllComponents({ name: 'DataTable' })
  await tables[0].vm.$emit('row-click', pools[0])
  await flushPromises()
}

describe('股票池页', () => {
  beforeEach(() => {
    poolApi.listStockPools.mockReset().mockResolvedValue({ data: { data: pools } })
    poolApi.listPoolItems.mockReset().mockResolvedValue({ data: { data: items } })
    poolApi.saveStockPool.mockReset().mockResolvedValue({ data: { data: true } })
    poolApi.deleteStockPool.mockReset().mockResolvedValue({ data: { data: true } })
    poolApi.addTickers.mockReset().mockResolvedValue({ data: { data: true } })
    poolApi.removeTickers.mockReset().mockResolvedValue({ data: { data: true } })
    message.warning.mockReset(); message.success.mockReset(); message.error.mockReset()
    confirm.mockClear().mockResolvedValue('confirm')
  })

  it('载入池列表，选中池后拉取明细', async () => {
    const w = page()
    await flushPromises()
    expect(poolApi.listStockPools).toHaveBeenCalled()
    await selectPool(w)
    expect(poolApi.listPoolItems).toHaveBeenCalledWith(1)
    w.unmount()
  })

  it('勾选标的后确认移除，调用 removeTickers', async () => {
    const w = page()
    await flushPromises()
    await selectPool(w)
    const tables = w.findAllComponents({ name: 'DataTable' })
    await tables[1].vm.$emit('selection-change', [{ thscode: '600519.SH' }])
    const removeBtn = w.findAll('.btn-stub').find((b) => b.text().includes('移除所选'))!
    expect(removeBtn.attributes('disabled')).toBeUndefined()
    expect(removeBtn.text()).toContain('1')
    await removeBtn.trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(poolApi.removeTickers).toHaveBeenCalledWith(1, ['600519.SH'])
    w.unmount()
  })

  it('添加标的解析代码并调用 addTickers', async () => {
    const w = page()
    await flushPromises()
    await selectPool(w)
    await w.findAll('.btn-stub').find((b) => b.text().includes('添加标的'))!.trigger('click')
    const inputs = w.findAll('.input-stub')
    await inputs[2].setValue('600519.SH, 000858.SZ')
    await w.findAll('.btn-stub').find((b) => b.text() === '添加')!.trigger('click')
    await flushPromises()
    expect(poolApi.addTickers).toHaveBeenCalledWith(1, ['600519.SH', '000858.SZ'])
    w.unmount()
  })
})
