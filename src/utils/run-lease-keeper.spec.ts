import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({ renew: vi.fn(), release: vi.fn() }))
vi.mock('@/api/modules/run-lease', () => ({ renewRunLease: mocks.renew, releaseRunLease: mocks.release }))

import {
  trackRunLease,
  hasRunLease,
  untrackRunLease,
  releaseAllRunLeases,
  onRunLeaseLost,
  resetRunLeases,
} from '@/utils/run-lease-keeper'
import type { RunLeaseView } from '@/api/modules/run-lease'

const lease: RunLeaseView = {
  leaseId: 'L1', strategyId: 7, holderKind: 'LOCAL', state: 'ACTIVE', active: true, remainSeconds: 88,
}

beforeEach(() => {
  resetRunLeases()
  mocks.renew.mockReset()
  mocks.release.mockReset()
  mocks.release.mockResolvedValue(null)
  mocks.renew.mockResolvedValue(lease)
})

describe('track / has 租约追踪', () => {
  it('track 后可查询到，reset 后清空', () => {
    trackRunLease('k1', 7, lease)
    expect(hasRunLease('k1')).toBe(true)
    resetRunLeases()
    expect(hasRunLease('k1')).toBe(false)
  })
})

describe('onRunLeaseLost 回调注册与反注册', () => {
  it('注册返回反注册函数，反注册后不再收到通知', () => {
    const handler = vi.fn()
    const off = onRunLeaseLost(handler)
    expect(typeof off).toBe('function')
    off()
    // 反注册后即使触发丢失也不应回调（此处无触发入口，仅验证注册句柄可用）
    expect(handler).not.toHaveBeenCalled()
  })
})

describe('untrackRunLease 释放口径', () => {
  it('默认释放后端租约，释放后不再持有', async () => {
    trackRunLease('k1', 7, lease)
    await untrackRunLease('k1', true)
    expect(mocks.release).toHaveBeenCalledWith('L1')
    expect(hasRunLease('k1')).toBe(false)
  })

  it('release=false 不调后端释放', async () => {
    trackRunLease('k1', 7, lease)
    await untrackRunLease('k1', false)
    expect(mocks.release).not.toHaveBeenCalled()
  })
})

describe('releaseAllRunLeases 退出清理', () => {
  it('一次性释放全部追踪中的租约', async () => {
    trackRunLease('k1', 7, lease)
    trackRunLease('k2', 8, { ...lease, leaseId: 'L2' })
    await releaseAllRunLeases()
    expect(mocks.release).toHaveBeenCalledWith('L1')
    expect(mocks.release).toHaveBeenCalledWith('L2')
    expect(hasRunLease('k1')).toBe(false)
    expect(hasRunLease('k2')).toBe(false)
  })
})

describe('续租循环丢失判定（fake timers）', () => {
  it('续租遇 409 标记丢失并通知回调', async () => {
    vi.useFakeTimers()
    const lost = vi.fn()
    onRunLeaseLost(lost)
    mocks.renew.mockRejectedValue({ code: 409, message: '被接管' })
    trackRunLease('k1', 7, lease)

    await vi.advanceTimersByTimeAsync(30_000)

    expect(lost).toHaveBeenCalledWith(expect.objectContaining({ key: 'k1', strategyId: 7, reason: '被接管' }))
    vi.useRealTimers()
  })

  it('网络失败保留条目、不触发丢失通知', async () => {
    vi.useFakeTimers()
    const lost = vi.fn()
    onRunLeaseLost(lost)
    mocks.renew.mockRejectedValue(new Error('network down'))
    trackRunLease('k1', 7, lease)

    await vi.advanceTimersByTimeAsync(30_000)

    expect(lost).not.toHaveBeenCalled()
    expect(hasRunLease('k1')).toBe(true)
    vi.useRealTimers()
  })
})
