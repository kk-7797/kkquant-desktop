import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { usePolling, type UsePollingOptions } from './usePolling'

type PollingResult = ReturnType<typeof usePolling>

function mountUsePolling(task: () => Promise<void> | void, options: UsePollingOptions = {}) {
  let result: PollingResult
  const wrapper = mount(defineComponent({
    setup() {
      result = usePolling(task, options)
      return () => h('div')
    }
  }))
  return { wrapper, get result() { return result! } }
}

function setHidden(hidden: boolean) {
  Object.defineProperty(document, 'hidden', { configurable: true, value: hidden })
}

async function flush() {
  await Promise.resolve()
  await Promise.resolve()
}

describe('usePolling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    setHidden(false)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
    setHidden(false)
  })

  it('runs task immediately on mount when immediate=true', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: true })
    await flush()
    expect(task).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('does not run task on mount when immediate=false', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    await vi.advanceTimersByTimeAsync(0)
    expect(task).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('polls on interval', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    await vi.advanceTimersByTimeAsync(1000)
    expect(task).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(1000)
    expect(task).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('skips ticks while document is hidden', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    setHidden(true)
    await vi.advanceTimersByTimeAsync(3000)
    expect(task).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('catches up when page becomes visible again', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    await vi.advanceTimersByTimeAsync(1000)
    expect(task).toHaveBeenCalledTimes(1)
    setHidden(true)
    await vi.advanceTimersByTimeAsync(2000)
    expect(task).toHaveBeenCalledTimes(1)
    setHidden(false)
    document.dispatchEvent(new Event('visibilitychange'))
    await flush()
    expect(task).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('prevents reentry while pending', async () => {
    let resolveTask!: () => void
    const task = vi.fn(() => new Promise<void>((r) => { resolveTask = r }))
    const { wrapper, result } = mountUsePolling(task, { intervalMs: 100, immediate: true })
    expect(task).toHaveBeenCalledTimes(1)
    expect(result.pending.value).toBe(true)
    await vi.advanceTimersByTimeAsync(100)
    expect(task).toHaveBeenCalledTimes(1)
    resolveTask()
    await flush()
    expect(result.pending.value).toBe(false)
    wrapper.unmount()
  })

  it('invokes onError on task failure', async () => {
    const err = new Error('fail')
    const task = vi.fn().mockRejectedValue(err)
    const onError = vi.fn()
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: true, onError })
    await flush()
    expect(onError).toHaveBeenCalledWith(err)
    wrapper.unmount()
  })

  it('tracks consecutive failures', async () => {
    const task = vi.fn().mockRejectedValue('e')
    const { wrapper, result } = mountUsePolling(task, { intervalMs: 1000, immediate: false, backoffAfter: 3 })
    await vi.advanceTimersByTimeAsync(1000)
    expect(result.consecutiveFailures.value).toBe(1)
    await vi.advanceTimersByTimeAsync(1000)
    expect(result.consecutiveFailures.value).toBe(2)
    await vi.advanceTimersByTimeAsync(1000)
    expect(result.consecutiveFailures.value).toBe(3)
    wrapper.unmount()
  })

  it('applies backoff interval after consecutive failures', async () => {
    const task = vi.fn().mockRejectedValue('e')
    const { wrapper, result } = mountUsePolling(task, { intervalMs: 1000, immediate: false, backoffAfter: 3, maxBackoff: 3 })
    // fail 3 times → backoff multiplier 2
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(1000)
    expect(result.consecutiveFailures.value).toBe(3)
    // restart to apply new backoff interval (1000 * 2 = 2000)
    result.stop()
    result.start()
    const before = task.mock.calls.length
    await vi.advanceTimersByTimeAsync(1000)
    expect(task.mock.calls.length).toBe(before)
    await vi.advanceTimersByTimeAsync(1000)
    expect(task.mock.calls.length).toBe(before + 1)
    wrapper.unmount()
  })

  it('caps backoff at maxBackoff', async () => {
    const task = vi.fn().mockRejectedValue('e')
    const { wrapper, result } = mountUsePolling(task, { intervalMs: 1000, immediate: false, backoffAfter: 1, maxBackoff: 3 })
    // fail 3 times → backoff: 2 → 3 → 3 (capped)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(1000)
    await vi.advanceTimersByTimeAsync(1000)
    result.stop()
    result.start()
    const before = task.mock.calls.length
    await vi.advanceTimersByTimeAsync(2000)
    expect(task.mock.calls.length).toBe(before)
    await vi.advanceTimersByTimeAsync(1000)
    expect(task.mock.calls.length).toBe(before + 1)
    wrapper.unmount()
  })

  it('resets backoff on success', async () => {
    let fail = true
    const task = vi.fn(() => (fail ? Promise.reject('e') : Promise.resolve()))
    const { wrapper, result } = mountUsePolling(task, { intervalMs: 1000, immediate: false, backoffAfter: 1 })
    await vi.advanceTimersByTimeAsync(1000)
    expect(result.consecutiveFailures.value).toBe(1)
    result.stop()
    result.start()
    fail = false
    await vi.advanceTimersByTimeAsync(2000)
    expect(result.consecutiveFailures.value).toBe(0)
    // backoff reset → interval back to 1000
    result.stop()
    result.start()
    const before = task.mock.calls.length
    await vi.advanceTimersByTimeAsync(1000)
    expect(task.mock.calls.length).toBe(before + 1)
    wrapper.unmount()
  })

  it('refresh resets backoff and runs immediately', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const { wrapper, result } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    await result.refresh()
    expect(task).toHaveBeenCalledTimes(1)
    expect(result.consecutiveFailures.value).toBe(0)
    wrapper.unmount()
  })

  it('start/stop controls polling', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const { wrapper, result } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    result.stop()
    await vi.advanceTimersByTimeAsync(3000)
    expect(task).not.toHaveBeenCalled()
    result.start()
    await vi.advanceTimersByTimeAsync(1000)
    expect(task).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('registers visibilitychange listener on mount', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const addSpy = vi.spyOn(document, 'addEventListener')
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    expect(addSpy).toHaveBeenCalledWith('visibilitychange', expect.any(Function))
    wrapper.unmount()
  })

  it('cleans up interval and listener on unmount', async () => {
    const task = vi.fn().mockResolvedValue(undefined)
    const removeSpy = vi.spyOn(document, 'removeEventListener')
    const { wrapper } = mountUsePolling(task, { intervalMs: 1000, immediate: false })
    wrapper.unmount()
    expect(removeSpy).toHaveBeenCalledWith('visibilitychange', expect.any(Function))
    const before = task.mock.calls.length
    vi.advanceTimersByTime(5000)
    expect(task.mock.calls.length).toBe(before)
  })
})
