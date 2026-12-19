/**
 * 策略管理页：列表加载、状态标签收口、详情抽屉打开、发布流程。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const api = vi.hoisted(() => ({
  getStrategyList: vi.fn(),
  getStrategy: vi.fn(),
  deleteStrategy: vi.fn(),
  publishStrategy: vi.fn(),
  deprecateStrategy: vi.fn(),
  getBacktestList: vi.fn(),
}))
vi.mock('@/api/modules/quant', () => api)

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
const confirm = vi.hoisted(() => vi.fn())
vi.mock('element-plus', () => ({ ElMessage: message, ElMessageBox: { confirm } }))

const push = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))

import StrategyPage from '../index.vue'

const row = {
  strategyId: 7,
  strategyName: '双均线',
  strategyCode: 'MA2',
  strategyType: 'TREND',
  strategySource: 'def run(): pass',
  status: 'DRAFT',
  currentVersion: '3',
  createTime: '2026-12-18 10:00',
}

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub">{{ title }}<slot name="actions" /></header>' },
  SearchArea: { props: ['model'], template: '<div class="search-stub"><slot /></div>' },
  DataTable: {
    props: ['data', 'loading', 'density'],
    template: '<div class="table-stub" :data-count="(data || []).length" :data-density="density"><slot name="toolbar" /><slot /></div>',
  },
  PaginationBar: { props: ['total'], template: '<div class="pagination-stub" />' },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub" :data-status="status">{{ status }}</span>' },
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub" />' },
  StrategyPerfChart: { props: ['strategyId', 'backtests'], template: '<div class="perf-stub" />' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}</div>' },
  'el-drawer': { props: ['modelValue', 'title'], template: '<div class="drawer-stub"><slot /><slot name="footer" /></div>' },
  'el-tabs': { template: '<div class="tabs-stub"><slot /></div>' },
  'el-tab-pane': { props: ['label'], template: '<div class="tab-pane-stub"><slot /></div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': { props: ['label', 'value'], template: '<span class="option-stub" />' },
  'el-input': { template: '<input class="input-stub" />' },
  'el-input-number': { template: '<input class="number-stub" />' },
  'el-radio-group': { template: '<div class="radio-stub"><slot /></div>' },
  'el-radio': { props: ['value'], template: '<label class="radio-stub" />' },
  'el-tag': { template: '<span class="el-tag-stub"><slot /></span>' },
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
  'el-table': { template: '<div class="el-table-stub"><slot /></div>' },
  'el-table-column': {
    props: ['prop', 'label'],
    data: () => ({ row }),
    template: '<div class="col-stub"><slot :row="row" /></div>',
  },
  'el-button': { props: ['type', 'loading'], emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
}

function page() {
  return mount(StrategyPage, { global: { stubs, directives: { loading: {}, permission: {} } } })
}

describe('策略管理页', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.getStrategyList.mockReset().mockResolvedValue({ data: { data: { records: [row], total: 1 } } })
    api.getStrategy.mockReset().mockResolvedValue({ data: { data: row } })
    api.publishStrategy.mockReset().mockResolvedValue({ data: { data: true } })
    api.deprecateStrategy.mockReset().mockResolvedValue({ data: { data: true } })
    api.deleteStrategy.mockReset().mockResolvedValue({ data: { data: true } })
    api.getBacktestList.mockReset().mockResolvedValue({ data: { data: { records: [] } } })
    message.warning.mockReset(); message.success.mockReset(); message.error.mockReset()
    confirm.mockReset().mockResolvedValue(true)
    push.mockReset()
  })

  it('挂载加载策略列表', async () => {
    const w = page()
    await flushPromises()
    expect(api.getStrategyList).toHaveBeenCalled()
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('状态列收口到 StatusTag，传入原始状态码', async () => {
    const w = page()
    await flushPromises()
    const tag = w.findAll('.tag-stub').find((t) => t.attributes('data-status') === 'DRAFT')
    expect(tag).toBeTruthy()
    w.unmount()
  })

  it('点详情拉取策略与最近回测记录并打开抽屉，不再展示无效调度操作', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('详情'))!.trigger('click')
    await flushPromises()
    expect(api.getStrategy).toHaveBeenCalledWith(7)
    expect(api.getBacktestList).toHaveBeenCalled()
    expect(w.find('.drawer-stub').exists()).toBe(true)
    expect(w.find('.schedule-unavailable').text()).toContain('暂未接入后端任务执行器')
    expect(w.findAll('.btn-stub').some((b) => b.text().includes('保存调度'))).toBe(false)
    w.unmount()
  })

  it('渲染表格偏好控件，默认舒适密度', async () => {
    const w = page()
    await flushPromises()
    expect(w.find('.table-prefs').exists()).toBe(true)
    expect(w.find('.table-stub').attributes('data-density')).toBe('comfortable')
    w.unmount()
  })

  it('草稿策略确认后发布并刷新列表', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('发布'))!.trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(api.publishStrategy).toHaveBeenCalledWith(7)
    expect(message.success).toHaveBeenCalled()
    w.unmount()
  })
})
