/**
 * 自测域三页三态（B3-9）：加载失败展示可重试错误块，报告详情失败可重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  autoTestTaskPage: vi.fn(),
  addAutoTestTask: vi.fn(),
  updateAutoTestTask: vi.fn(),
  deleteAutoTestTask: vi.fn(),
  toggleAutoTestStatus: vi.fn(),
  createAutoTestRun: vi.fn(),
  autoTestRunPage: vi.fn(),
  getAutoTestReportByRun: vi.fn(),
  listAutoTestFixRecords: vi.fn(),
}))
vi.mock('@/api/modules/test', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import AutoTestPage from '../auto/index.vue'
import TestCasePage from '../case/index.vue'
import TestReportPage from '../report/index.vue'
import TestSessionPage from '../session/index.vue'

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
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-skeleton': true,
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('自测域三页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('自动化自测：任务列表失败展示错误块，重试后恢复', async () => {
    api.autoTestTaskPage
      .mockRejectedValueOnce(new Error('auto test 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ taskId: 1, taskName: 'KPI 自检', triggerType: 'MANUAL', status: 1 }], total: 1 } } })
    api.autoTestRunPage.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    const w = mountPage(AutoTestPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('自测任务加载失败：auto test 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('测试用例：加载失败展示错误块，重试后恢复', async () => {
    api.autoTestTaskPage
      .mockRejectedValueOnce(new Error('case api down'))
      .mockResolvedValueOnce({ data: { data: { records: [{ taskId: 2, taskName: '回测自检', triggerType: 'CRON', status: 1 }], total: 1 } } })
    const w = mountPage(TestCasePage)
    await flushPromises()
    expect(w.text()).toContain('测试用例加载失败：case api down')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('测试报告：列表加载失败展示错误块，重试后恢复', async () => {
    api.autoTestRunPage
      .mockRejectedValueOnce(new Error('report run 503'))
      .mockResolvedValueOnce({ data: { data: { records: [{ runId: 9, taskId: 2, status: 'SUCCESS' }], total: 1 } } })
    const w = mountPage(TestReportPage)
    await flushPromises()
    expect(w.text()).toContain('测试报告加载失败：report run 503')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('测试运行：列表加载失败不再抛未处理异常，显式提示并可重试', async () => {
    api.autoTestRunPage
      .mockRejectedValueOnce(new Error('run 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ runId: 9, taskId: 2, status: 'SUCCESS' }], total: 1 } } })
    const w = mountPage(TestSessionPage)
    await flushPromises()
    expect(w.text()).toContain('测试运行记录加载失败：run 500')
    expect(w.find('.table-stub').exists()).toBe(false)
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('测试运行记录加载失败')
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })
})