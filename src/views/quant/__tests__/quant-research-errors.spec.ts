/**
 * 量化研究/股票池/情绪页三态（B3-9 续）：研究分析、股票池管理、市场情绪日报龙虎榜
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { ref } from 'vue'

const quantApi = vi.hoisted(() => ({ getEvalRanking: vi.fn(), getBacktestList: vi.fn(), getCompareList: vi.fn() }))
const sentimentApi = vi.hoisted(() => ({
  sentimentOverview: vi.fn(), sentimentThemes: vi.fn(), sentimentIndustries: vi.fn(),
  sentimentLhb: vi.fn(), runSentimentReport: vi.fn(),
}))
const poolApi = vi.hoisted(() => ({
  listStockPools: vi.fn(), saveStockPool: vi.fn(), deleteStockPool: vi.fn(),
  listPoolItems: vi.fn(), addTickers: vi.fn(), removeTickers: vi.fn(),
}))
const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
const box = vi.hoisted(() => ({ confirm: vi.fn() }))

vi.mock('@/api/modules/quant', () => quantApi)
vi.mock('@/api/modules/quant-sentiment', () => sentimentApi)
vi.mock('@/api/modules/quant-stock-pool', () => poolApi)
vi.mock('element-plus', async (orig) => ({ ...(await orig() as object), ElMessage: message, ElMessageBox: box }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('@/views/quant/stock-pool/components/StockPoolOverview.vue', () => ({ default: { template: '<div class="overview-stub" />' } }))

import ResearchPage from '../research/index.vue'
import SentimentPage from '../sentiment/index.vue'
import StockPoolPage from '../stock-pool/index.vue'

const tableRows = ref<unknown[]>([])

const DataTableStub = {
  name: 'DataTable',
  props: ['data', 'loading'],
  emits: ['row-click', 'refresh', 'selection-change'],
  watch: { data: { immediate: true, handler(v: unknown[]) { if (Array.isArray(v) && v.length) tableRows.value = v } } },
  template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
}
const stubs = {
  TitleArea: { props: ['title'], template: '<header>{{ title }}</header>' },
  PageHeader: { props: ['title'], template: '<header>{{ title }}<slot name="actions" /></header>' },
  PageCard: { props: ['title', 'description'], template: '<section class="card-stub">{{ title }}<slot name="actions" /><slot /></section>' },
  FilterBar: { template: '<div><slot /></div>' },
  DataTable: DataTableStub,
  'el-table-column': {
    setup() { return { tableRows } },
    template: '<div class="col-stub"><template v-if="tableRows.length"><slot :row="tableRows[0]" /></template></div>',
  },
  'el-table': { props: ['data'], template: '<div class="el-table-stub" :data-count="(data || []).length"><slot /></div>' },
  TablePrefsControl: true,
  NumberCell: { props: ['value'], template: '<span>{{ value }}</span>' },
  TickerCell: true,
  StatusTag: true,
  StatCard: { props: ['label', 'value'], template: '<span class="stat-stub">{{ label }}={{ value }}</span>' },
  PaginationBar: true,
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\', $event)"><slot /></button>' },
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': { template: '<div><slot /></div>' },
  'el-card': { template: '<section class="card-stub"><slot name="header" /><slot /></section>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /><slot name="footer" /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-input': true,
  'el-input-number': true,
  'el-date-picker': true,
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio-button': { template: '<span><slot /></span>' },
  'el-radio': { template: '<span><slot /></span>' },
  'el-select': true,
  'el-option': true,
  'el-row': { template: '<div><slot /></div>' },
  'el-col': { template: '<div><slot /></div>' },
  'el-tag': { template: '<span><slot /></span>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { plugins: [createPinia()], stubs, directives: { loading: {} } } })

describe('B3-9 研究/股票池/情绪页错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    tableRows.value = []
  })

  it('研究分析：三个页签加载失败分别展示错误块并可重试', async () => {
    quantApi.getEvalRanking.mockRejectedValueOnce(new Error('rank 500')).mockResolvedValueOnce({ data: { data: [{ strategyId: 1, totalScore: 90 }] } })
    quantApi.getBacktestList.mockRejectedValueOnce(new Error('bt 500')).mockResolvedValueOnce({ data: { data: [{ taskId: 1 }] } })
    quantApi.getCompareList.mockRejectedValueOnce(new Error('cmp 500')).mockResolvedValueOnce({ data: { data: [{ compareId: 1 }] } })
    const w = mountPage(ResearchPage)
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(3)
    expect(w.text()).toContain('研究排行榜加载失败：rank 500')
    expect(w.text()).toContain('近期回测加载失败：bt 500')
    expect(w.text()).toContain('策略对比任务加载失败：cmp 500')
    for (const b of w.findAll('.state-stub .btn-stub')) await b.trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.findAll('.el-table-stub[data-count="1"]')).toHaveLength(3)
    w.unmount()
  })

  it('市场情绪日报：龙虎榜失败展示错误块并可重试', async () => {
    sentimentApi.sentimentOverview.mockResolvedValue({ data: { data: { upCount: 10 } } })
    sentimentApi.sentimentThemes.mockResolvedValue({ data: { data: [] } })
    sentimentApi.sentimentIndustries.mockResolvedValue({ data: { data: [] } })
    sentimentApi.sentimentLhb.mockRejectedValueOnce(new Error('lhb 500')).mockResolvedValueOnce({ data: { data: { list: [{ thscode: '600519.SH' }], total: 1 } } })
    const w = mountPage(SentimentPage)
    await flushPromises()
    expect(w.text()).toContain('龙虎榜加载失败：lhb 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.find('.table-stub[data-count="1"]').exists()).toBe(true)
    w.unmount()
  })

  it('股票池管理：列表与明细加载失败可重试，删除失败显式提示且取消不报错', async () => {
    poolApi.listStockPools
      .mockRejectedValueOnce(new Error('pools 500'))
      .mockResolvedValueOnce({ data: { data: [{ poolId: 1, poolName: '核心池', poolType: 'CORE' }] } })
      .mockResolvedValue({ data: { data: [{ poolId: 1, poolName: '核心池', poolType: 'CORE' }] } })
    poolApi.listPoolItems.mockRejectedValueOnce(new Error('items 500')).mockResolvedValueOnce({ data: { data: [{ thscode: '600519.SH' }] } })
    const w = mountPage(StockPoolPage)
    await flushPromises()
    expect(w.text()).toContain('股票池加载失败：pools 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    // 选中后加载明细失败
    const selectRows = w.findComponent(DataTableStub)
    await selectRows.vm.$emit('row-click', { poolId: 1, poolName: '核心池', poolType: 'CORE' })
    await flushPromises()
    expect(w.text()).toContain('标的明细加载失败：items 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    message.error.mockClear()
    // 取消删除不调用接口不提示
    box.confirm.mockRejectedValueOnce('cancel')
    const delBtn = w.findAll('.btn-stub').find((b) => b.text() === '删除')!
    await delBtn.trigger('click')
    await flushPromises()
    expect(poolApi.deleteStockPool).not.toHaveBeenCalled()
    expect(message.error).not.toHaveBeenCalled()
    // 业务删除失败提示
    box.confirm.mockResolvedValueOnce('ok')
    poolApi.deleteStockPool.mockRejectedValueOnce(new Error('delete 500'))
    await delBtn.trigger('click')
    await flushPromises()
    expect(message.error).toHaveBeenCalledWith('删除失败：delete 500')
    w.unmount()
  })
})