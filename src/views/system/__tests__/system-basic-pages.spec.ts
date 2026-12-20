/**
 * 系统管理基础 CRUD 五页三态（B3-9）：加载失败展示可重试错误块，重试后恢复。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const postApi = vi.hoisted(() => ({ getPostList: vi.fn(), addPost: vi.fn(), updatePost: vi.fn(), deletePost: vi.fn(), exportPost: vi.fn() }))
const configApi = vi.hoisted(() => ({ getConfigList: vi.fn(), addConfig: vi.fn(), updateConfig: vi.fn(), deleteConfig: vi.fn(), refreshConfigCache: vi.fn(), exportConfig: vi.fn() }))
const deptApi = vi.hoisted(() => ({ getDeptTree: vi.fn(), getDeptList: vi.fn(), addDept: vi.fn(), updateDept: vi.fn(), deleteDept: vi.fn(), exportDept: vi.fn() }))
const noticeApi = vi.hoisted(() => ({ getNoticeList: vi.fn(), getNotice: vi.fn(), addNotice: vi.fn(), updateNotice: vi.fn(), deleteNotice: vi.fn(), publishNotice: vi.fn(), revokeNotice: vi.fn(), toggleNoticeTop: vi.fn() }))
const dictApi = vi.hoisted(() => ({
  getDictTypeList: vi.fn(), addDictType: vi.fn(), updateDictType: vi.fn(), deleteDictType: vi.fn(), refreshDictCache: vi.fn(), exportDictType: vi.fn(),
  getDictDataList: vi.fn(), addDictData: vi.fn(), updateDictData: vi.fn(), deleteDictData: vi.fn(), exportDictData: vi.fn(),
  getDictDataByType: vi.fn(),
}))
const roleApi = vi.hoisted(() => ({ getRoleList: vi.fn() }))
vi.mock('@/api/modules/post', () => postApi)
vi.mock('@/api/modules/config', () => configApi)
vi.mock('@/api/modules/dept', () => deptApi)
vi.mock('@/api/modules/notice', () => noticeApi)
vi.mock('@/api/modules/dict', () => dictApi)
vi.mock('@/api/modules/role', () => roleApi)

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
const messageBox = vi.hoisted(() => ({ confirm: vi.fn() }))
vi.mock('element-plus/es/components/message-box/index', () => ({ default: messageBox }))
vi.mock('@/stores/permission', () => ({ usePermissionStore: () => ({ hasPermission: () => true }) }))

import PostPage from '../post/index.vue'
import ConfigPage from '../config/index.vue'
import DeptPage from '../dept/index.vue'
import NoticePage from '../notice/index.vue'
import DictPage from '../dict/index.vue'

const stubs = {
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  SearchArea: { template: '<div class="search-stub"><slot /></div>' },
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
  StatusTag: true,
  'el-card': { template: '<section><slot name="header" /><slot /></section>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-link': { template: '<span><slot /></span>' },
  'el-switch': true,
  'el-input': true,
  'el-select': true,
  'el-option': true,
  'el-radio-group': { template: '<div><slot /></div>' },
  'el-radio': { template: '<span><slot /></span>' },
  'el-input-number': true,
  'el-tree-select': true,
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-divider': true,
  'el-tooltip': true,
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
  'el-date-picker': true,
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {}, permission: {} } } })

describe('系统管理基础 CRUD 页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    roleApi.getRoleList.mockResolvedValue({ data: { code: 200, data: { records: [] } } })
    deptApi.getDeptList.mockResolvedValue({ data: { code: 200, data: [] } })
    dictApi.getDictDataByType.mockResolvedValue({ data: { code: 200, data: [] } })
  })

  it('岗位管理：失败展示错误块，重试后恢复', async () => {
    postApi.getPostList
      .mockRejectedValueOnce(new Error('post 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: [{ postId: 1, postName: '研究员' }] } })
    const w = mountPage(PostPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('岗位列表加载失败：post 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('参数配置：失败展示错误块，重试后恢复', async () => {
    configApi.getConfigList
      .mockRejectedValueOnce(new Error('config 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: [{ configId: 1, configName: 'x' }] } })
    const w = mountPage(ConfigPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('参数列表加载失败：config 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('部门管理：失败展示错误块，重试后恢复', async () => {
    deptApi.getDeptTree
      .mockRejectedValueOnce(new Error('dept 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: [{ deptId: 1, deptName: '研发部' }] } })
    const w = mountPage(DeptPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('部门数据加载失败：dept 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('通知公告：失败展示错误块，重试后恢复', async () => {
    noticeApi.getNoticeList
      .mockRejectedValueOnce(new Error('notice admin 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: { records: [{ noticeId: 1, noticeTitle: '公告' }], total: 1 } } })
    const w = mountPage(NoticePage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('公告列表加载失败：notice admin 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    const table = w.findAll('.table-stub').find((t) => t.attributes('data-count') === '1')
    expect(table).toBeTruthy()
    w.unmount()
  })

  it('通知公告：字典与角色/部门选项加载失败显式告警，重试后恢复', async () => {
    dictApi.getDictDataByType.mockRejectedValueOnce(new Error('notice dict 500'))
    roleApi.getRoleList.mockRejectedValueOnce(new Error('notice role 500'))
    noticeApi.getNoticeList.mockResolvedValue({ data: { code: 200, data: { records: [], total: 0 } } })
    const w = mountPage(NoticePage)
    await flushPromises()
    expect(w.text()).toContain('公告字典读取失败')
    expect(w.text()).toContain('notice dict 500')
    expect(w.text()).toContain('角色/部门选项读取失败：notice role 500')

    const dictAlert = w.findAll('.alert-stub').find((a) => a.text().includes('公告字典读取失败'))!
    await dictAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('公告字典读取失败')

    const optAlert = w.findAll('.alert-stub').find((a) => a.text().includes('角色/部门选项读取失败'))!
    await optAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('角色/部门选项读取失败')
    expect(roleApi.getRoleList.mock.calls.length).toBeGreaterThanOrEqual(2)
    w.unmount()
  })

  it('字典管理：失败展示错误块，重试后恢复', async () => {
    dictApi.getDictTypeList
      .mockRejectedValueOnce(new Error('dict 500'))
      .mockResolvedValueOnce({ data: { code: 200, data: [{ dictId: 1, dictName: '状态', dictType: 'status' }] } })
    const w = mountPage(DictPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('字典列表加载失败：dict 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })
})