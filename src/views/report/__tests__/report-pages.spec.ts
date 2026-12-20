/**
 * 报表域四页三态（B3-9）：加载失败展示可重试错误块并清空空表。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  listDatasets: vi.fn(),
  addDataset: vi.fn(),
  editDataset: vi.fn(),
  deleteDataset: vi.fn(),
  trialDataset: vi.fn(),
  listDatasources: vi.fn(),
  addDatasource: vi.fn(),
  editDatasource: vi.fn(),
  deleteDatasource: vi.fn(),
  testDatasource: vi.fn(),
  pageDatasources: vi.fn(),
  addDs: vi.fn(),
  editDs: vi.fn(),
  deleteDs: vi.fn(),
  testDs: vi.fn(),
  listReports: vi.fn(),
  addReport: vi.fn(),
  editReport: vi.fn(),
  deleteReport: vi.fn(),
  changeReportStatus: vi.fn(),
}))
vi.mock('@/api/modules/report', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import DatasetPage from '../dataset/index.vue'
import LegacyDatasourcePage from '../datasource/index.vue'
import DsPage from '../ds/index.vue'
import ReportListPage from '../list/index.vue'

const stubs = {
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageHeader: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageCard: { template: '<section class="el-card-stub"><slot name="header" /><slot name="actions" /><slot /></section>' },
  FilterBar: { template: '<div class="filter-stub"><slot /></div>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  PaginationBar: true,
  'pagination-bar': true,
  StatusTag: true,
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  'el-card': { template: '<section class="el-card-stub"><slot name="header" /><slot /></section>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input-number': true,
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('报表域四页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('报表数据集：加载失败展示错误块，重试后恢复', async () => {
    api.listDatasets
      .mockRejectedValueOnce(new Error('dataset list 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ datasetId: 1, code: 'DS_SALES', name: '销售数据集', type: 'SQL' }], total: 1 } } })
    const w = mountPage(DatasetPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('数据集加载失败：dataset list 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('报表数据源（旧）：加载失败展示错误块，重试后恢复', async () => {
    api.listDatasources
      .mockRejectedValueOnce(new Error('legacy ds down'))
      .mockResolvedValueOnce({ data: { data: { records: [{ datasourceId: 1, name: '旧报表库', type: 'MYSQL' }], total: 1 } } })
    const w = mountPage(LegacyDatasourcePage)
    await flushPromises()
    expect(w.text()).toContain('报表数据源加载失败：legacy ds down')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('报表数据源：列表加载失败展示错误块，重试后恢复', async () => {
    api.pageDatasources
      .mockRejectedValueOnce(new Error('ds timeout'))
      .mockResolvedValueOnce({ data: { data: { records: [{ datasourceId: 2, name: '报表库', type: 'MYSQL' }], total: 1 } } })
    const w = mountPage(DsPage)
    await flushPromises()
    expect(w.text()).toContain('数据源列表加载失败：ds timeout')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('报表管理：列表加载失败展示错误块，重试后恢复', async () => {
    api.listReports
      .mockRejectedValueOnce(new Error('report list 503'))
      .mockResolvedValueOnce({ data: { data: { records: [{ reportId: 3, code: 'RPT_SALES', name: '销售日报', status: '1' }], total: 1 } } })
    const w = mountPage(ReportListPage)
    await flushPromises()
    expect(w.text()).toContain('报表列表加载失败：report list 503')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })
})