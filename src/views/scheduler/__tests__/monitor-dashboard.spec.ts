/**
 * 调度域监控面板三态（B3-9）：三路监控互不牵连，单项失败显式展示原因并可重试，
 * 不再因 Promise.all 任一项失败而抛未处理拒绝或清空其它成功卡片。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getCacheMonitor: vi.fn(),
  getServerMonitor: vi.fn(),
  getDbMonitor: vi.fn(),
}))
vi.mock('@/api/modules/monitor', () => api)

import MonitorDashboard from '../monitor-dashboard/index.vue'

const stubs = {
  TitleArea: { template: '<header class="title-stub" />' },
  'el-card': { template: '<section class="card-stub"><slot name="header" /><slot /></section>' },
  'el-row': { template: '<div><slot /></div>' },
  'el-col': { template: '<div><slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
  'el-progress': true,
  'el-table': { template: '<div><slot /></div>' },
  'el-table-column': true,
  'el-empty': true,
}

function mountPage() {
  return mount(MonitorDashboard, { global: { stubs, directives: { loading: {} } } })
}

describe('调度监控面板加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('仅 Redis 缓存失败时其它卡片照常展示，失败卡片显式提示并可单独重试', async () => {
    api.getCacheMonitor
      .mockRejectedValueOnce(new Error('redis 500'))
      .mockResolvedValueOnce({ data: { data: { redis_version: '7.2.0', connected_clients: 3 } } })
    api.getServerMonitor.mockResolvedValue({ data: { data: { os: { computerName: 'node-1' } } } })
    api.getDbMonitor.mockResolvedValue({ data: { data: { pool: { activeCount: 2 } } } })
    const w = mountPage()
    await flushPromises()
    expect(w.text()).toContain('Redis 缓存加载失败：redis 500')
    expect(w.text()).toContain('node-1')
    expect(w.text()).toContain('2')
    await w.find('.alert-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('Redis 缓存加载失败')
    expect(w.text()).toContain('7.2.0')
    expect(api.getServerMonitor).toHaveBeenCalledTimes(1)
    w.unmount()
  })

  it('三路全部失败时不抛未处理异常，三张卡片分别展示失败原因', async () => {
    api.getCacheMonitor.mockRejectedValueOnce(new Error('c down'))
    api.getServerMonitor.mockRejectedValueOnce(new Error('s down'))
    api.getDbMonitor.mockRejectedValueOnce(new Error('d down'))
    const w = mountPage()
    await flushPromises()
    expect(w.text()).toContain('Redis 缓存加载失败：c down')
    expect(w.text()).toContain('服务器/JVM 加载失败：s down')
    expect(w.text()).toContain('数据库连接池加载失败：d down')
    expect(w.findAll('.alert-stub .btn-stub')).toHaveLength(3)
    w.unmount()
  })
})