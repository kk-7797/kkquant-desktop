/**
 * run-lease.ts 运行租约 API 契约测试：锁定 acquire/renew/release/status 的路径、方法、
 * body/params 与默认口径（LOCAL 持有者补设备 ID、CLOUD 不带 deviceId、默认 TTL=90、
 * leaseId 编码、响应 unwrap data.data 归一为 null），并守护纯展示函数 holderLabel 的分支文案。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  desktopId: vi.fn(),
}))

vi.mock('@/api/base', () => ({ default: { get: mocks.get, post: mocks.post } }))
vi.mock('./mobile-control', () => ({ getDesktopId: mocks.desktopId }))

import {
  acquireRunLease,
  getRunLeaseStatus,
  holderLabel,
  releaseRunLease,
  renewRunLease,
} from './run-lease'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.desktopId.mockReset()
  mocks.desktopId.mockReturnValue('fixed-desktop-id-12345')
  mocks.post.mockResolvedValue({ data: { data: null } })
  mocks.get.mockResolvedValue({ data: { data: null } })
})

describe('acquireRunLease 抢租约', () => {
  it('LOCAL 默认补设备 ID（取桌面 ID），TTL 默认 90，返回 unwrap 后的租约', async () => {
    const lease = { leaseId: 'L1', active: true, remainSeconds: 88 }
    mocks.post.mockResolvedValue({ data: { data: lease } })
    const result = await acquireRunLease(7)
    expect(mocks.post).toHaveBeenCalledWith('/quant/run-lease/acquire', {
      strategyId: 7,
      holderKind: 'LOCAL',
      deviceId: 'fixed-desktop-id-12345',
      ttlSeconds: 90,
    })
    expect(result).toEqual(lease)
  })

  it('CLOUD 持有者不带 deviceId，显式 ttl 透传', async () => {
    await acquireRunLease(7, { holderKind: 'CLOUD', deviceId: 'ignored', ttlSeconds: 120 })
    const body = mocks.post.mock.calls[0][1]
    expect(body.holderKind).toBe('CLOUD')
    expect(body.deviceId).toBeUndefined()
    expect(body.ttlSeconds).toBe(120)
    expect(mocks.desktopId).not.toHaveBeenCalled()
  })

  it('LOCAL 显式 deviceId 优先于桌面 ID，不再调用 getDesktopId', async () => {
    await acquireRunLease(7, { deviceId: 'explicit-9' })
    expect(mocks.post.mock.calls[0][1].deviceId).toBe('explicit-9')
    expect(mocks.desktopId).not.toHaveBeenCalled()
  })

  it('响应缺少 data.data 时归一为 null', async () => {
    mocks.post.mockResolvedValue({ data: { code: 200 } })
    expect(await acquireRunLease(7)).toBeNull()
  })
})

describe('renewRunLease 续租', () => {
  it('走 leaseId/renew POST，TTL 默认 90', async () => {
    await renewRunLease('lease-abc')
    expect(mocks.post).toHaveBeenCalledWith('/quant/run-lease/lease-abc/renew', { ttlSeconds: 90 })
  })

  it('leaseId 特殊字符做 URL 编码，显式 ttl 透传', async () => {
    await renewRunLease('a b/c?1', 60)
    expect(mocks.post.mock.calls[0][0]).toBe(`/quant/run-lease/${encodeURIComponent('a b/c?1')}/renew`)
    expect(mocks.post.mock.calls[0][1]).toEqual({ ttlSeconds: 60 })
  })
})

describe('releaseRunLease 释放', () => {
  it('走编码后的 leaseId/release POST，无 body', async () => {
    await releaseRunLease('x y')
    expect(mocks.post.mock.calls[0][0]).toBe(`/quant/run-lease/${encodeURIComponent('x y')}/release`)
    expect(mocks.post.mock.calls[0]).toHaveLength(1)
  })
})

describe('getRunLeaseStatus 查询归属', () => {
  it('GET status 并带 strategyId 参数', async () => {
    const lease = { leaseId: 'L2', active: false, remainSeconds: 0 }
    mocks.get.mockResolvedValue({ data: { data: lease } })
    const result = await getRunLeaseStatus(11)
    expect(mocks.get).toHaveBeenCalledWith('/quant/run-lease/status', { params: { strategyId: 11 } })
    expect(result).toEqual(lease)
  })
})

describe('holderLabel 持有方展示名', () => {
  it('无租约或非活跃返回「无运行方」', () => {
    expect(holderLabel(null)).toBe('无运行方')
    expect(holderLabel({ leaseId: 'x', strategyId: 1, holderKind: 'LOCAL', state: 'RELEASED', active: false, remainSeconds: 0 })).toBe('无运行方')
  })

  it('CLOUD 活跃返回「云端 runner」', () => {
    expect(holderLabel({ leaseId: 'x', strategyId: 1, holderKind: 'CLOUD', state: 'ACTIVE', active: true, remainSeconds: 10 })).toBe('云端 runner')
  })

  it('LOCAL 活跃带设备 ID 时展示前 8 位', () => {
    const label = holderLabel({
      leaseId: 'x', strategyId: 1, holderKind: 'LOCAL', state: 'ACTIVE', active: true,
      holderDeviceId: 'fixed-desktop-id-12345', remainSeconds: 10,
    })
    expect(label).toBe('本机（设备 fixed-de）')
  })

  it('LOCAL 活跃无设备 ID 时仅返回「本机」', () => {
    expect(holderLabel({ leaseId: 'x', strategyId: 1, holderKind: 'LOCAL', state: 'ACTIVE', active: true, remainSeconds: 10 })).toBe('本机')
  })
})
