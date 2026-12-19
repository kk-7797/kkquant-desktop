/**
 * 研报列表页：挂载拉取研报列表、渲染偏好控件（列显隐 / 密度 / 筛选快照）；
 * 不引用归档/详情接口冒充列表管理。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({
  listReports: vi.fn(),
  submitReport: vi.fn(),
}))
vi.mock('@/api/modules/quant-report', () => api)

const msg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: msg }))
vi.mock('element-plus', () => ({ ElMessageBox: { confirm: vi.fn() } }))

const push = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))

import ReportListPage from '../list.vue'

const ROW = { reportId: 11, title: '周度策略复盘', reportType: 'STRATEGY', status: 'DRAFT', currentVersionNo: 2, publishedAt: '2026-12-18 10:00' }

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  FilterBar: { props: ['model'], emits: ['search', 'reset'], template: '<div class="filter-stub"><slot /></div>' },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot /></section>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading', 'density'],
    emits: ['refresh'],
    template: '<div class="table-stub" :data-count="(data || []).length" :data-density="density"><slot name="toolbar" /><slot /></div>',
  },
  TablePrefsControl: {
    name: 'TablePrefsControl',
    props: ['columns', 'hidden', 'density'],
    template: '<div class="table-prefs" />',
  },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub"><slot /></span>' },
  'el-table-column': true,
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': true,
  'el-form-item': { template: '<div class="form-item"><slot /></div>' },
  'el-button': { template: '<button class="btn-stub"><slot /></button>' },
}

function pageBody() {
  return mount(ReportListPage, { global: { stubs, directives: { loading: {} } } })
}

describe('研报列表页', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.listReports.mockReset().mockResolvedValue({ data: { data: [ROW] } })
    api.submitReport.mockReset().mockResolvedValue({ data: { data: {} } })
    msg.success.mockReset()
    msg.error.mockReset()
    push.mockReset()
  })

  it('挂载拉取研报列表，渲染偏好控件与默认舒适密度', async () => {
    const wrapper = pageBody()
    await flushPromises()

    expect(api.listReports).toHaveBeenCalledWith({ status: undefined, pageNum: 1, pageSize: 20 })
    const table = wrapper.findComponent({ name: 'DataTable' })
    expect(table.props('data')).toHaveLength(1)
    expect(wrapper.find('.table-prefs').exists()).toBe(true)
    expect(table.props('density')).toBe('comfortable')
    wrapper.unmount()
  })
})
