import { describe, expect, it, vi, beforeEach } from 'vitest'
import { useSignalDrawer } from '../composables/useSignalDrawer'

// 可控的历史 trace 请求：用 deferred 手动决定何时 resolve，模拟"慢响应"
type Deferred<T> = { promise: Promise<T>; resolve: (v: T) => void; reject: (e: unknown) => void }
function deferred<T>(): Deferred<T> {
  let resolve!: (v: T) => void
  let reject!: (e: unknown) => void
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej })
  return { promise, resolve, reject }
}

const { getTrace } = vi.hoisted(() => ({ getTrace: vi.fn() }))
vi.mock('@/api/modules/quant', () => ({
  getInstanceTrace: (...args: unknown[]) => getTrace(...args),
}))
vi.mock('@/api/modules/quant-sse', () => ({
  onOrderFilled: () => () => {},
}))
vi.mock('@/composables/useQuantStream', () => ({
  useQuantStream: () => ({}),
}))

interface FakeStream {
  subscribeRealtimeTrace: ReturnType<typeof vi.fn>
  subscribeRealtimeSignal: ReturnType<typeof vi.fn>
}
function fakeStream(): FakeStream {
  return {
    subscribeRealtimeTrace: vi.fn(() => vi.fn()),
    subscribeRealtimeSignal: vi.fn(() => vi.fn()),
  }
}
const inst = (id: string) => ({ instanceId: id }) as never

describe('useSignalDrawer 打开代次保护', () => {
  beforeEach(() => {
    getTrace.mockReset()
    getTrace.mockResolvedValue({ data: [] })
  })

  it('切实例后，旧请求的历史 trace 不写入新抽屉', async () => {
    const slowA = deferred<{ data: unknown[] }>()
    getTrace.mockImplementation((id: string) => id === 'A' ? slowA.promise : Promise.resolve({ data: [] }))
    const stream = fakeStream()
    const drawer = useSignalDrawer(stream as never)

    // 打开 A（历史请求挂起），随即打开 B
    const openA = drawer.openSignalDrawer(inst('A'))
    const openB = drawer.openSignalDrawer(inst('B'))
    await openB
    slowA.resolve({ data: [{ signalId: 'stale', stage: 'SIGNAL_GENERATED' }] })
    await openA

    // A 的过期结果必须被丢弃；B 的订阅仍正常注册
    expect(drawer.drawerTraces.some((t) => t.signalId === 'stale')).toBe(false)
    expect(stream.subscribeRealtimeSignal).toHaveBeenCalledTimes(1)
    expect(stream.subscribeRealtimeSignal).toHaveBeenCalledWith('B', expect.any(Function))
  })

  it('打开期间关闭抽屉后，历史请求返回也不再注册订阅（无泄漏）', async () => {
    const slow = deferred<{ data: unknown[] }>()
    getTrace.mockReturnValue(slow.promise)
    const stream = fakeStream()
    const drawer = useSignalDrawer(stream as never)

    const opening = drawer.openSignalDrawer(inst('A'))
    drawer.closeSignalDrawer() // 关闭：openSeq 自增，在途 open 失效
    slow.resolve({ data: [{ signalId: 'x', stage: 'SIGNAL_GENERATED' }] })
    await opening

    expect(drawer.drawerTraces.length).toBe(0)
    expect(stream.subscribeRealtimeTrace).not.toHaveBeenCalled()
    expect(stream.subscribeRealtimeSignal).not.toHaveBeenCalled()
  })

  it('历史 trace 读取失败清空旧数据并记录错误，重试成功后恢复', async () => {
    getTrace.mockRejectedValueOnce(new Error('trace 500'))
    const stream = fakeStream()
    const drawer = useSignalDrawer(stream as never)

    await drawer.openSignalDrawer(inst('A'))
    expect(drawer.drawerTraceError.value).toBe('trace 500')
    expect(drawer.drawerTraces.length).toBe(0)
    // 失败不影响实时信号订阅
    expect(stream.subscribeRealtimeSignal).toHaveBeenCalledTimes(1)

    getTrace.mockResolvedValueOnce({ data: [{ signalId: 's1', stage: 'SIGNAL_GENERATED' }] })
    await drawer.reloadDrawerTrace()
    expect(drawer.drawerTraceError.value).toBe('')
    expect(drawer.drawerTraces).toHaveLength(1)

    // 再次失败时清空旧 trace，避免把过期追踪当成本次结果
    getTrace.mockRejectedValueOnce(new Error('trace 502'))
    await drawer.reloadDrawerTrace()
    expect(drawer.drawerTraceError.value).toBe('trace 502')
    expect(drawer.drawerTraces).toHaveLength(0)
  })
})
