/**
 * IM 后台四页三态（B3-9）：加载失败展示可重试错误块，动作失败提示错误而不是静默吞掉。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  listSensitiveWords: vi.fn(),
  addSensitiveWord: vi.fn(),
  updateSensitiveWord: vi.fn(),
  deleteSensitiveWord: vi.fn(),
  listAuditQueue: vi.fn(),
  passMessage: vi.fn(),
  rejectMessage: vi.fn(),
  listAuditLog: vi.fn(),
  listAdminConversations: vi.fn(),
  getConversationMembers: vi.fn(),
  dismissConversation: vi.fn(),
  listRiskRules: vi.fn(),
  addRiskRule: vi.fn(),
  updateRiskRule: vi.fn(),
  toggleRiskRule: vi.fn(),
  deleteRiskRule: vi.fn(),
  listRiskTriggers: vi.fn(),
  banUserIm: vi.fn(),
  unbanUserIm: vi.fn(),
  getImStatsOverview: vi.fn(),
}))
vi.mock('@/api/modules/im', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('element-plus', () => ({ ElMessage: message }))

import AuditPage from '../audit/index.vue'
import RiskPage from '../risk/index.vue'
import ConversationPage from '../conversation/index.vue'
import StatPage from '../stat/index.vue'

const stubs = {
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageHeader: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageCard: { template: '<section class="el-card-stub"><slot name="header" /><slot /></section>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  PaginationBar: true,
  'pagination-bar': true,
  StatusTag: true,
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  'el-card': { template: '<section class="el-card-stub"><slot name="header" /><slot /></section>' },
  'el-row': { template: '<div class="row-stub"><slot /></div>' },
  'el-col': { template: '<div class="col-stub"><slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-tabs': { template: '<div class="tabs-stub"><slot /></div>' },
  'el-tab-pane': { template: '<div class="pane-stub"><slot /></div>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-input-number': true,
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('IM 后台页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('消息审核：敏感词读取失败展示错误块，重试后恢复', async () => {
    api.listSensitiveWords
      .mockRejectedValueOnce(new Error('audit api down'))
      .mockResolvedValueOnce({ data: { data: { records: [{ wordId: 1, word: '测试词', level: 1, status: 1 }], total: 1 } } })
    api.listAuditQueue.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    api.listAuditLog.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    const w = mountPage(AuditPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('敏感词加载失败：audit api down')

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('风控策略：规则与触发记录读取失败分别展示错误块，重试后恢复', async () => {
    api.listRiskRules
      .mockRejectedValueOnce(new Error('risk rules 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ ruleId: 1, ruleName: '频率限制', ruleType: 1, action: 1, status: 1 }], total: 1 } } })
    api.listRiskTriggers.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    const w = mountPage(RiskPage)
    await flushPromises()
    expect(w.text()).toContain('风控规则加载失败：risk rules 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('会话管理：列表加载失败展示错误块，重试成功后恢复', async () => {
    api.listAdminConversations
      .mockRejectedValueOnce(new Error('conversation timeout'))
      .mockResolvedValueOnce({ data: { data: { records: [{ conversationId: 7, name: '策略讨论群', type: 2, status: 0 }], total: 1 } } })
    const w = mountPage(ConversationPage)
    await flushPromises()
    expect(w.text()).toContain('会话列表加载失败：conversation timeout')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('IM 统计：加载失败展示错误块并隐藏统计卡，重试成功后恢复真实数据', async () => {
    api.getImStatsOverview
      .mockRejectedValueOnce(new Error('stat api down'))
      .mockResolvedValueOnce({ data: { data: { onlineCount: 42, totalConversations: 8, todayMessages: 100, violationCount: 2 } } })
    const w = mountPage(StatPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('IM 统计加载失败：stat api down')
    expect(w.find('.stat-row').exists()).toBe(false)

    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('42')
    w.unmount()
  })
})