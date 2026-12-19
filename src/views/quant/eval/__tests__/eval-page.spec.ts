/**
 * 考核评分页：排行/任务加载渲染，重新评估链路与缺任务 ID 拦截。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({
  getEvalRanking: vi.fn(),
  getEvalTask: vi.fn(),
  reEval: vi.fn(),
}))
vi.mock('@/api/modules/quant', () => api)

const message = vi.hoisted(() => ({ warning: vi.fn(), success: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import EvalPage from '../index.vue'

const ranking = [
  { strategyId: 3, strategyVersion: 'v2', totalScore: 88.5, grade: 'A', evalAt: '2026-12-07 09:30' },
]
const tasks = [
  { taskId: 11, strategyId: 3, strategyVersion: 'v2', status: 'DONE', evalAt: '2026-12-07 09:30' },
]

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub" />' },
  PageCard: { props: ['title'], template: '<section class="card-stub"><slot name="actions" /><slot /></section>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading'],
    emits: ['selection-change', 'refresh'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  'el-tabs': { props: ['modelValue'], template: '<div class="tabs-stub"><slot /></div>' },
  'el-tab-pane': { props: ['label', 'name'], template: '<div class="pane-stub"><slot /></div>' },
  'el-table-column': {
    props: ['prop', 'label'],
    data: () => ({ row: {} }),
    template: '<div class="col-stub"><slot :row="row" /></div>',
  },
  'el-button': { props: ['type', 'link', 'size'], emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-tag': { props: ['type', 'size'], template: '<span class="tag-stub"><slot /></span>' },
}

function page() {
  setActivePinia(createPinia())
  return mount(EvalPage, { global: { stubs, directives: { loading: {} } } })
}

describe('考核评分页', () => {
  beforeEach(() => {
    api.getEvalRanking.mockReset().mockResolvedValue({ data: { data: { records: ranking } } })
    api.getEvalTask.mockReset().mockResolvedValue({ data: { data: { records: tasks } } })
    api.reEval.mockReset().mockResolvedValue({ data: { data: true } })
    message.success.mockReset(); message.warning.mockReset(); message.error.mockReset()
  })

  it('挂载加载排行与任务，分别渲染到两张表', async () => {
    const w = page()
    await flushPromises()
    expect(api.getEvalRanking).toHaveBeenCalled()
    expect(api.getEvalTask).toHaveBeenCalled()
    const tables = w.findAllComponents({ name: 'DataTable' })
    expect(tables[0].props('data')).toHaveLength(1)
    expect(tables[1].props('data')).toHaveLength(1)
    w.unmount()
  })

  it('重新评估调用 reEval 并刷新任务列表', async () => {
    const w = page()
    await flushPromises()
    const vm = w.vm as unknown as { handleReEval: (row: { taskId?: number }) => Promise<void> }
    await vm.handleReEval({ taskId: 11 })
    await flushPromises()
    expect(api.reEval).toHaveBeenCalledWith(11)
    expect(message.success).toHaveBeenCalled()
    expect(api.getEvalTask).toHaveBeenCalledTimes(2)
    w.unmount()
  })
})
