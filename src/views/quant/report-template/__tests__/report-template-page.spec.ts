/**
 * 研报模板页：只走 /quant/report-template 模板接口，不得拿研报 CRUD 冒充模板管理。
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
  listReportTemplates: vi.fn(),
  getReportTemplate: vi.fn(),
  saveReportTemplate: vi.fn(),
  toggleReportTemplate: vi.fn(),
}))
vi.mock('@/api/modules/quant-report', () => api)

import TemplatePage from '../index.vue'

// 表格桩：把首行通过 render 函数传给列插槽，模拟 Element Plus 的 { row } 作用域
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
  StatusTag: { props: ['status', 'map'], template: '<span class="tag-stub">{{ map?.[status]?.text }}</span>' },
  'el-table-column': {
    setup(_: unknown, { slots }: { slots: Record<string, (arg?: unknown) => unknown> }) {
      return () => h('div', { class: 'col-stub' }, slots.default && currentRow.value ? (slots.default({ row: currentRow.value }) as never) : [])
    },
  },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { props: ['label'], template: '<div class="form-item"><slot /></div>' },
  'el-dialog': { props: ['modelValue'], template: '<div v-if="modelValue" class="dialog-stub"><slot /><slot name="footer" /></div>' },
  'el-drawer': { props: ['modelValue'], template: '<div v-if="modelValue" class="drawer-stub"><slot /></div>' },
  'el-select': { template: '<div class="select-stub"><slot /></div>' },
  'el-option': true,
  'el-input': true,
  'el-tag': { template: '<span class="tag-stub"><slot /></span>' },
  'el-popconfirm': {
    template: '<div class="popconfirm-stub"><slot name="reference" /><button class="confirm-stub" @click="$emit(\'confirm\')">ok</button></div>',
  },
  'el-button': { template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
}

function pageBody() {
  return mount(TemplatePage, { global: { stubs: stubs as never, directives: { loading: {} } } })
}

describe('研报模板页', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    currentRow.value = null
    api.listReportTemplates.mockReset().mockResolvedValue({
      data: { data: [{ templateId: 7, templateName: '周度复盘模板', reportType: 'STRATEGY', status: 'ENABLED', description: '策略周报' }] },
    })
    api.getReportTemplate.mockReset().mockResolvedValue({ data: { data: null } })
    api.saveReportTemplate.mockReset().mockResolvedValue({ data: { data: {} } })
    api.toggleReportTemplate.mockReset().mockResolvedValue({ data: { data: null } })
  })

  it('挂载即走模板列表接口，渲染模板名与启用状态', async () => {
    const w = pageBody()
    await flushPromises()
    expect(api.listReportTemplates).toHaveBeenCalledTimes(1)
    expect(api.listReportTemplates).toHaveBeenCalledWith({ reportType: undefined, includeDisabled: true })
    const table = w.findComponent({ name: 'DataTable' })
    expect(table.props('data')).toHaveLength(1)
    expect((table.props('data') as Array<{ templateName?: string }>)[0].templateName).toBe('周度复盘模板')
    expect(w.text()).toContain('已启用')
    expect(w.find('.table-prefs').exists()).toBe(true)
    expect(table.props('density')).toBe('comfortable')
    w.unmount()
  })

  it('停用/启用按钮调用 toggle 接口：ENABLED → DISABLED', async () => {
    const w = pageBody()
    await flushPromises()
    const btn = w.findAll('.btn-stub').find((b) => b.text().includes('停用'))!
    await btn.trigger('click')
    await w.find('.confirm-stub').trigger('click')
    await flushPromises()
    expect(api.toggleReportTemplate).toHaveBeenCalledWith(7, 'DISABLED')
    w.unmount()
  })

  it('停用后的模板仍出现在列表中，可再次点击启用恢复', async () => {
    api.listReportTemplates.mockResolvedValue({
      data: { data: [{ templateId: 7, templateName: '周度复盘模板', reportType: 'STRATEGY', status: 'DISABLED', description: '策略周报' }] },
    })
    const w = pageBody()
    await flushPromises()
    expect(w.text()).toContain('已停用')
    const btn = w.findAll('.btn-stub').find((b) => b.text().includes('启用'))!
    await btn.trigger('click')
    await w.find('.confirm-stub').trigger('click')
    await flushPromises()
    expect(api.toggleReportTemplate).toHaveBeenCalledWith(7, 'ENABLED')
    w.unmount()
  })

  it('查看模板详情走 getReportTemplate，不再只弹一条标题提示', async () => {
    api.getReportTemplate.mockResolvedValue({
      data: { data: { templateId: 7, templateName: '周度复盘模板', reportType: 'STRATEGY', status: 'ENABLED', chaptersJson: '[{"title":"核心观点"}]' } },
    })
    const w = pageBody()
    await flushPromises()
    const btn = w.findAll('.btn-stub').find((b) => b.text().includes('查看'))!
    await btn.trigger('click')
    await flushPromises()
    expect(api.getReportTemplate).toHaveBeenCalledWith(7)
    expect(w.find('.drawer-stub').text()).toContain('核心观点')
    w.unmount()
  })
})