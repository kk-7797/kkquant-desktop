/**
 * 调度域四页三态（B3-9）：加载失败展示可重试错误块，动作失败不再静默。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getTaskDefinitionPage: vi.fn(),
  addTaskDefinition: vi.fn(),
  updateTaskDefinition: vi.fn(),
  deleteTaskDefinition: vi.fn(),
  getInstancePage: vi.fn(),
  getInstanceById: vi.fn(),
  getJobPage: vi.fn(),
  addJob: vi.fn(),
  updateJob: vi.fn(),
  deleteJob: vi.fn(),
  changeJobStatus: vi.fn(),
  triggerJob: vi.fn(),
  getSqlQueryPage: vi.fn(),
  addSqlQuery: vi.fn(),
  updateSqlQuery: vi.fn(),
  deleteSqlQuery: vi.fn(),
  toggleSqlQueryEnabled: vi.fn(),
  getTaskFlowPage: vi.fn(),
  getTaskFlowInstancePage: vi.fn(),
  getTaskFlowInstanceDetail: vi.fn(),
  addTaskFlow: vi.fn(),
  updateTaskFlow: vi.fn(),
  deleteTaskFlow: vi.fn(),
  publishTaskFlow: vi.fn(),
  offlineTaskFlow: vi.fn(),
  changeTaskFlowEnabled: vi.fn(),
  triggerTaskFlow: vi.fn(),
  getTaskFlowDisplay: vi.fn(),
}))
vi.mock('@/api/modules/scheduler', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import TaskDefinitionPage from '../task/index.vue'
import ExecutionPage from '../execution/index.vue'
import BatchTaskPage from '../batch-task/index.vue'
import SqlQueryPage from '../sql-query/index.vue'
import FlowDesignerPage from '../flow-designer/index.vue'
import SchedulePage from '../schedule/index.vue'
import ClearingMonitorPage from '../clearing-monitor/index.vue'

const stubs = {
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  PaginationBar: true,
  'pagination-bar': true,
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
  'el-input': { props: ['modelValue'], template: '<input />' },
  'el-select': true,
  'el-option': true,
  'el-date-picker': true,
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input-number': true,
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio': { template: '<span><slot /></span>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('调度域四页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('任务定义：加载失败展示错误块，重试后恢复', async () => {
    api.getTaskDefinitionPage
      .mockRejectedValueOnce(new Error('task def 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ taskId: 1, taskName: '日终批处理', taskType: 'JAVA', status: 'ENABLED' }], total: 1 } } })
    const w = mountPage(TaskDefinitionPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('任务定义加载失败：task def 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('执行日志：加载失败展示错误块，重试后恢复', async () => {
    api.getInstancePage
      .mockRejectedValueOnce(new Error('instance api down'))
      .mockResolvedValueOnce({ data: { data: { records: [{ instanceId: 11, jobName: '收盘同步', status: 'SUCCESS' }], total: 1 } } })
    const w = mountPage(ExecutionPage)
    await flushPromises()
    expect(w.text()).toContain('执行日志加载失败：instance api down')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('定时任务：任务列表失败展示错误块，重试后恢复', async () => {
    api.getJobPage
      .mockRejectedValueOnce(new Error('job page timeout'))
      .mockResolvedValueOnce({ data: { data: { records: [{ jobId: 1, jobName: '定时选股', status: 0, jobType: 'JAVA' }], total: 1 } } })
    api.getInstancePage.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    const w = mountPage(BatchTaskPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('定时任务加载失败：job page timeout')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('SQL 查询：加载失败展示错误块，重试后恢复', async () => {
    api.getSqlQueryPage
      .mockRejectedValueOnce(new Error('sql query 503'))
      .mockResolvedValueOnce({ data: { data: { records: [{ queryId: 1, queryName: '持仓汇总', sqlText: 'select 1', enabled: 1 }], total: 1 } } })
    const w = mountPage(SqlQueryPage)
    await flushPromises()
    expect(w.text()).toContain('查询模板加载失败：sql query 503')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('任务流设计：流程列表失败展示错误块，重试后恢复', async () => {
    api.getTaskFlowPage
      .mockRejectedValueOnce(new Error('flow api 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ flowId: 1, flowName: '日终流程', flowCode: 'EOD', status: 1, isEnabled: 1 }], total: 1 } } })
    api.getTaskFlowInstancePage.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    const w = mountPage(FlowDesignerPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('任务流加载失败：flow api 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('调度概览：加载失败不再抛未处理异常且不显示误导性零统计，重试后恢复', async () => {
    api.getJobPage
      .mockRejectedValueOnce(new Error('job 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ jobId: 1, jobName: '日终对账', status: 0 }], total: 1 } } })
    const w = mountPage(SchedulePage)
    await flushPromises()
    expect(w.text()).toContain('调度概览加载失败：job 500')
    expect(w.find('.stats').exists()).toBe(false)
    expect(w.find('.table-stub').exists()).toBe(false)
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('调度概览加载失败')
    expect(w.find('.stats').exists()).toBe(true)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('清算流程监控：加载失败不伪装成“暂无记录”，显式提示并可重试', async () => {
    api.getTaskFlowDisplay
      .mockRejectedValueOnce(new Error('flow 500'))
      .mockResolvedValueOnce({ data: { data: [{ node: '日终清算', status: 'SUCCESS' }] } })
    const w = mountPage(ClearingMonitorPage)
    await flushPromises()
    expect(w.text()).toContain('清算流程监控加载失败：flow 500')
    expect(w.text()).not.toContain('暂无该业务日期的节点预展示记录')
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('清算流程监控加载失败')
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })
})