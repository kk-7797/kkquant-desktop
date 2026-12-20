/**
 * 会员管理页三态（B3-9）：加载失败展示可重试错误块，重试后恢复列表。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getMemberPage: vi.fn(),
  updateMember: vi.fn(),
  changeMemberStatus: vi.fn(),
  adjustMemberPoints: vi.fn(),
  deleteMember: vi.fn(),
  getMemberLevels: vi.fn(),
}))
vi.mock('@/api/modules/member', () => api)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
const messageBox = vi.hoisted(() => ({ prompt: vi.fn() }))
vi.mock('element-plus/es/components/message-box/index', () => ({ default: messageBox }))

import MemberProfile from '../profile/index.vue'

const stubs = {
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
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
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-input-number': true,
  'el-avatar': { template: '<span><slot /></span>' },
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-dialog': { props: ['modelValue'], template: '<div v-if="modelValue" class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {} } } })

describe('会员管理页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('列表失败展示错误块，重试后恢复', async () => {
    api.getMemberLevels.mockResolvedValue({ data: { data: [] } })
    api.getMemberPage
      .mockRejectedValueOnce(new Error('member 500'))
      .mockResolvedValueOnce({ data: { data: { records: [{ id: 1, nickname: '张三', status: 'active' }], total: 1 } } })
    const w = mountPage(MemberProfile)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('会员列表加载失败：member 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('会员等级读取失败显式告警，重试后恢复', async () => {
    api.getMemberPage.mockResolvedValue({ data: { data: { records: [], total: 0 } } })
    api.getMemberLevels
      .mockRejectedValueOnce(new Error('levels 500'))
      .mockResolvedValueOnce({ data: { data: [{ levelId: 1, levelName: '金卡' }] } })
    const w = mountPage(MemberProfile)
    await flushPromises()
    expect(w.text()).toContain('会员等级读取失败（列表等级显示原始ID）：levels 500')
    expect(api.getMemberLevels).toHaveBeenCalledTimes(1)
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('会员等级读取失败')
    expect(api.getMemberLevels).toHaveBeenCalledTimes(2)
    w.unmount()
  })
})