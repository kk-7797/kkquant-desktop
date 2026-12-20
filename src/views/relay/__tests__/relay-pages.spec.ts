/**
 * Relay 域六页三态（B3-9）：加载失败展示可重试错误块，重试后恢复。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  listApiKeys: vi.fn(),
  createApiKey: vi.fn(),
  pushApiKeyToJava: vi.fn(),
  deleteApiKey: vi.fn(),
  getConfig: vi.fn(),
  getDashboard: vi.fn(),
  getRecentCalls: vi.fn(),
  listDevices: vi.fn(),
  addDevice: vi.fn(),
  generateKeypair: vi.fn(),
  unbindDevice: vi.fn(),
  listPendingCodes: vi.fn(),
  confirmPendingCode: vi.fn(),
  revokePendingCode: vi.fn(),
  listSm2Devices: vi.fn(),
  createSm2Device: vi.fn(),
  updateSm2Device: vi.fn(),
  deleteSm2Device: vi.fn(),
  getSm2ServerPubkey: vi.fn(),
  sm2TenantOptions: vi.fn(),
  sm2UserOptions: vi.fn(),
}))
vi.mock('@/api/modules/user-relay', () => ({ userRelayApi: api }))

const message = vi.hoisted(() => ({ success: vi.fn(), warning: vi.fn(), error: vi.fn() }))
vi.mock('element-plus/es/components/message/index', () => ({ default: message }))

vi.mock('@/stores/user', () => ({ useUserStore: () => ({ permissions: [] }) }))

import ApiKeys from '../ApiKeys.vue'
import Config from '../Config.vue'
import Dashboard from '../Dashboard.vue'
import Devices from '../Devices.vue'
import PendingCodes from '../PendingCodes.vue'
import Sm2Devices from '../Sm2Devices.vue'

const stubs = {
  TitleArea: { props: ['title'], template: '<header class="title-stub">{{ title }}</header>' },
  DataTable: {
    props: ['data', 'loading'],
    template: '<div class="table-stub" :data-count="(data || []).length"><slot /></div>',
  },
  StateBlock: {
    props: ['type', 'title'],
    template: '<div class="state-stub" :data-type="type">{{ title }}<slot /></div>',
  },
  BrokerSelect: true,
  'el-card': { template: '<section class="el-card-stub"><slot name="header" /><slot /></section>' },
  'el-row': { template: '<div class="row-stub"><slot /></div>' },
  'el-col': { template: '<div class="col-stub"><slot /></div>' },
  'el-button': { emits: ['click'], template: '<button class="btn-stub" @click="$emit(\'click\')"><slot /></button>' },
  'el-table-column': true,
  'el-tag': { template: '<span><slot /></span>' },
  'el-input': true,
  'el-input-number': true,
  'el-select': true,
  'el-option': true,
  'el-switch': true,
  'el-popconfirm': { template: '<span><slot name="reference" /></span>' },
  'el-dialog': { template: '<div class="dialog-stub"><slot /></div>' },
  'el-form': { template: '<form><slot /></form>' },
  'el-form-item': { template: '<div><slot /></div>' },
  'el-alert': { props: ['title'], template: '<div class="alert-stub">{{ title }}<slot /></div>' },
  'el-descriptions': { template: '<div><slot /></div>' },
  'el-descriptions-item': { props: ['label'], template: '<div><slot /></div>' },
  'el-pagination': true,
  'el-divider': true,
  'el-empty': true,
}

const mountPage = (comp: unknown) => mount(comp as never, { global: { stubs, directives: { loading: {}, permission: {} } } })

describe('Relay 域六页加载失败可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('API Key：失败展示错误块，重试后恢复列表', async () => {
    api.listApiKeys
      .mockRejectedValueOnce(new Error('key api down'))
      .mockResolvedValueOnce([{ name: '生产', keyId: 'k1', keyHash: 'h1' }])
    const w = mountPage(ApiKeys)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('API Key 列表加载失败：key api down')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('配置管理：失败展示错误块，重试后恢复配置', async () => {
    api.getConfig
      .mockRejectedValueOnce(new Error('config timeout'))
      .mockResolvedValueOnce({ relayBaseUrl: 'https://relay.example', apiKeyConfigured: true, javaSyncEnabled: true, deviceId: 'device-123456789' })
    const w = mountPage(Config)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('配置加载失败：config timeout')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.text()).toContain('https://relay.example')
    w.unmount()
  })

  it('中继概览：概览与最近调用分别展示错误块并可重试', async () => {
    api.getDashboard
      .mockRejectedValueOnce(new Error('dash 500'))
      .mockResolvedValueOnce({ deviceTotal: 3, deviceOnline: 2 })
    api.getRecentCalls
      .mockRejectedValueOnce(new Error('calls 500'))
      .mockRejectedValueOnce(new Error('calls 500'))
      .mockResolvedValueOnce({ calls: [{ callId: 'c1' }], total: 1 })
    const w = mountPage(Dashboard)
    await flushPromises()
    const blocks = w.findAll('.state-stub')
    expect(blocks).toHaveLength(2)
    expect(w.text()).toContain('概览加载失败：dash 500')
    expect(w.text()).toContain('最近调用加载失败：calls 500')
    for (const b of blocks) await b.find('.btn-stub').trigger('click')
    await flushPromises()
    expect(w.findAll('.state-stub')).toHaveLength(0)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    expect(w.text()).toContain('设备总数')
    w.unmount()
  })

  it('设备管理：失败展示错误块，重试后恢复列表', async () => {
    api.listDevices
      .mockRejectedValueOnce(new Error('devices 500'))
      .mockResolvedValueOnce({ devices: [{ deviceId: 'd1' }], total: 1 })
    const w = mountPage(Devices)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('设备列表加载失败：devices 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('设备配对：失败展示错误块，重试后恢复列表', async () => {
    const future = Math.floor(Date.now() / 1000) + 300
    api.listPendingCodes
      .mockRejectedValueOnce(new Error('pending 500'))
      .mockResolvedValueOnce({ pendingCodes: [{ provisioningCode: '123456', provisioningExp: future }] })
    const w = mountPage(PendingCodes)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('配对码列表加载失败：pending 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })

  it('SM2 配对记录：失败展示错误块，重试后恢复列表', async () => {
    api.getSm2ServerPubkey.mockResolvedValue({ serverPubkey: 'PUB' })
    api.sm2TenantOptions.mockResolvedValue({ options: [] })
    api.listSm2Devices
      .mockRejectedValueOnce(new Error('sm2 500'))
      .mockResolvedValueOnce({ devices: [{ deviceId: 'd-sm2' }], total: 1 })
    const w = mountPage(Sm2Devices)
    await flushPromises()
    expect(w.find('.state-stub').attributes('data-type')).toBe('error')
    expect(w.text()).toContain('SM2 配对记录加载失败：sm2 500')
    await w.find('.state-stub .btn-stub').trigger('click')
    await flushPromises()
    expect(w.find('.state-stub').exists()).toBe(false)
    expect(w.find('.table-stub').attributes('data-count')).toBe('1')
    w.unmount()
  })
})