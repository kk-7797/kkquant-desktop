/**
 * 风控规则页（B3-9）：列表/规则类型读取失败显式错误+重试，启停/删除失败显式提示，不再静默吞错
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  listRiskRules: vi.fn(), createRiskRule: vi.fn(), updateRiskRule: vi.fn(), toggleRiskRule: vi.fn(),
  deleteRiskRule: vi.fn(), listRuleTypes: vi.fn(), initPresetRules: vi.fn(),
}))
const message = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn(), warning: vi.fn(), info: vi.fn() }))

vi.mock('@/api/modules/quant-risk-rule', () => api)
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

import RiskRule from '../index.vue'

const stubs = {
  PageHeader: { template: '<div><slot name="actions" /></div>' },
  PageCard: { template: '<div><slot /></div>' },
  DataTable: { template: '<div><slot /></div>' },
  PaginationBar: true,
  StatusTag: true,
  StateBlock: { props: ['title'], template: '<div class="state-stub">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="stub-btn" @click="$emit(\'click\')"><slot /></button>' },
  'el-select': { template: '<div><slot /></div>' },
  'el-option': true,
  'el-table-column': true,
  'el-switch': true,
  'el-popconfirm': { template: '<div><slot /></div>' },
  'el-dialog': { template: '<div><slot /><slot name="footer" /></div>' },
  'el-form': { template: '<div><slot /></div>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input': true,
  'el-input-number': true,
}

describe('B3-9 风控规则错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    api.listRiskRules.mockRejectedValue(new Error('rules 500'))
    api.listRuleTypes.mockRejectedValue(new Error('types 500'))
  })

  it('列表与规则类型读取失败显式提示，重试后恢复；启停/删除失败不再静默', async () => {
    const w = mount(RiskRule, { global: { stubs } })
    await flushPromises()
    expect(w.text()).toContain('风控规则读取失败：rules 500')
    expect(w.text()).toContain('规则类型读取失败：types 500')

    api.listRiskRules.mockResolvedValue({ code: 200, data: { records: [], total: 0 } })
    api.listRuleTypes.mockResolvedValue({ code: 200, data: [] })
    await w.find('.state-stub .stub-btn').trigger('click')
    await w.find('.type-error .stub-btn').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('风控规则读取失败')
    expect(w.text()).not.toContain('规则类型读取失败')

    api.toggleRiskRule.mockRejectedValue(new Error('toggle 500'))
    api.deleteRiskRule.mockRejectedValue(new Error('del 500'))
    const vm = w.vm as unknown as {
      toggle: (row: { id: number; enabled: number }, v: boolean) => Promise<void>
      remove: (row: { id: number }) => Promise<void>
    }
    const row = { id: 7, enabled: 1 }
    await vm.toggle(row, false)
    expect(row.enabled).toBe(1)
    expect(message.error).toHaveBeenCalledWith('状态更新失败：toggle 500')
    await vm.remove(row)
    expect(message.error).toHaveBeenCalledWith('删除失败：del 500')
    w.unmount()
  })
})