import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  startBacktestSweep: vi.fn(),
  getBacktestSweep: vi.fn(),
}))
vi.mock('@/api/modules/quant', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import BacktestSweepDrawer from '../components/BacktestSweepDrawer.vue'

const stubs = {
  'el-drawer': { props: ['modelValue', 'title'], template: '<div class="drawer-stub"><h2>{{ title }}</h2><slot /></div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item">{{ label }}<slot /></div>' },
  'el-select': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<select class="select-stub" @change="$emit(\'update:modelValue\', Number($event.target.value))"><slot /></select>',
  },
  'el-option': { props: ['label', 'value'], template: '<option :value="value">{{ label }}</option>' },
  'el-input': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<textarea class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-input-number': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="num-stub" :value="modelValue" />',
  },
  'el-date-picker': {
    props: ['modelValue'],
    emits: ['update:modelValue'],
    template: '<input class="date-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-button': {
    props: ['loading', 'disabled'],
    template: '<button class="btn-stub" :disabled="disabled || !!loading" @click="$emit(\'click\')"><slot /></button>',
  },
  'el-progress': { props: ['percentage', 'status'], template: '<div class="progress-stub" :data-percentage="percentage" :data-status="status || \'\'" />' },
  'el-alert': { props: ['title', 'type'], template: '<div class="alert-stub">{{ title }}</div>' },
  'el-table': { props: ['data'], template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>' },
  'el-table-column': { template: '<div class="col-stub" />' },
  'el-radio-group': { template: '<div class="radio-group-stub"><slot /></div>' },
  'el-radio-button': { props: ['value'], template: '<span class="radio-btn-stub"><slot /></span>' },
}

const strategyOptions = [
  { strategyId: 3, strategyName: '双均线', paramsSchema: '{"fast":{"default":5},"slow":{"default":20}}' },
]

const doneResult = {
  jobId: 9,
  strategyId: 3,
  count: 4,
  grid: { fast: [5, 10], slow: [20, 30] },
  cells: [
    { params: { fast: 5, slow: 20 }, status: 'ok', reason: null, return_pct: 8.1, max_drawdown_pct: 3.2, sharpe_ratio: 1.2, win_rate: 55 },
    { params: { fast: 5, slow: 30 }, status: 'ok', reason: null, return_pct: 1.2, max_drawdown_pct: 4.1, sharpe_ratio: 0.4, win_rate: 50 },
    { params: { fast: 10, slow: 20 }, status: 'ok', reason: null, return_pct: -2.5, max_drawdown_pct: 6.2, sharpe_ratio: -0.2, win_rate: 45 },
    { params: { fast: 10, slow: 30 }, status: 'ok', reason: null, return_pct: 3.4, max_drawdown_pct: 5.0, sharpe_ratio: 0.7, win_rate: 52 },
  ],
  summary: { cells: 4, ok: 4, invalid: 0, error: 0, positive_share: 0.75, return_min: -2.5, return_max: 8.1, complete: true },
  note: '按网格顺序排列',
}

function page(modelValue = true) {
  return mount(BacktestSweepDrawer, {
    props: { modelValue, strategyOptions },
    global: { stubs, directives: { loading: {} } },
  })
}

describe('在线参数扫描抽屉', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    api.startBacktestSweep.mockReset().mockResolvedValue({
      data: { data: { jobId: 9, strategyId: 3, status: 'QUEUED', totalCells: 4, completedCells: 0 } },
    })
    api.getBacktestSweep.mockReset()
      .mockResolvedValueOnce({
        data: { data: { jobId: 9, strategyId: 3, status: 'RUNNING', totalCells: 4, completedCells: 2 } },
      })
      .mockResolvedValueOnce({
        data: { data: { jobId: 9, strategyId: 3, status: 'DONE', totalCells: 4, completedCells: 4, resultJson: JSON.stringify(doneResult) } },
      })
    message.error.mockReset()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('提交网格后轮询进度，完成后按网格顺序展示整张结果且不标最优', async () => {
    const w = page()
    await w.find('.select-stub').setValue('3')
    const dates = w.findAll('.date-stub')
    await dates[0].setValue('2026-01-01')
    await dates[1].setValue('2026-06-30')
    await w.find('.grid-input').setValue('{"fast":[5,10],"slow":[20,30]}')
    await flushPromises()
    expect(w.text()).toContain('网格合计 4 格')

    await w.findAll('.btn-stub').find((b) => b.text() === '开始扫描')!.trigger('click')
    await flushPromises()

    expect(api.startBacktestSweep).toHaveBeenCalledWith({
      strategyId: 3,
      startDate: '2026-01-01',
      endDate: '2026-06-30',
      initialCapital: 1000000,
      commission: 0.0003,
      slippage: 0.0002,
      benchmark: '000300.SH',
      grid: { fast: [5, 10], slow: [20, 30] },
      maxCells: 20,
    })

    await vi.advanceTimersByTimeAsync(800)
    await flushPromises()
    expect(api.getBacktestSweep).toHaveBeenCalledWith(9)
    expect(w.find('.progress-stub').attributes('data-percentage')).toBe('50')
    expect(w.text()).toContain('已完成 2/4 格')

    await vi.advanceTimersByTimeAsync(1500)
    await flushPromises()
    expect(w.find('.progress-stub').attributes('data-percentage')).toBe('100')
    expect(w.find('.progress-stub').attributes('data-status')).toBe('success')
    expect(w.find('.sweep-headline').text()).toContain('4 格全部跑出')
    expect(w.text()).toContain('3 格为正')
    expect(w.find('.sweep-caveat').text()).toContain('不排序也不标最优')
    expect(w.find('.table-stub').attributes('data-count')).toBe('4')
    expect(api.getBacktestSweep).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('网格超过 20 格或重复取值在前端拦截，不提交请求', async () => {
    const w = page()
    await w.find('.select-stub').setValue('3')
    const dates = w.findAll('.date-stub')
    await dates[0].setValue('2026-01-01')
    await dates[1].setValue('2026-06-30')
    await w.find('.grid-input').setValue('{"a":[1,2,3,4,5],"b":[1,2,3,4,5]}')
    await flushPromises()
    expect(w.text()).toContain('超过上限 20 格')

    await w.findAll('.btn-stub').find((b) => b.text() === '开始扫描')!.trigger('click')
    await flushPromises()
    expect(message.error).toHaveBeenCalledWith('网格合计 25 格，超过上限 20 格，请缩减取值')
    expect(api.startBacktestSweep).not.toHaveBeenCalled()

    await w.find('.grid-input').setValue('{"fast":[5,5]}')
    await flushPromises()
    expect(w.text()).toContain('存在重复取值')
    w.unmount()
  })

  it('作业失败时展示后端失败原因并停止轮询', async () => {
    api.getBacktestSweep.mockReset().mockResolvedValueOnce({
      data: { data: { jobId: 9, strategyId: 3, status: 'FAILED', totalCells: 4, completedCells: 0, errorMessage: '量化引擎未就绪' } },
    })
    const w = page()
    await w.find('.select-stub').setValue('3')
    const dates = w.findAll('.date-stub')
    await dates[0].setValue('2026-01-01')
    await dates[1].setValue('2026-06-30')
    await w.find('.grid-input').setValue('{"fast":[5,10],"slow":[20,30]}')
    await w.findAll('.btn-stub').find((b) => b.text() === '开始扫描')!.trigger('click')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(800)
    await flushPromises()

    expect(w.find('.alert-stub').text()).toContain('量化引擎未就绪')
    expect(message.error).toHaveBeenCalledWith('参数扫描失败：量化引擎未就绪')
    await vi.advanceTimersByTimeAsync(3000)
    await flushPromises()
    expect(api.getBacktestSweep).toHaveBeenCalledTimes(1)
    w.unmount()
  })
})