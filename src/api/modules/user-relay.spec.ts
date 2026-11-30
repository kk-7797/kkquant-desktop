/**
 * user-relay.ts 用户中继管理 API 契约测试：锁定设备/Key/配对码/SM2 各分组路径与方法，
 * 守护 getRecentCalls 默认 limit=50、sm2UserOptions 可选 tenantId 等分支。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: mocks.post, put: mocks.put, delete: mocks.delete },
}))

import { userRelayApi } from './user-relay'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.put.mockReset()
  mocks.delete.mockReset()
  mocks.get.mockResolvedValue({ data: { data: {} } })
  mocks.post.mockResolvedValue({ data: { data: {} } })
  mocks.put.mockResolvedValue({ data: { data: {} } })
  mocks.delete.mockResolvedValue({ data: { data: {} } })
})

describe('设备分组', () => {
  it('listDevices 无参时 params 为空对象', async () => {
    await userRelayApi.listDevices()
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/relay/user/devices')
    expect(mocks.get.mock.calls[0][1].params).toEqual({})
  })

  it('addDevice 发 POST 并透传设备体；unbindDevice 走 DELETE /devices/{id}', async () => {
    const body = { deviceName: '办公机', broker: 'relay' }
    await userRelayApi.addDevice(body)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/relay/user/devices')
    expect(mocks.post.mock.calls[0][1]).toEqual(body)

    await userRelayApi.unbindDevice('dev-1')
    expect(mocks.delete.mock.calls[0][0]).toBe('/quant/relay/user/devices/dev-1')
  })

  it('initProvision 走 devices/init-provision 并透传账户名/备注', async () => {
    await userRelayApi.initProvision({ accountName: '主账户', remark: 'r' })
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/relay/user/devices/init-provision')
    expect(mocks.post.mock.calls[0][1]).toEqual({ accountName: '主账户', remark: 'r' })
  })
})

describe('API Key 分组', () => {
  it('createApiKey POST /api-keys；deleteApiKey DELETE /api-keys/{hash}', async () => {
    await userRelayApi.createApiKey({ name: 'k1', scope: 'trade', rateLimit: 100 })
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/relay/user/api-keys')
    expect(mocks.post.mock.calls[0][1]).toMatchObject({ name: 'k1', scope: 'trade' })

    await userRelayApi.deleteApiKey('hash-1')
    expect(mocks.delete.mock.calls[0][0]).toBe('/quant/relay/user/api-keys/hash-1')
  })
})

describe('仪表盘与配对码', () => {
  it('getRecentCalls 默认 limit=50，可被入参覆盖', async () => {
    await userRelayApi.getRecentCalls()
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/relay/user/recent-calls')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ limit: 50 })

    await userRelayApi.getRecentCalls(20)
    expect(mocks.get.mock.calls[1][1].params).toEqual({ limit: 20 })
  })

  it('confirmPendingCode 走 pending-codes/{code}/confirm POST', async () => {
    await userRelayApi.confirmPendingCode('CODE-1')
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/relay/user/pending-codes/CODE-1/confirm')
  })
})

describe('SM2 配对分组', () => {
  it('createSm2Device POST /sm2-devices；updateSm2Device PUT /sm2-devices/{id}', async () => {
    const body = { deviceId: 'dev-1', publicKey: 'pk', permissions: ['trade'], enabled: true }
    await userRelayApi.createSm2Device(body)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/relay/user/sm2-devices')
    expect(mocks.post.mock.calls[0][1]).toEqual(body)

    await userRelayApi.updateSm2Device('dev-1', { enabled: false })
    expect(mocks.put.mock.calls[0][0]).toBe('/quant/relay/user/sm2-devices/dev-1')
    expect(mocks.put.mock.calls[0][1]).toEqual({ enabled: false })
  })

  it('sm2UserOptions 传 tenantId 时带 params，不传时 tenantId 为 undefined', async () => {
    await userRelayApi.sm2UserOptions('t-1')
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/relay/user/sm2-devices/user-options')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ tenantId: 't-1' })

    await userRelayApi.sm2UserOptions()
    expect(mocks.get.mock.calls[1][1].params).toEqual({ tenantId: undefined })
  })
})
