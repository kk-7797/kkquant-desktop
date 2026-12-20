/**
 * 租户用户管理抽屉（B3-9）：已关联用户 / 可添加用户列表加载失败显式告警并可重试。
 */
import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

vi.mock('element-plus/es/components/message/index', () => ({ default: { success: vi.fn(), error: vi.fn(), warning: vi.fn() } }))
vi.mock('element-plus/es/components/message-box/index', () => ({ default: { confirm: vi.fn() } }))

import TenantUserDialog from '../components/TenantUserDialog.vue'

const stubs = {
  'el-drawer': { template: '<div class="drawer-stub"><slot /><slot name="footer" /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-empty': { props: ['description'], template: '<div class="empty-stub">{{ description }}</div>' },
  'el-input': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-badge': { template: '<span><slot /></span>' },
  'el-checkbox': { template: '<input type="checkbox" />' },
  'el-tooltip': { template: '<span><slot /></span>' },
  'el-divider': true,
  'el-icon': { template: '<i><slot /></i>' },
}

describe('B3-9 租户用户抽屉加载失败提示', () => {
  it('已关联用户与可添加用户读取失败均显式告警，重试后恢复', async () => {
    const w = mount(TenantUserDialog, {
      props: {
        visible: false,
        tenant: { id: 1, tenantName: '测试租户' } as never,
        allUsers: [],
        loadingUsers: false,
        usersError: 'users 500',
      },
      global: { stubs, directives: { loading: {} } },
    })
    expect(w.text()).toContain('可添加用户列表加载失败：users 500')

    await w.setProps({ visible: true })
    await flushPromises()
    const fetches = w.emitted('fetch-users')!
    expect(fetches).toHaveLength(1)
    ;(fetches[0][1] as (users: unknown[], error?: string) => void)([], '关联 500')
    await flushPromises()
    expect(w.text()).toContain('已关联用户加载失败：关联 500')

    const rightAlert = w.findAll('.alert-stub').find((a) => a.text().includes('可添加用户列表加载失败'))!
    await rightAlert.find('.btn-stub').trigger('click')
    expect(w.emitted('refresh-users')).toHaveLength(1)

    const leftAlert = w.findAll('.alert-stub').find((a) => a.text().includes('已关联用户加载失败'))!
    await leftAlert.find('.btn-stub').trigger('click')
    await flushPromises()
    const nextFetches = w.emitted('fetch-users')!
    expect(nextFetches).toHaveLength(2)
    ;(nextFetches[1][1] as (users: unknown[], error?: string) => void)([], '')
    await flushPromises()
    expect(w.text()).not.toContain('已关联用户加载失败')
    w.unmount()
  })
})