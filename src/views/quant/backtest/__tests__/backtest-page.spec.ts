/**
 * 回测任务页：列表 + 实时流状态 + 启动回测弹窗（审计表 6 第 3 条）。
 *
 * 这页依赖 SSE、vue-echarts 与托盘通知，挂载链路长；用例只锁入口语义：
 * 列表按默认分页拉取、刷新一定是"再拉一次"、启动回测必须先取策略下拉，
 * 以及流状态文案跟状态映射一致。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createPinia, setActivePinia } from 'pinia'

const api = vi.hoisted(() => ({
  getBacktestList: vi.fn(),
  getBacktest: vi.fn(),
  submitBacktest: vi.fn(),
  startBacktestSweep: vi.fn(),
  getBacktestSweep: vi.fn(),
  getBacktestSignals: vi.fn(),
  getBacktestEquity: vi.fn(),
  getStrategyList: vi.fn(),
  llmAssistedBacktest: vi.fn(),
}))
vi.mock('@/api/modules/quant', () => api)

// 表格偏好经 settings store 写云端设置；单测替身读写，避免未替身的真实请求传输失败被拦截器误判离线
vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const streamSubscribe = vi.hoisted(() => ({
  subscribeProgress: vi.fn(() => () => {}),
  subscribeSignal: vi.fn(() => () => {}),
  subscribeComplete: vi.fn(() => () => {}),
  subscribeLog: vi.fn(() => () => {}),
  connect: vi.fn(),
  disconnect: vi.fn(),
}))
vi.mock('@/composables/useQuantStream', () => ({
  useQuantStream: () => ({ status: ref('connected'), ...streamSubscribe }),
}))
vi.mock('@/composables/useTray', () => ({
  useTray: () => ({ sendNotification: vi.fn().mockResolvedValue(undefined) }),
}))
vi.mock('vue-router', () => ({
  useRoute: () => ({ query: {} }),
  useRouter: () => ({ push: vi.fn() }),
}))
vi.mock('vue-echarts', () => ({ default: { name: 'VChart', template: '<div class="chart-stub" />' } }))
vi.mock('@/config/echarts', () => ({}))
vi.mock('@/utils/backtestMetrics', () => ({ fromCloudBacktestMetrics: () => ({}) }))

const message = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import BacktestPage from '../index.vue'

const stubs = {
  BreadcrumbNav: { template: '<div class="crumb-stub" />' },
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}<slot name="extra" /></header>' },
  SearchArea: {
    props: ['model'],
    emits: ['search', 'reset'],
    template:
      '<form class="search-stub"><slot />' +
      '<button class="search-btn" @click="$emit(\'search\')">搜索</button>' +
      '<button class="reset-btn" @click="$emit(\'reset\')">重置</button></form>',
  },
  DataTable: {
    props: ['data', 'loading', 'density'],
    template: '<div class="table-stub" :data-count="(data || []).length" :data-density="density"><slot name="toolbar" /><slot /></div>',
  },
  BacktestCharts: {
    props: ['equityData'],
    template: '<div class="charts-stub" :data-points="(equityData || []).length" />',
  },
  BacktestAnalytics: { template: '<div class="analytics-stub" />' },
  BacktestSweepDrawer: { props: ['modelValue'], template: '<div v-if="modelValue" class="sweep-drawer-stub" />' },
  SignalTable: { props: ['rows'], template: '<div class="signal-stub" :data-count="(rows || []).length" />' },
  StateBlock: { props: ['type', 'title'], template: '<div class="state-stub">{{ title }}<slot /></div>' },
  PlaceholderText: { template: '<span class="placeholder-stub" />' },
  'el-card': { template: '<section class="card-stub"><slot /></section>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item">{{ label }}<slot /></div>' },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-select': { props: ['modelValue'], template: '<div class="select-stub"><slot /></div>' },
  'el-option': true,
  'el-table-column': {
    template:
      '<div class="col-stub"><slot :row="{ taskId: 12, strategyId: 4, status: \'DONE\', startDate: \'2026-02-01\', endDate: \'2026-07-31\', initialCapital: 1000000 }" /></div>',
  },
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-progress': true,
  'el-button': { template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-dialog': { props: ['modelValue', 'title'], template: '<div class="dialog-stub">{{ title }}<slot /><slot name="footer" /></div>' },
  'el-drawer': { props: ['modelValue', 'title'], template: '<div class="drawer-stub"><slot /></div>' },
  'el-tabs': { template: '<div class="tabs-stub"><slot /></div>' },
  'el-tab-pane': { props: ['name'], template: '<section class="pane-stub"><slot /></section>' },
  'el-empty': { props: ['description'], template: '<div class="empty-stub">{{ description }}</div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-date-picker': true,
  'el-input-number': true,
  'el-switch': true,
  'el-tooltip': { template: '<div class="tooltip-stub"><slot /></div>' },
  // 下面这些在页面里只做展示，桩掉即可；不桩会在输出里刷"未注册组件"噪声。
  PaginationBar: true,
  'el-table': { props: ['data'], template: '<div class="inner-table-stub" :data-count="(data || []).length"><slot /></div>' },
  'el-descriptions': { template: '<div class="desc-stub"><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div class="desc-item">{{ label }}<slot /></div>' },
  'el-radio-group': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<div class="radio-group"><slot /><button class="set-event" @click="$emit(\'update:modelValue\', \'event\')" /></div>',
  },
  'el-radio-button': { props: ['value'], template: '<label class="radio-stub"><slot /></label>' },
  'el-icon': { template: '<i class="icon-stub"><slot /></i>' },
}

function page() {
  return mount(BacktestPage, {
    global: { stubs, directives: { loading: {}, permission: {} } },
  })
}

const rows = [
  { taskId: 11, strategyId: 3, status: 'FAILED', startDate: '2026-01-01', endDate: '2026-06-30' },
  { taskId: 12, strategyId: 4, status: 'DONE', startDate: '2026-02-01', endDate: '2026-07-31' },
]

describe('回测任务页', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    api.getBacktestList.mockReset().mockResolvedValue({ data: { data: { records: rows, total: 2 } } })
    api.getBacktest.mockReset().mockResolvedValue({ data: { data: rows[1] } })
    api.submitBacktest.mockReset().mockResolvedValue({ data: { data: { taskId: 13 } } })
    api.getBacktestSignals.mockReset().mockResolvedValue({ data: { data: [] } })
    api.getBacktestEquity.mockReset().mockResolvedValue({ data: { data: [] } })
    api.getStrategyList.mockReset().mockResolvedValue({ data: { data: { records: [{ strategyId: 3, name: '均线' }] } } })
    api.llmAssistedBacktest.mockReset().mockResolvedValue({ data: { data: { success: false } } })
    streamSubscribe.subscribeProgress.mockClear()
    message.error.mockReset()
  })

  it('挂载即按默认分页拉取，实时流状态按映射显示', async () => {
    const wrapper = page()
    await flushPromises()

    expect(api.getBacktestList).toHaveBeenCalledTimes(1)
    const params = api.getBacktestList.mock.calls[0][0]
    expect(params.pageNum).toBe(1)
    expect(params.pageSize).toBeGreaterThan(0)
    expect(params.strategyId).toBeUndefined()
    expect(wrapper.find('.table-stub').attributes('data-count')).toBe('2')
    expect(wrapper.text()).toContain('实时流已连接')
    wrapper.unmount()
  })

  it('渲染表格偏好控件，默认舒适密度', async () => {
    const wrapper = page()
    await flushPromises()
    expect(wrapper.find('.table-prefs').exists()).toBe(true)
    expect(wrapper.find('.table-stub').attributes('data-density')).toBe('comfortable')
    wrapper.unmount()
  })

  it('点刷新会再拉一次列表而不是复用旧数据', async () => {
    const wrapper = page()
    await flushPromises()

    const refreshButtons = wrapper.findAll('.btn-stub').filter((b) => b.text() === '刷新')
    expect(refreshButtons.length).toBe(1)
    await refreshButtons[0].trigger('click')
    await flushPromises()

    expect(api.getBacktestList.mock.calls.length).toBeGreaterThanOrEqual(2)
    wrapper.unmount()
  })

  it('参数扫描入口先取策略下拉，再打开扫描抽屉', async () => {
    const wrapper = page()
    await flushPromises()

    await wrapper.findAll('.btn-stub').find((b) => b.text() === '参数扫描')!.trigger('click')
    await flushPromises()

    expect(api.getStrategyList).toHaveBeenCalled()
    expect(wrapper.find('.sweep-drawer-stub').exists()).toBe(true)
    wrapper.unmount()
  })

  it('启动回测先取策略下拉，再打开弹窗', async () => {
    const wrapper = page()
    await flushPromises()

    await wrapper.findAll('.btn-stub').find((b) => b.text() === '启动回测')!.trigger('click')
    await flushPromises()

    expect(api.getStrategyList).toHaveBeenCalledTimes(1)
    expect(api.getStrategyList.mock.calls[0][0]).toMatchObject({ pageNum: 1 })
    expect(wrapper.find('.drawer-stub').text()).toContain('启动回测')
    wrapper.unmount()
  })

  it('打开详情会解包网关响应并加载净值/信号，净值曲线带基准', async () => {
    api.getBacktestEquity.mockResolvedValue({
      data: {
        code: 0,
        data: [
          { date: '2026-01-02', equity: 1000000, nav: 1, benchmark: 1 },
          { date: '2026-06-30', equity: 1120000, nav: 1.12, benchmark: 1.05 },
        ],
      },
    })
    api.getBacktestSignals.mockResolvedValue({
      data: { code: 0, data: [{ date: '2026-03-01', symbol: 'SH600519', action: 'BUY', price: 10, quantity: 100, reason: '金叉' }] },
    })
    const wrapper = page()
    await flushPromises()

    await wrapper.findAll('.btn-stub').find((b) => b.text() === '详情')!.trigger('click')
    await flushPromises()

    expect(api.getBacktestEquity).toHaveBeenCalledWith(12)
    expect(api.getBacktestSignals).toHaveBeenCalledWith(12)
    expect(wrapper.find('.charts-stub').attributes('data-points')).toBe('2')
    expect(wrapper.find('.signal-stub').attributes('data-count')).toBe('1')
    wrapper.unmount()
  })

  it('策略下拉加载失败在启动弹窗显式提示并可重试', async () => {
    api.getStrategyList
      .mockRejectedValueOnce(new Error('策略接口 500'))
      .mockRejectedValueOnce(new Error('策略接口 500'))
    const wrapper = page()
    await flushPromises()
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '启动回测')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('策略列表加载失败：策略接口 500')
    await wrapper.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('策略列表加载失败')
    expect(api.getStrategyList.mock.calls.length).toBeGreaterThanOrEqual(3)
    wrapper.unmount()
  })

  it('详情回退与净值/信号失败均显式提示并可重试', async () => {
    api.getBacktest.mockRejectedValueOnce(new Error('detail 500'))
    api.getBacktestEquity.mockRejectedValueOnce(new Error('equity 500'))
    api.getBacktestSignals.mockRejectedValueOnce(new Error('signals 500'))
    const wrapper = page()
    await flushPromises()
    await wrapper.findAll('.btn-stub').find((b) => b.text() === '详情')!.trigger('click')
    await flushPromises()
    expect(wrapper.text()).toContain('回测详情最新数据加载失败，当前展示列表摘要：detail 500')
    expect(wrapper.text()).toContain('净值数据加载失败：equity 500')
    expect(wrapper.text()).toContain('信号数据加载失败：signals 500')
    for (const b of wrapper.findAll('.alert-stub .btn-stub')) await b.trigger('click')
    for (const b of wrapper.findAll('.state-stub .btn-stub')) await b.trigger('click')
    await flushPromises()
    expect(wrapper.text()).not.toContain('detail 500')
    expect(wrapper.text()).not.toContain('equity 500')
    expect(wrapper.text()).not.toContain('signals 500')
    wrapper.unmount()
  })

  it('列表接口失败只提示，不把页面打空', async () => {
    api.getBacktestList.mockRejectedValueOnce(new Error('网关 502'))
    const wrapper = page()
    await flushPromises()

    expect(message.error).toHaveBeenCalledWith('加载回测列表失败')
    expect(wrapper.find('.title-stub').exists()).toBe(true)
    wrapper.unmount()
  })
})
