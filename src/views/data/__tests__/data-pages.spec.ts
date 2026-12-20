/**
 * 数据域后台页三态（B3-9）：加载失败必须显式展示可重试错误块，
 * 不再抛出未处理异常或让空表伪装成“没有数据”。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  qualityRulePage: vi.fn(),
  qualityReportPage: vi.fn(),
  createQualityRule: vi.fn(),
  updateQualityRule: vi.fn(),
  deleteQualityRule: vi.fn(),
  checkQualityRule: vi.fn(),
  syncTaskPage: vi.fn(),
  syncExecute: vi.fn(),
  syncStatus: vi.fn(),
  permissionPage: vi.fn(),
  createPermission: vi.fn(),
  updatePermission: vi.fn(),
  deletePermission: vi.fn(),
  dataSourcePage: vi.fn(),
  createDataSource: vi.fn(),
  updateDataSource: vi.fn(),
  deleteDataSource: vi.fn(),
  testDataSourceByCode: vi.fn(),
  transitionDataSource: vi.fn(),
  batchHealthCheck: vi.fn(),
  previewSchema: vi.fn(),
  previewSample: vi.fn(),
  previewSql: vi.fn(),
  previewKline: vi.fn(),
  previewExport: vi.fn(),
  lineageParse: vi.fn(),
  lineageGraph: vi.fn(),
  dataAuditPage: vi.fn(),
}))
vi.mock('@/api/modules/data', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import QualityPage from '../quality/index.vue'
import SyncPage from '../sync/index.vue'
import PermissionPage from '../permission/index.vue'
import SourcePage from '../source/index.vue'
import PreviewPage from '../preview/index.vue'
import LineagePage from '../lineage/index.vue'
import AuditPage from '../audit/index.vue'
import McpPage from '../mcp/index.vue'

const stubs = {
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  PaginationBar: true,
  'pagination-bar': true,
  ResultTable: true,
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  'el-card': { template: '<section class="el-card-stub"><slot name="header" /><slot /></section>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-tabs': { template: '<div class="tabs-stub"><slot /></div>' },
  'el-tab-pane': { template: '<div class="pane-stub"><slot /></div>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="el-input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-select': true,
  'el-option': true,
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-switch': true,
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
  'el-table': { template: '<div><slot /></div>' },
  'el-input-number': true,
  'el-date-picker': true,
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('数据域后台页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('数据质量：规则与报告读取失败展示错误块并清空数据，重试后恢复', async () => {
    api.qualityRulePage
      .mockRejectedValueOnce(new Error('rule db down'))
      .mockResolvedValueOnce({ data: { data: { records: [{ ruleId: 1, ruleCode: 'R1', ruleName: '非空检查' }], total: 1 } } })
    api.qualityReportPage
      .mockRejectedValueOnce(new Error('report db down'))
      .mockResolvedValueOnce({ data: { data: { records: [{ reportId: 9, ruleId: 1, passRate: 1 }], total: 1 } } })
    const w = mountPage(QualityPage)
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(2)
    expect(w.text()).toContain('质量规则加载失败：rule db down')
    expect(w.text()).toContain('执行报告加载失败：report db down')

    await w.findAll('.state-stub .btn-stub')[0].trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('质量规则加载失败')
    expect(w.find('.pane-stub .table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('数据同步：任务与状态失败分别展示错误块，重试恢复任务列表', async () => {
    api.syncTaskPage
      .mockRejectedValueOnce(new Error('sync api 503'))
      .mockResolvedValueOnce({ data: { data: { records: [{ sourceCode: 'market_db', sourceName: '行情库' }], total: 1 } } })
    api.syncStatus.mockResolvedValue({ data: { data: [{ sourceCode: 'market_db', healthStatus: 'UP' }] } })
    const w = mountPage(SyncPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('同步任务加载失败：sync api 503')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('数据源权限：加载失败展示错误块，重试成功后恢复列表', async () => {
    api.permissionPage
      .mockRejectedValueOnce(new Error('permission forbidden'))
      .mockResolvedValueOnce({ data: { data: { records: [{ permissionId: 1, tenantId: 't1', roleId: 2, sourceId: 3, accessMode: 'READ' }], total: 1 } } })
    const w = mountPage(PermissionPage)
    await flushPromises()
    expect(w.text()).toContain('数据源权限加载失败：permission forbidden')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('数据源管理：加载失败展示错误块，重试成功后恢复数据源', async () => {
    api.dataSourcePage
      .mockRejectedValueOnce(new Error('source gateway timeout'))
      .mockResolvedValueOnce({ data: { data: { records: [{ sourceCode: 'market_db', sourceName: '行情库' }], total: 1 } } })
    const w = mountPage(SourcePage)
    await flushPromises()
    expect(w.text()).toContain('数据源列表加载失败：source gateway timeout')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('数据预览：数据源列表失败展示错误块，重试成功后恢复选择区', async () => {
    api.dataSourcePage
      .mockRejectedValueOnce(new Error('preview source down'))
      .mockResolvedValueOnce({ data: { data: { records: [{ sourceCode: 'market_db', sourceName: '行情库' }] } } })
    const w = mountPage(PreviewPage)
    await flushPromises()
    expect(w.text()).toContain('数据源加载失败：preview source down')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('请先选择数据源')
    w.unmount()
  })

  it('数据血缘：解析失败展示错误块，重试成功后渲染图谱', async () => {
    api.lineageParse
      .mockRejectedValueOnce(new Error('lineage parse failed'))
      .mockResolvedValueOnce({ data: { data: 2 } })
    api.lineageGraph.mockResolvedValue({
      data: { data: { nodes: [{ id: 'n1', label: '表A', type: 'TABLE' }], edges: [] } },
    })
    const w = mountPage(LineagePage)
    const input = w.find('input')
    await input.setValue('market_db')
    const buttons = w.findAll('.btn-stub')
    await buttons[0].trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').text()).toContain('血缘加载失败：lineage parse failed')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.graph-svg').exists()).toBe(true)
    w.unmount()
  })

  it('数据审计：加载失败不再抛未处理异常，显式提示并可重试', async () => {
    api.dataAuditPage
      .mockRejectedValueOnce(new Error('audit 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ auditId: 1, operator: 'admin', operationType: 'QUERY' }], total: 1 } } })
    const w = mountPage(AuditPage)
    await flushPromises()
    expect(w.text()).toContain('数据审计加载失败：audit 500')
    expect(w.find('.table-stub').exists()).toBe(false)
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('数据审计加载失败')
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('MCP 数据源：加载失败不再抛未处理异常，显式提示并可重试', async () => {
    api.dataSourcePage
      .mockRejectedValueOnce(new Error('mcp 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ sourceCode: 'mcp1', sourceName: 'MCP 行情' }], total: 1 } } })
    const w = mountPage(McpPage)
    await flushPromises()
    expect(w.text()).toContain('MCP 数据源加载失败：mcp 500')
    expect(w.find('.table-stub').exists()).toBe(false)
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('MCP 数据源加载失败')
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })
})