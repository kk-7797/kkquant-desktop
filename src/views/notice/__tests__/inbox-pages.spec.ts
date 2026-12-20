/**
 * 通知中心与我的消息三态（B3-9）：加载失败展示可重试错误块，重试后恢复列表。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const noticeApi = vi.hoisted(() => ({
  getNoticeViewList: vi.fn(),
  getNoticeViewDetail: vi.fn(),
  getUnreadCount: vi.fn(),
  markNoticeRead: vi.fn(),
  markAllNoticeRead: vi.fn(),
}))
const messageApi = vi.hoisted(() => ({
  getMessageViewList: vi.fn(),
  getMessageViewDetail: vi.fn(),
  markMessageRead: vi.fn(),
  markAllMessageRead: vi.fn(),
  deleteMessageView: vi.fn(),
  getUnreadSummary: vi.fn(),
}))
const localApi = vi.hoisted(() => ({
  ackLocalAlert: vi.fn(),
  listLocalAlerts: vi.fn(),
}))
vi.mock('@/api/modules/notice', () => noticeApi)
vi.mock('@/api/modules/message', () => messageApi)
vi.mock('@/api/modules/local', () => localApi)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('element-plus', () => ({ ElMessage: message, ElMessageBox: { confirm: vi.fn() } }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn().mockResolvedValue(undefined) }) }))
vi.mock('@/stores/user', () => ({ useUserStore: () => ({ isStandalone: false }) }))

import NoticeCenter from '../index.vue'
import MessageInbox from '@/views/message/index.vue'

const stubs = {
  TitleArea: { props: ['title', 'description'], template: '<header class="title-stub">{{ title }} {{ description }}</header>' },
  PageHeader: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  PageCard: { template: '<section class="el-card-stub"><slot /></section>' },
  StatCard: { props: ['label'], template: '<div class="stat-stub">{{ label }}</div>' },
  StatusTag: true,
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  PaginationBar: true,
  'pagination-bar': true,
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  'el-card': { template: '<section class="el-card-stub"><slot name="header" /><slot /></section>' },
  'el-row': { template: '<div><slot /></div>' },
  'el-col': { template: '<div><slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': true,
  'el-drawer': { template: '<div class="drawer-stub"><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-badge': { template: '<span><slot /></span>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('通知与消息页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    noticeApi.getUnreadCount.mockResolvedValue({ data: { data: 1 } })
    localApi.listLocalAlerts.mockResolvedValue({ items: [], raw_count: 0 })
  })

  it('通知中心：列表失败展示错误块，重试后恢复', async () => {
    noticeApi.getNoticeViewList
      .mockRejectedValueOnce(new Error('notice 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ noticeId: 1, noticeTitle: '系统公告', noticeType: '1' }], total: 1 } } })
    const w = mountPage(NoticeCenter)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('通知列表加载失败：notice 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('我的消息：列表失败展示错误块，重试后恢复', async () => {
    messageApi.getUnreadSummary.mockResolvedValue({ data: { data: { messageUnread: 1, noticeUnread: 0, total: 1 } } })
    messageApi.getMessageViewList
      .mockRejectedValueOnce(new Error('message 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ messageId: 1, messageTitle: '站内信' }], total: 1 } } })
    const w = mountPage(MessageInbox)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('消息加载失败：message 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('通知中心：未读数量读取失败显式告警，重试后恢复', async () => {
    noticeApi.getNoticeViewList.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    noticeApi.getUnreadCount
      .mockRejectedValueOnce(new Error('unread 500'))
      .mockResolvedValueOnce({ data: { data: 3 } })
    const w = mountPage(NoticeCenter)
    await flushPromises()
    expect(w.text()).toContain('未读数量读取失败')
    expect(w.text()).toContain('unread 500')
    expect(w.text()).toContain('企业通知未读数读取失败')
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('未读数量读取失败')
    expect(w.text()).toContain('企业通知 3 条未读')
    w.unmount()
  })

  it('我的消息：未读汇总读取失败显式告警，重试后恢复', async () => {
    messageApi.getUnreadSummary
      .mockRejectedValueOnce(new Error('summary 500'))
      .mockResolvedValueOnce({ data: { data: { messageUnread: 2, noticeUnread: 1, total: 3 } } })
    messageApi.getMessageViewList.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    const w = mountPage(MessageInbox)
    await flushPromises()
    expect(w.text()).toContain('未读汇总读取失败')
    expect(w.text()).toContain('summary 500')
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('未读汇总读取失败')
    w.unmount()
  })
})