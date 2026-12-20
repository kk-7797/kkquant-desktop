/**
 * 系统管理其余页面三态（B3-9）：角色/用户/消息/模板/租户/菜单/API映射/AI配置/代码生成
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const roleApi = vi.hoisted(() => ({ getRoleList: vi.fn(), getAllRoles: vi.fn() }))
const userApi = vi.hoisted(() => ({ getUserList: vi.fn(), updateUser: vi.fn(), deleteUser: vi.fn(), resetPwd: vi.fn() }))
const messageApi = vi.hoisted(() => ({
  getMessageList: vi.fn(), deleteMessage: vi.fn(), revokeMessage: vi.fn(),
  getMessageTemplateList: vi.fn(), addMessageTemplate: vi.fn(), editMessageTemplate: vi.fn(), deleteMessageTemplate: vi.fn(),
}))
const dictApi = vi.hoisted(() => ({ getDictDataByType: vi.fn() }))
const tenantApi = vi.hoisted(() => ({
  getTenantPage: vi.fn(), addTenant: vi.fn(), updateTenant: vi.fn(), deleteTenant: vi.fn(),
  enableTenant: vi.fn(), disableTenant: vi.fn(), getTenantUsers: vi.fn(), batchAddTenantUsers: vi.fn(), removeTenantUser: vi.fn(),
}))
const menuApi = vi.hoisted(() => ({ getMenuList: vi.fn(), getMenuTree: vi.fn() }))
const aiApi = vi.hoisted(() => ({ getAiChannels: vi.fn(), getAgentPage: vi.fn(), getPromptPage: vi.fn(), addPrompt: vi.fn() }))
const genApi = vi.hoisted(() => ({
  getGenPage: vi.fn(), getGenById: vi.fn(), listDbTables: vi.fn(), importTable: vi.fn(),
  updateGen: vi.fn(), deleteGen: vi.fn(), previewCode: vi.fn(), generateCode: vi.fn(),
}))
const deptApi = vi.hoisted(() => ({ getDeptTree: vi.fn() }))
const request = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), delete: vi.fn() }))

vi.mock('@/api/modules/role', () => roleApi)
vi.mock('@/api/modules/user', () => userApi)
vi.mock('@/api/modules/message', () => messageApi)
vi.mock('@/api/modules/dict', () => dictApi)
vi.mock('@/api/modules/tenant', () => tenantApi)
vi.mock('@/api/modules/menu', () => menuApi)
vi.mock('@/api/modules/ai', () => aiApi)
vi.mock('@/api/modules/gen', () => genApi)
vi.mock('@/api/modules/dept', () => deptApi)
vi.mock('@/api/base', () => ({ default: request }))
vi.mock('@wangeditor/editor-for-vue', () => ({
  Editor: { template: '<div class="editor-stub" />' },
  Toolbar: { template: '<div class="toolbar-stub" />' },
}))

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
const messageBox = vi.hoisted(() => ({ confirm: vi.fn() }))
vi.mock('element-plus', () => ({ ElMessage: message, ElMessageBox: messageBox }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))
vi.mock('element-plus/es/components/message-box/index', () => ({ default: messageBox }))
vi.mock('@/stores/permission', () => ({ usePermissionStore: () => ({ hasPermission: () => true }) }))

import RolePage from '../role/index.vue'
import UserPage from '../user/index.vue'
import MessagePage from '../message/index.vue'
import TemplatePage from '../message/template/index.vue'
import TenantPage from '../tenant/index.vue'
import MenuPage from '../menu/index.vue'
import ApiMappingPage from '../api-mapping/index.vue'
import AiConfigPage from '../ai-config/index.vue'
import GenPage from '../gen/index.vue'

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
  MessageSendDialog: true,
  MessageDetailDrawer: true,
  TenantUserDialog: true,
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
  'el-tree': true,
  'el-tabs': { template: '<div><slot /></div>' },
  'el-tab-pane': { template: '<div><slot /></div>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-drawer': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-divider': true,
  'el-tooltip': true,
  'el-icon': { template: '<i><slot /></i>' },
  'el-date-picker': true,
  'el-avatar': { template: '<span><slot /></span>' },
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-upload': { template: '<div><slot /></div>' },
  'el-checkbox-group': { template: '<div><slot /></div>' },
  'el-checkbox': { template: '<span><slot /></span>' },
  'el-button-group': { template: '<div><slot /></div>' },
  'el-row': { template: '<div><slot /></div>' },
  'el-col': { template: '<div><slot /></div>' },
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {}, permission: {} } } })

const ok = (data: unknown) => ({ data: { code: 200, data } })

describe('系统管理其余页面加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    roleApi.getAllRoles.mockResolvedValue(ok([]))
    deptApi.getDeptTree.mockResolvedValue(ok([]))
    dictApi.getDictDataByType.mockResolvedValue(ok([]))
    userApi.getUserList.mockResolvedValue(ok({ records: [], total: 0 }))
  })

  it('角色管理：失败展示错误块，重试后恢复', async () => {
    roleApi.getRoleList
      .mockRejectedValueOnce(new Error('role 500'))
      .mockResolvedValueOnce(ok({ records: [{ roleId: 1, roleName: '管理员' }], total: 1 }))
    const w = mountPage(RolePage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('角色列表加载失败：role 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('用户管理：失败展示错误块，重试后恢复', async () => {
    userApi.getUserList
      .mockRejectedValueOnce(new Error('user 500'))
      .mockResolvedValueOnce(ok({ records: [{ userId: 1, loginName: 'admin' }], total: 1 }))
    const w = mountPage(UserPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('用户列表加载失败：user 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('用户管理：部门与角色选项读取失败显式告警，重试后恢复', async () => {
    userApi.getUserList.mockResolvedValue(ok({ records: [], total: 0 }))
    deptApi.getDeptTree.mockRejectedValueOnce(new Error('dept opt 500'))
    roleApi.getAllRoles.mockRejectedValueOnce(new Error('role opt 500'))
    const w = mountPage(UserPage)
    await flushPromises()
    expect(w.text()).toContain('部门选项读取失败：dept opt 500')
    expect(w.text()).toContain('角色选项读取失败：role opt 500')

    const deptAlert = w.findAll('.alert-stub').find((a) => a.text().includes('部门选项读取失败'))!
    await deptAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('部门选项读取失败')

    const roleAlert = w.findAll('.alert-stub').find((a) => a.text().includes('角色选项读取失败'))!
    await roleAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('角色选项读取失败')
    expect(deptApi.getDeptTree).toHaveBeenCalledTimes(2)
    expect(roleApi.getAllRoles).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('消息管理：字典读取失败显式告警，重试后恢复', async () => {
    messageApi.getMessageList.mockResolvedValue(ok({ records: [], total: 0 }))
    dictApi.getDictDataByType.mockRejectedValueOnce(new Error('msg dict 500'))
    const w = mountPage(MessagePage)
    await flushPromises()
    expect(w.text()).toContain('消息字典读取失败')
    expect(w.text()).toContain('msg dict 500')
    const alert = w.findAll('.alert-stub').find((a) => a.text().includes('消息字典读取失败'))!
    await alert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('消息字典读取失败')
    w.unmount()
  })

  it('消息模板：字典读取失败显式告警，重试后恢复', async () => {
    messageApi.getMessageTemplateList.mockResolvedValue(ok({ records: [], total: 0 }))
    dictApi.getDictDataByType.mockRejectedValueOnce(new Error('tpl dict 500'))
    const w = mountPage(TemplatePage)
    await flushPromises()
    expect(w.text()).toContain('消息字典读取失败')
    expect(w.text()).toContain('tpl dict 500')
    const alert = w.findAll('.alert-stub').find((a) => a.text().includes('消息字典读取失败'))!
    await alert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('消息字典读取失败')
    w.unmount()
  })

  it('消息管理：失败展示错误块，重试后恢复', async () => {
    messageApi.getMessageList
      .mockRejectedValueOnce(new Error('message 500'))
      .mockResolvedValueOnce(ok({ records: [{ messageId: 1, messageTitle: '通知' }], total: 1 }))
    const w = mountPage(MessagePage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('消息列表加载失败：message 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('消息模板：失败展示错误块，重试后恢复', async () => {
    messageApi.getMessageTemplateList
      .mockRejectedValueOnce(new Error('template 500'))
      .mockResolvedValueOnce(ok({ records: [{ templateId: 1, templateName: '模板' }], total: 1 }))
    const w = mountPage(TemplatePage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('模板列表加载失败：template 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('租户管理：失败展示错误块，重试后恢复', async () => {
    tenantApi.getTenantPage
      .mockRejectedValueOnce(new Error('tenant 500'))
      .mockResolvedValueOnce(ok({ records: [{ id: 1, tenantName: '默认租户' }], total: 1 }))
    const w = mountPage(TenantPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('租户列表加载失败：tenant 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('租户管理：可添加用户列表读取失败显式告警，重试后恢复', async () => {
    tenantApi.getTenantPage.mockResolvedValue(ok({ records: [], total: 0 }))
    userApi.getUserList
      .mockRejectedValueOnce(new Error('user 500'))
      .mockResolvedValueOnce(ok({ records: [{ userId: 1, userName: '张三' }], total: 1 }))
    const w = mount(TenantPage, {
      global: {
        stubs: {
          ...stubs,
          TenantUserDialog: {
            props: ['usersError', 'allUsers'],
            emits: ['refresh-users'],
            template: '<div class="tenant-dialog-stub">{{ usersError }}<button class="retry-users" @click="$emit(\'refresh-users\')">重试</button></div>',
          },
        },
        directives: { loading: {}, permission: {} },
      },
    })
    await flushPromises()
    expect(w.find('.tenant-dialog-stub').text()).toContain('user 500')
    await w.find('.retry-users').trigger('click')
    await flushPromises()
    expect(w.find('.tenant-dialog-stub').text()).not.toContain('user 500')
    expect(userApi.getUserList).toHaveBeenCalledTimes(2)
    w.unmount()
  })

  it('菜单管理：失败展示错误块，重试后恢复', async () => {
    menuApi.getMenuList
      .mockRejectedValueOnce(new Error('menu 500'))
      .mockResolvedValueOnce(ok([{ menuId: 1, menuName: '系统管理' }]))
    const w = mountPage(MenuPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('菜单列表加载失败：menu 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('API 映射管理：总数读取失败显式告警，重试后恢复', async () => {
    let countCalls = 0
    request.get.mockImplementation((url: string) => {
      if (url === '/system/api-mapping/count') {
        countCalls++
        return countCalls === 1
          ? Promise.reject(new Error('count 500'))
          : Promise.resolve(ok({ count: 7 }))
      }
      return Promise.resolve(ok([{ id: 1, serviceName: 'sys', apiPath: '/a', httpMethod: 'GET' }]))
    })
    const w = mountPage(ApiMappingPage)
    await flushPromises()
    expect(w.text()).toContain('API 映射总数读取失败：count 500')
    const alert = w.findAll('.alert-stub').find((a) => a.text().includes('API 映射总数读取失败'))!
    await alert.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('API 映射总数读取失败')
    expect(w.text()).toContain('7')
    w.unmount()
  })

  it('API 映射管理：失败展示错误块，重试后恢复', async () => {
    request.get.mockImplementation((url: string) => {
      if (url === '/system/api-mapping/count') return Promise.resolve(ok({ count: 0 }))
      return genListResponse()
    })
    const genListResponse = () =>
      request.get.mock.calls.filter((c: unknown[]) => c[0] === '/system/api-mapping/list').length === 1
        ? Promise.reject(new Error('mapping 500'))
        : Promise.resolve(ok([{ id: 1, serviceName: 'sys', apiPath: '/a', httpMethod: 'GET' }]))
    const w = mountPage(ApiMappingPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('API 映射列表加载失败：mapping 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('AI 配置：通道加载失败展示错误块，重试后恢复', async () => {
    aiApi.getAiChannels
      .mockRejectedValueOnce(new Error('ai 500'))
      .mockResolvedValueOnce(ok([{ channelId: 1, channelName: '默认通道' }]))
    const w = mountPage(AiConfigPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('AI 通道加载失败：ai 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('代码生成：失败展示错误块，重试后恢复', async () => {
    genApi.getGenPage
      .mockRejectedValueOnce(new Error('gen 500'))
      .mockResolvedValueOnce({ data: { records: [{ tableId: 1, tableName: 'sys_user' }], total: 1 } })
    const w = mountPage(GenPage)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('表配置加载失败：gen 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })
})