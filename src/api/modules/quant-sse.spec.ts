import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const mocks = vi.hoisted(() => ({
  platformFetch: vi.fn(),
  expireLogin: vi.fn(),
}))

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({
    isStandalone: false,
    token: 'test-token',
    expireLogin: mocks.expireLogin,
  }),
}))

vi.mock('@/utils/storage', () => ({
  secureStorage: { get: vi.fn(() => null) },
}))

vi.mock('@/config/server', () => ({
  getApiBaseUrl: () => 'http://gateway.test',
  platformFetch: mocks.platformFetch,
}))

import { quantSseConnect, quantSseDisconnect, getQuantStreamStatus } from './quant-sse'

describe('quantSse 主动连接退避预算', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    mocks.platformFetch.mockReset()
    mocks.expireLogin.mockReset()
  })

  afterEach(() => {
    quantSseDisconnect()
    vi.useRealTimers()
  })

  it('disconnect 后再次 connect，首次失败仍进入重连而不是直接 error', async () => {
    mocks.platformFetch.mockRejectedValue(new Error('offline'))

    quantSseDisconnect()
    expect(getQuantStreamStatus()).toBe('closed')

    quantSseConnect()
    await Promise.resolve()
    await Promise.resolve()

    expect(getQuantStreamStatus()).toBe('reconnecting')
    expect(mocks.platformFetch).toHaveBeenCalledTimes(1)

    // 第一次重连的退避延迟为 1000 * 2^1 = 2000ms
    vi.advanceTimersByTime(2000)
    await Promise.resolve()
    await Promise.resolve()

    expect(mocks.platformFetch).toHaveBeenCalledTimes(2)
    expect(getQuantStreamStatus()).toBe('reconnecting')
  })
})
