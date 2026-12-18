/**
 * 回测对比页：列表加载、多选已有回测任务、提交校验（≥2）与手动补 ID 合并去重。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  listCompare: vi.fn(),
  submitCompare: vi.fn(),
  getCompare: vi.fn(),
  backtestHistory: vi.fn(),
}))
vi.mock('@/api/modules/quant-tools', () => api)

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import ComparePage from '../index.vue'

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub"><slot /></span>' },
  ResultFields: { props: ['data', 'emptyText'], template: '<div class="result-stub" />' },
  'el-dialog': { props: ['modelValue', 'title'], template: '<div class="dialog-stub">{{ title }}<slot /><slot name="footer" /></div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-select': {
    props: ['modelValue', 'multiple', 'filterable', 'placeholder'],
    emits: ['update:modelValue'],
    template: '<div class="select-stub"><slot /></div>',
  },
  'el-option': { props: ['label', 'value'], template: '<span class="option-stub">{{ label }}</span>' },
  'el-input': {
    props: ['modelValue', 'placeholder', 'type', 'rows'],
    emits: ['update:modelValue'],
    template: '<input class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-button': { props: ['type', 'loading'], emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
}

function page() {
  return mount(ComparePage, { global: { stubs, directives: { loading: {} } } })
}

const row = { compareId: 7, compareName: '双均线 vs 海龟', compareType: 'SAME_STRATEGY', taskIds: '1,2', createTime: '2026-12-18 10:00' }

describe('回测对比页', () => {
  beforeEach(() => {
    api.listCompare.mockReset().mockResolvedValue({ data: { data: [row] } })
    api.submitCompare.mockReset().mockResolvedValue({ data: { data: true } })
    api.getCompare.mockReset().mockResolvedValue({ data: { data: {} } })
    api.backtestHistory.mockReset().mockResolvedValue({ data: { data: { records: [{ taskId: 11, strategyId: 3 }, { taskId: 12, strategyId: 3 }] } } })
    message.warning.mockReset()
    message.success.mockReset()
  })

  it('挂载加载对比任务列表', async () => {
    const w = page()
    await flushPromises()
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('打开提交弹窗时拉取已有回测任务作为多选选项', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text() === '提交对比')!.trigger('click')
    await flushPromises()
    expect(api.backtestHistory).toHaveBeenCalled()
    const options = w.findAll('.option-stub').map((o) => o.text())
    expect(options).toContain('#11 · 策略 3')
    expect(options).toContain('#12 · 策略 3')
    w.unmount()
  })

  it('不足 2 个任务时拦截提交', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text() === '提交对比')!.trigger('click')
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text() === '提交')!.trigger('click')
    expect(message.warning).toHaveBeenCalled()
    expect(api.submitCompare).not.toHaveBeenCalled()
    w.unmount()
  })

  it('手动补两个 ID 后提交，任务数合并去重并提示成功', async () => {
    const w = page()
    await flushPromises()
    await w.findAll('.btn-stub').find((b) => b.text() === '提交对比')!.trigger('click')
    await flushPromises()
    const inputs = w.findAll('.input-stub')
    await inputs[1].setValue('21, 22, 21')
    await w.findAll('.btn-stub').find((b) => b.text() === '提交')!.trigger('click')
    expect(api.submitCompare).toHaveBeenCalledWith(expect.objectContaining({ taskIds: [21, 22] }))
    expect(message.success).toHaveBeenCalled()
    w.unmount()
  })
})
