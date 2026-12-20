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
  cloneStrategy: vi.fn(),
  getStrategyVersions: vi.fn(),
  getStrategyVersion: vi.fn(),
  getBacktestList: vi.fn(),
}))
vi.mock('@/api/modules/quant', () => api)

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
const confirm = vi.hoisted(() => vi.fn())
vi.mock('element-plus', () => ({ ElMessage: message, ElMessageBox: { confirm } }))

const push = vi.hoisted(() => vi.fn())
vi.mock('vue-router', () => ({ useRoute: () => ({ query: {} }), useRouter: () => ({ push }) }))

import StrategyPage from '../index.vue'

const row = {
  strategyId: 7,
  strategyName: '双均线',
  strategyCode: 'MA2',
  strategyType: 'TREND',
  strategySource: 'def run(): pass',
  status: 'DRAFT',
  currentVersion: '3',
  runningInstanceCount: 2,
  lastBacktestReturn: 0.1234,
  lastBacktestSharpe: 1.5,
  lastBacktestMaxDrawdown: 0.085,
  createTime: '2026-12-18 10:00',
}

const versionRow = {
  id: 11,
  strategyId: 7,
  versionNo: 2,
  action: 'EDIT',
  status: 'DRAFT',
  strategyName: '双均线',
  currentVersion: '3',
  changeSummary: '修改：策略源码',
  createTime: '2026-12-19 10:00:00',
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
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub">{{ title }}<slot /></div>' },
  StrategyPerfChart: { props: ['strategyId', 'backtests'], template: '<div class="perf-stub" />' },
  GridEnginePanel: { props: ['strategyId'], template: '<div class="grid-engine-stub" :data-strategy-id="strategyId" />' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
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
    api.cloneStrategy.mockReset().mockResolvedValue({ data: { data: 8 } })
    api.getStrategyVersions.mockReset().mockResolvedValue({ data: { data: [versionRow] } })
    api.getStrategyVersion.mockReset().mockResolvedValue({ data: { data: { ...versionRow, strategySource: 'def v2(): pass', paramsSchema: '{"n":1}' } } })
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
    expect(w.text()).toContain('2')
    expect(w.text()).toContain('12.34%')
    expect(w.text()).toContain('1.50')
    expect(w.text()).toContain('8.50%')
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
    expect(w.find('.grid-engine-stub').attributes('data-strategy-id')).toBe('7')
    expect(w.find('.schedule-unavailable').text()).toContain('暂未接入后端任务执行器')
    expect(w.findAll('.btn-stub').some((b) => b.text().includes('保存调度'))).toBe(false)
    w.unmount()
  })

  it('详情加载版本历史并查看历史快照源码', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('详情'))!.trigger('click')
    await flushPromises()
    expect(api.getStrategyVersions).toHaveBeenCalledWith(7)
    expect(w.find('.version-item').text()).toContain('v2')
    expect(w.find('.version-item').text()).toContain('编辑策略')
    expect(w.find('.version-item').text()).toContain('修改：策略源码')
    await w.findAll('.btn-stub').find((b) => b.text() === '查看快照')!.trigger('click')
    await flushPromises()
    expect(api.getStrategyVersion).toHaveBeenCalledWith(7, 11)
    expect(w.find('.version-snapshot').text()).toContain('def v2(): pass')
    w.unmount()
  })

  it('渲染表格偏好控件，默认舒适密度', async () => {
    const w = page()
    await flushPromises()
    expect(w.find('.table-prefs').exists()).toBe(true)
    expect(w.find('.table-stub').attributes('data-density')).toBe('comfortable')
    w.unmount()
  })

  it('详情可复制为草稿副本，确认后调用 clone 并刷新列表', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('详情'))!.trigger('click')
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text() === '复制策略')!.trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(api.cloneStrategy).toHaveBeenCalledWith(7)
    expect(message.success).toHaveBeenCalledWith('已复制为草稿策略 #8')
    expect(api.getStrategyList).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('详情回退、最近回测与版本历史失败均显式提示并可重试', async () => {
    api.getStrategy.mockRejectedValueOnce(new Error('detail500'))
    api.getStrategyVersions.mockRejectedValueOnce(new Error('ver500'))
    api.getBacktestList.mockRejectedValueOnce(new Error('bt500'))
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text().includes('详情'))!.trigger('click')
    await flushPromises()
    expect(w.text()).toContain('策略最新详情读取失败：detail500')
    expect(w.text()).toContain('最近回测记录加载失败：bt500')
    expect(w.text()).toContain('版本历史加载失败：ver500')
    for (const b of w.findAll('.state-stub .btn-stub')) await b.trigger('click')
    const detailRetry = w.findAll('.btn-stub').find((b) => b.text().includes('重试') && b.element.closest('.alert-stub'))
    if (detailRetry) await detailRetry.trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('detail500')
    expect(w.text()).not.toContain('bt500')
    expect(w.text()).not.toContain('ver500')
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

  it('发布/删除确认取消不调用接口且不抛未处理拒绝，失败时带原因提示', async () => {
    confirm.mockRejectedValueOnce('cancel').mockRejectedValueOnce('cancel')
    const w = page()
    await flushPromises()
    for (const label of ['发布', '删除']) {
      await w.findAll('.btn-stub').find((b) => b.text() === label)!.trigger('click')
      await flushPromises()
    }
    expect(api.publishStrategy).not.toHaveBeenCalled()
    expect(api.deleteStrategy).not.toHaveBeenCalled()
    confirm.mockResolvedValue(true)
    api.publishStrategy.mockRejectedValueOnce(new Error('p500'))
    await w.findAll('.btn-stub').find((b) => b.text() === '发布')!.trigger('click')
    await flushPromises()
    expect(message.error).toHaveBeenCalledWith('发布失败：p500')
    w.unmount()

    row.status = 'PUBLISHED'
    confirm.mockRejectedValueOnce('cancel')
    const w2 = page()
    await flushPromises()
    await w2.findAll('.btn-stub').find((b) => b.text() === '下线')!.trigger('click')
    await flushPromises()
    expect(api.deprecateStrategy).not.toHaveBeenCalled()
    w2.unmount()
    row.status = 'DRAFT'
  })
})
