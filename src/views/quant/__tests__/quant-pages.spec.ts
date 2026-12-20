/**
 * 量化研究页三态（B3-9）：考核评分、回测对比、AI 助手、用户引擎管理
 * 读取失败显式提示并可重试，动作失败不再静默吞掉。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'

const quantApi = vi.hoisted(() => ({ getEvalRanking: vi.fn(), getEvalTask: vi.fn(), reEval: vi.fn() }))
const toolsApi = vi.hoisted(() => ({
  listCompare: vi.fn(), submitCompare: vi.fn(), getCompare: vi.fn(), backtestHistory: vi.fn(),
  getEngineStatus: vi.fn(), startEngine: vi.fn(), stopEngine: vi.fn(), restartEngine: vi.fn(),
  engineMetrics: vi.fn(), engineInstances: vi.fn(), engineLogs: vi.fn(),
}))
const localApi = vi.hoisted(() => ({
  listLocalBacktestStrategies: vi.fn(), runLocalBacktest: vi.fn(), getLocalPaperSummary: vi.fn(),
}))
vi.mock('@/api/modules/quant', () => quantApi)
vi.mock('@/api/modules/quant-tools', () => toolsApi)
vi.mock('@/api/modules/ai', () => ({ chatAssistant: vi.fn() }))
vi.mock('@/api/modules/local', () => localApi)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import EvalPage from '../eval/index.vue'
import ComparePage from '../compare/index.vue'
import AiAssistantPage from '../ai-assistant/index.vue'
import EnginePage from '../engine/index.vue'

const stubs = {
  PageHeader: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageCard: { template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StatusTag: true,
  NumberCell: true,
  TablePrefsControl: true,
  ResultFields: true,
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  'el-card': { template: '<section><slot name="header" /><slot /></section>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': { template: '<div><slot /></div>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { plugins: [createPinia()], stubs, directives: { loading: {} } } })

describe('量化研究页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('考核评分：排行与任务失败分别展示错误块，重试后恢复', async () => {
    quantApi.getEvalRanking
      .mockRejectedValueOnce(new Error('ranking 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: { records: [{ strategyId: 1, totalScore: 88, grade: 'A' }] } } })
    quantApi.getEvalTask
      .mockRejectedValueOnce(new Error('tasks 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: { records: [{ taskId: 1, status: 'SUCCESS' }] } } })
    const w = mountPage(EvalPage)
    await flushPromises()
    const blocks = w.findAll('.state-stub')
    expect(blocks).toHaveLength(2)
    expect(w.text()).toContain('排行榜加载失败：ranking 500')
    expect(w.text()).toContain('考核任务加载失败：tasks 500')
    for (const b of blocks) await b.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.findAll('.table-stub[data-count="1"]')).toHaveLength(2)
    w.unmount()
  })

  it('回测对比：列表失败展示错误块，重试后恢复', async () => {
    toolsApi.listCompare
      .mockRejectedValueOnce(new Error('compare 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: [{ compareId: 1, compareName: '对比一', compareType: 'SAME_STRATEGY' }] } })
    const w = mountPage(ComparePage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('对比列表加载失败：compare 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('AI 助手：内置策略读取失败显式提示，重试后恢复选项', async () => {
    localApi.listLocalBacktestStrategies
      .mockRejectedValueOnce(new Error('engine down'))
      .mockResolvedValueOnce({ strategies: ['sma_cross', 'macd_cross'] })
    localApi.getLocalPaperSummary.mockResolvedValue({})
    const w = mountPage(AiAssistantPage)
    await flushPromises()
    expect(w.text()).toContain('内置策略列表读取失败：engine down')
    await w.find('.aa-retry').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('内置策略列表读取失败')
    expect(w.find('option[value="macd_cross"]').exists()).toBe(true)
    w.unmount()
  })

  it('用户引擎：状态失败展示错误块，重试后恢复；指标与实例失败也可见', async () => {
    toolsApi.getEngineStatus
      .mockRejectedValueOnce(new Error('engine 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: { state: 'RUNNING', isolationMode: 'PER_USER', grpcPort: 50051 } } })
    toolsApi.engineMetrics.mockRejectedValue(new Error('metrics 500'))
    toolsApi.engineInstances.mockRejectedValue(new Error('instances 500'))
    const w = mountPage(EnginePage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('引擎状态加载失败：engine 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).toContain('50051')
    expect(w.text()).toContain('资源指标加载失败：metrics 500')
    expect(w.text()).toContain('运行实例加载失败：instances 500')
    expect(w.findAll('.state-stub')).toHaveLength(2)
    w.unmount()
  })
})