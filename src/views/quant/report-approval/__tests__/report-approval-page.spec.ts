/**
 * 研报审批页：查看待审研报正文，并通过真实 approve/reject 端点执行审批；
 * 不得引用归档接口冒充审批（archive 仅允许 PUBLISHED 研报）。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { h, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/api/modules/user', () => ({
  getUserSettings: vi.fn(async () => ({ data: { data: {} } })),
  putUserSettings: vi.fn(async () => ({ data: {} })),
}))

const api = vi.hoisted(() => ({
  listReports: vi.fn(),
  getReport: vi.fn(),
  approveReport: vi.fn(),
  rejectReport: vi.fn(),
}))
const elMsg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn() }))
const confirm = vi.hoisted(() => vi.fn())
// 刻意不提供 archiveReport：页面若再引用归档接口会直接暴露
vi.mock('@/api/modules/quant-report', () => api)
vi.mock('element-plus/es/components/message/index', () => ({ default: elMsg }))
vi.mock('element-plus', () => ({ ElMessageBox: { confirm } }))

import ApprovalPage from '../index.vue'

const currentRow = ref<Record<string, unknown> | null>(null)

const stubs = {
  PageHeader: { props: ['title', 'description'], template: '<header class="header-stub"><slot name="actions" /></header>' },
  PageCard: { template: '<section class="card-stub"><slot /></section>' },
  FilterBar: { template: '<div class="filter-stub"><slot /></div>' },
  DataTable: {
    name: 'DataTable',
    props: ['data', 'loading', 'density'],
    setup(props: { data?: Array<Record<string, unknown>>; density?: string }, { slots }: { slots: Record<string, (arg?: unknown) => unknown> }) {
      return () => {
        currentRow.value = props.data?.[0] ?? null
        return h('div', { class: 'table-stub', 'data-count': (props.data || []).length, 'data-density': props.density }, [slots.toolbar?.(), slots.default?.()] as never)
      }
    },
  },
  TablePrefsControl: {
    name: 'TablePrefsControl',
    props: ['columns', 'hidden', 'density'],
    template: '<div class="table-prefs" />',
  },
  PaginationBar: { template: '<div class="pager-stub" />' },
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub">{{ map?.[status]?.text }}</span>' },
  'el-table-column': {
    setup(_: unknown, { slots }: { slots: Record<string, (arg?: unknown) => unknown> }) {
      return () => h('div', { class: 'col-stub' }, slots.default && currentRow.value ? (slots.default({ row: currentRow.value }) as never) : [])
    },
  },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': true,
  'el-form-item': { template: '<div class="form-item"><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-drawer': { props: ['modelValue'], template: '<div v-if="modelValue" class="drawer-stub"><slot /></div>' },
  'el-input': {
    props: ['modelValue'],
    template: '<textarea class="input-stub" :value="modelValue" @input="$emit(\'update:modelValue\', $event.target.value)" />',
  },
  'el-button': { template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
}

function pageBody() {
  return mount(ApprovalPage, { global: { stubs: stubs as never, directives: { loading: {} } } })
}

const ROW = { reportId: 11, title: '周度策略复盘', authorUserId: 3, status: 'PENDING', relatedTickers: '600519', contentJson: '{"summary":"正文内容"}' }

describe('研报审批页', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    currentRow.value = null
    api.listReports.mockReset().mockResolvedValue({ data: { data: { records: [ROW], total: 1 } } })
    api.getReport.mockReset().mockResolvedValue({ data: { data: ROW } })
    api.approveReport.mockReset().mockResolvedValue({ data: { data: { ...ROW, status: 'PUBLISHED' } } })
    api.rejectReport.mockReset().mockResolvedValue({ data: { data: { ...ROW, status: 'REJECTED' } } })
    elMsg.success.mockReset()
    elMsg.error.mockReset()
    elMsg.warning.mockReset()
    confirm.mockReset().mockResolvedValue('confirm')
  })

  it('列表加载并展示状态，详情中提供通过/驳回按钮', async () => {
    const w = pageBody()
    await flushPromises()
    expect(api.listReports).toHaveBeenCalledTimes(1)
    const table = w.findComponent({ name: 'DataTable' })
    expect(table.props('data')).toHaveLength(1)
    expect(w.text()).toContain('待审')
    expect(w.find('.table-prefs').exists()).toBe(true)
    expect(table.props('density')).toBe('comfortable')
    await w.find('.btn-stub').trigger('click')
    await flushPromises()
    const labels = w.findAll('.btn-stub').map((b) => b.text())
    expect(labels).toContain('通过')
    expect(labels).toContain('驳回')
    w.unmount()
  })

  it('查看详情展示真实研报正文，而不是一句“请在编辑器中查看”', async () => {
    const w = pageBody()
    await flushPromises()
    await w.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(api.getReport).toHaveBeenCalledWith(11)
    expect(w.find('.drawer-stub').text()).toContain('正文内容')
    expect(w.text()).not.toContain('请在编辑器中查看')
    w.unmount()
  })

  it('通过：填审批意见后调用 approveReport，确认后刷新列表', async () => {
    const w = pageBody()
    await flushPromises()
    await w.find('.btn-stub').trigger('click')
    await flushPromises()
    await w.find('.input-stub').setValue('同意发布')
    await w.findAll('.btn-stub').find((b) => b.text() === '通过')!.trigger('click')
    await flushPromises()
    expect(confirm).toHaveBeenCalled()
    expect(api.approveReport).toHaveBeenCalledWith(11, '同意发布')
    expect(api.rejectReport).not.toHaveBeenCalled()
    expect(elMsg.success).toHaveBeenCalled()
    w.unmount()
  })

  it('驳回：未填意见不调接口，填写后调用 rejectReport', async () => {
    const w = pageBody()
    await flushPromises()
    await w.find('.btn-stub').trigger('click')
    await flushPromises()
    const rejectBtn = () => w.findAll('.btn-stub').find((b) => b.text() === '驳回')!
    await rejectBtn().trigger('click')
    await flushPromises()
    expect(elMsg.warning).toHaveBeenCalledWith('驳回请填写审批意见')
    expect(api.rejectReport).not.toHaveBeenCalled()

    await w.find('.input-stub').setValue('数据口径需补充')
    await rejectBtn().trigger('click')
    await flushPromises()
    expect(api.rejectReport).toHaveBeenCalledWith(11, '数据口径需补充')
    expect(api.approveReport).not.toHaveBeenCalled()
    w.unmount()
  })

  it('已发布研报不显示审批按钮', async () => {
    api.getReport.mockResolvedValue({ data: { data: { ...ROW, status: 'PUBLISHED' } } })
    const w = pageBody()
    await flushPromises()
    await w.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.btn-stub').map((b) => b.text())).not.toContain('通过')
    w.unmount()
  })
})