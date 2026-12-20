/**
 * 量化执行页三态（B3-9 续）：量化执行计划、实盘测试（倍速回放）
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const toolsApi = vi.hoisted(() => ({
  startRealtimeTest: vi.fn(), stopRealtimeTest: vi.fn(), listRealtimeSessions: vi.fn(),
  realtimeSignals: vi.fn(), realtimeTrace: vi.fn(),
}))
const schedulerApi = vi.hoisted(() => ({
  getJobPage: vi.fn(), getInstancePage: vi.fn(), changeJobStatus: vi.fn(), triggerJob: vi.fn(), deleteJob: vi.fn(),
}))
const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))

vi.mock('@/api/modules/quant-tools', () => toolsApi)
vi.mock('@/api/modules/scheduler', () => schedulerApi)
vi.mock('element-plus', async (orig) => ({ ...(await orig() as object), ElMessage: message, ElMessageBox: { confirm: vi.fn() } }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('@/components/business/StrategySelect.vue', () => ({ default: { template: '<div class="strategy-select-stub" />' } }))

import RealtimeTestPage from '../realtime-test/index.vue'
import JobPage from '../job/index.vue'

const tableRows = ref<unknown[]>([])

const stubs = {
  PageHeader: { props: ['title'], template: '<header>{{ title }}<slot name="actions" /></header>' },
  PageCard: { template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  DataTable: {
    props: ['data', 'loading'],
    watch: { data: { immediate: true, handler(v: unknown[]) { tableRows.value = v || [] } } },
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  'el-table-column': {
    setup() { return { tableRows } },
    template: '<div class="col-stub"><template v-if="tableRows.length"><slot :row="tableRows[0]" /></template></div>',
  },
  StatusTag: true,
  NumberCell: true,
  FilterBar: { template: '<div><slot /></div>' },
  PaginationBar: true,
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': { template: '<div><slot /></div>' },
  'el-input': true,
  'el-input-number': true,
  'el-date-picker': true,
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-row': { template: '<div><slot /></div>' },
  'el-col': { template: '<div><slot /></div>' },
  'el-empty': true,
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('B3-9 量化执行页错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('量化执行计划：列表加载失败展示错误块，重试后恢复', async () => {
    schedulerApi.getJobPage.mockRejectedValueOnce(new Error('job 500')).mockResolvedValueOnce({
      data: { code: 200, data: { records: [{ jobId: 1, jobName: '日报', status: '0' }], total: 1 } },
    })
    const w = mountPage(JobPage)
    await flushPromises()
    expect(w.text()).toContain('执行计划加载失败：job 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.find('.table-stub[data-count="1"]').exists()).toBe(true)
    w.unmount()
  })

  it('实盘测试：会话/信号/追踪加载失败均展示错误块并可重试', async () => {
    toolsApi.listRealtimeSessions
      .mockRejectedValueOnce(new Error('sessions 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: [{ testId: 'T-1', strategyId: 1, status: 'RUNNING', createdAt: '2026-12-19' }] } })
    toolsApi.realtimeSignals.mockRejectedValueOnce(new Error('signals 500')).mockResolvedValueOnce({ data: { code: 200, data: [{ ts: '1' }] } })
    toolsApi.realtimeTrace.mockRejectedValueOnce(new Error('trace 500')).mockResolvedValueOnce({ data: { code: 200, data: [{ span: 's1' }] } })
    const w = mountPage(RealtimeTestPage)
    await flushPromises()
    expect(w.text()).toContain('回放会话加载失败：sessions 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    const viewBtn = w.findAll('.btn-stub').find((b) => b.text().includes('查看'))!
    await viewBtn.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('信号明细加载失败：signals 500')
    expect(w.text()).toContain('全链路追踪加载失败：trace 500')
    for (const b of w.findAll('.state-stub .btn-stub')) await b.trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    w.unmount()
  })
})