import { describe, it, expect, vi, beforeEach } from 'vitest'

/**
 * 数据能力摘要的缓存口径（KKQ-IMP-DATA-002 §8）：
 * - 只读矩阵，调用 getDataCapabilities(false)，不许顺手触发探测；
 * - 60 秒内复用，多个组件并发只发一次请求；
 * - 失败不清空上一次结果，只把错误交给界面。
 */

const getCaps = vi.fn()

vi.mock('@/api/modules/data-capability', () => ({
  getDataCapabilities: (...args: unknown[]) => getCaps(...args)
}))

const payload = {
  gateEnabled: false,
  lastProbe: '2026-11-30T05:00:00Z',
  summary: { total: 18, ok: 3, degraded: 0, missing: 9, planned: 6 },
  capabilities: [
    { id: 'bar.daily', label: '日线', planned: false, status: 'ok' },
    { id: 'sector.member', label: '板块成分', planned: true, status: 'planned' }
  ],
  providers: []
}

describe('数据能力摘要缓存', () => {
  beforeEach(() => {
    vi.resetModules()
    getCaps.mockReset()
  })

  it('并发 ensure 只发一次请求，且不触发探测', async () => {
    getCaps.mockResolvedValue(payload)
    const { useCapabilitySummary } = await import('./useCapabilitySummary')
    const a = useCapabilitySummary()
    const b = useCapabilitySummary()

    await Promise.all([a.ensure(), b.ensure()])

    expect(getCaps).toHaveBeenCalledTimes(1)
    expect(getCaps).toHaveBeenCalledWith(false)
    expect(a.summary.value?.ok).toBe(3)
    expect(b.capabilities.value).toHaveLength(2)
    expect(b.statusOf('bar.daily')).toBe('ok')
  })

  it('60 秒内复用缓存；invalidate 后下一次 ensure 重取', async () => {
    getCaps.mockResolvedValue(payload)
    const { useCapabilitySummary } = await import('./useCapabilitySummary')
    const s = useCapabilitySummary()

    await s.ensure()
    await s.ensure()
    expect(getCaps).toHaveBeenCalledTimes(1)

    s.invalidate()
    await s.ensure()
    expect(getCaps).toHaveBeenCalledTimes(2)
  })

  it('refresh 强制重取；失败时保留上次结果并暴露错误', async () => {
    getCaps.mockResolvedValueOnce(payload)
    const { useCapabilitySummary } = await import('./useCapabilitySummary')
    const s = useCapabilitySummary()
    await s.ensure()

    getCaps.mockRejectedValueOnce(new Error('engine down'))
    await s.refresh()

    expect(s.summary.value?.ok).toBe(3)
    expect(s.error.value).toContain('engine down')
    expect(s.loading.value).toBe(false)
  })
})
