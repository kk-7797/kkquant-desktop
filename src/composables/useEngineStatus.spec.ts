import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'

const health = vi.fn(async () => ({ ok: true, trader: { online: true, sessions: [1] }, market: { online: true } }))
const trust = vi.fn(async () => ({ current_level: 'L0' }))
const channels = vi.fn(async () => ({ ok: true, channels: [] }))

vi.mock('@/api/modules/local', () => ({
  getLocalHealth: () => health(),
  getLocalTrust: () => trust(),
  getLocalTradeChannels: () => channels(),
}))

describe('引擎状态单例（B5）', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.spyOn(document, 'hasFocus').mockReturnValue(true)
    health.mockClear()
    trust.mockClear()
    channels.mockClear()
  })
  afterEach(() => vi.useRealTimers())

  it('两个订阅者只起一份轮询：一个 tick 只拉一次 health/trust/channels', async () => {
    const { useEngineStatus } = await import('./useEngineStatus')
    const a = useEngineStatus()
    const b = useEngineStatus()
    await vi.advanceTimersByTimeAsync(0)
    expect(health).toHaveBeenCalledTimes(1)
    expect(trust).toHaveBeenCalledTimes(1)
    expect(channels).toHaveBeenCalledTimes(1)
    a.dispose()
    b.dispose()
  })

  it('失败时退避：连续失败后 health 调用间隔拉长', async () => {
    health.mockRejectedValue(new Error('down'))
    const { useEngineStatus } = await import('./useEngineStatus')
    const e = useEngineStatus()
    await vi.advanceTimersByTimeAsync(0)
    expect(health).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(health).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(20_000)
    expect(health).toHaveBeenCalledTimes(3)
    e.dispose()
  })

  it('检测中状态：引擎健康但交易端未建链时为 true', async () => {
    health.mockResolvedValue({ ok: true, trader: { online: false, sessions: [] }, market: { online: true } })
    const { useEngineStatus } = await import('./useEngineStatus')
    const e = useEngineStatus()
    await vi.advanceTimersByTimeAsync(0)
    expect(e.detecting.value).toBe(true)
    expect(e.channelOnline.value).toBe(false)
    e.dispose()
  })
})
