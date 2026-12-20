import { beforeEach, describe, expect, it, vi } from 'vitest'

const getCaps = vi.hoisted(() => vi.fn())
const probeCaps = vi.hoisted(() => vi.fn())
const invalidate = vi.hoisted(() => vi.fn())
const elMsg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))

vi.mock('@/api/modules/data-capability', () => ({
  getDataCapabilities: (...args: unknown[]) => getCaps(...args),
  probeDataCapabilities: (...args: unknown[]) => probeCaps(...args)
}))
vi.mock('element-plus', () => ({ ElMessage: elMsg }))

import { useDataCapabilities } from './useDataCapabilities'

function capsRes(over: Record<string, unknown> = {}) {
  return {
    ok: true,
    generatedAt: '2026-12-20T00:00:00Z',
    summary: { total: 1, ok: 1, degraded: 0, missing: 0, planned: 0, error: 0, unsupported: 0, empty: 0 },
    capabilities: [],
    providers: [],
    runs: [],
    lastProbe: { id: 'r1', providerId: 'fqgate', startedAt: '', finishedAt: '', total: 1, ok: 1, failed: 0 },
    probeError: '',
    ...over
  }
}

/** 还没探测出结论：summary.ok=0 且无 lastProbe，首屏应补轮询 */
function pendingRes() {
  return capsRes({
    summary: { total: 1, ok: 0, degraded: 0, missing: 1, planned: 0 },
    lastProbe: null
  })
}

function probeRes() {
  return {
    ok: true,
    generatedAt: '2026-12-20T00:00:01Z',
    run: { id: 'p1', providerId: 'fqgate', startedAt: '', finishedAt: '', total: 4, ok: 3, failed: 1 },
    summary: { total: 4, ok: 3, degraded: 0, missing: 1, planned: 0 },
    capabilities: [{ id: 'daily.bars', status: 'ok' }],
    providers: [{ id: 'fqgate' }]
  }
}

function setup() {
  return useDataCapabilities({ invalidate })
}

beforeEach(() => {
  getCaps.mockReset()
  probeCaps.mockReset()
  invalidate.mockReset()
  elMsg.success.mockReset()
  elMsg.error.mockReset()
})

describe('useDataCapabilities', () => {
  it('初始为空态：未加载、未探测、无错误', () => {
    const s = setup()
    expect(s.caps.value).toBeNull()
    expect(s.loading.value).toBe(false)
    expect(s.probing.value).toBe(false)
    expect(s.error.value).toBe('')
  })

  it('加载成功：落矩阵、失效摘要缓存、loading 复位；已有结论不再排轮询', async () => {
    getCaps.mockResolvedValue(capsRes())
    const s = setup()
    await s.load()
    expect(getCaps).toHaveBeenCalledWith(false)
    expect(s.caps.value?.summary.ok).toBe(1)
    expect(invalidate).toHaveBeenCalledTimes(1)
    expect(s.loading.value).toBe(false)
    expect(s.error.value).toBe('')
  })

  it('加载失败：保留空矩阵、记录错误原因、loading 复位', async () => {
    getCaps.mockRejectedValue(new Error('engine down'))
    const s = setup()
    await s.load()
    expect(s.caps.value).toBeNull()
    expect(s.error.value).toContain('engine down')
    expect(s.loading.value).toBe(false)
    expect(invalidate).not.toHaveBeenCalled()
  })

  it('待探测且有重试次数时补轮询；dispose 后不再触发定时器', async () => {
    vi.useFakeTimers()
    try {
      getCaps.mockResolvedValueOnce(pendingRes()).mockResolvedValueOnce(capsRes())
      const s = setup()
      await s.load(false, 3)
      expect(getCaps).toHaveBeenCalledTimes(1)

      await vi.advanceTimersByTimeAsync(2500)
      expect(getCaps).toHaveBeenCalledTimes(2)
      expect(getCaps).toHaveBeenLastCalledWith(false)

      s.dispose()
      await vi.advanceTimersByTimeAsync(2500)
      expect(getCaps).toHaveBeenCalledTimes(2)
    } finally {
      vi.useRealTimers()
    }
  })

  it('主动探测：已有矩阵时合并探测结果、失效缓存并提示通过数', async () => {
    getCaps.mockResolvedValue(capsRes())
    probeCaps.mockResolvedValue(probeRes())
    const s = setup()
    await s.load()
    await s.reprobe()
    expect(probeCaps).toHaveBeenCalledTimes(1)
    expect(s.caps.value?.lastProbe?.ok).toBe(3)
    expect(s.caps.value?.capabilities).toHaveLength(1)
    expect(invalidate).toHaveBeenCalledTimes(2)
    expect(elMsg.success).toHaveBeenCalledWith('探测完成：3/4 项通过')
    expect(s.probing.value).toBe(false)
  })

  it('尚无矩阵时探测回退到普通加载，再用探测结果提示通过数', async () => {
    probeCaps.mockResolvedValue(probeRes())
    getCaps.mockResolvedValue(capsRes())
    const s = setup()
    await s.reprobe()
    expect(getCaps).toHaveBeenCalledWith(false)
    expect(s.caps.value?.summary.ok).toBe(1)
    expect(elMsg.success).toHaveBeenCalledWith('探测完成：3/4 项通过')
  })

  it('探测失败：提示错误、probing 复位，不抛未处理拒绝', async () => {
    getCaps.mockResolvedValue(capsRes())
    probeCaps.mockRejectedValue(new Error('probe 503'))
    const s = setup()
    await s.load()
    await s.reprobe()
    expect(elMsg.error).toHaveBeenCalledWith('探测失败：probe 503')
    expect(s.probing.value).toBe(false)
  })
})
