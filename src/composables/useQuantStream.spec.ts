import { describe, it, expect, vi, beforeEach } from 'vitest'

const mocks = vi.hoisted(() => ({
  connect: vi.fn(),
  disconnect: vi.fn(),
  getStatus: vi.fn(() => 'idle'),
  sub: vi.fn(() => () => {}),
}))

vi.mock('@/api/modules/quant-sse', () => {
  const mod: Record<string, unknown> = {
    quantSseConnect: mocks.connect,
    quantSseDisconnect: mocks.disconnect,
    getQuantStreamStatus: mocks.getStatus,
  }
  for (const name of [
    'onBacktestProgress',
    'onBacktestSignal',
    'onBacktestComplete',
    'onRealtimeSignal',
    'subscribeRealtimeTrace',
    'subscribeRealtimeTestStatus',
    'onInstanceStatus',
    'onInstanceHeartbeat',
    'onOrderFilled',
    'onMarketBar',
    'onDatasourceHealth',
    'onQuantStreamError',
    'onQuantStreamStatusChange',
  ]) {
    mod[name] = mocks.sub
  }
  return mod
})

vi.mock('vue', async () => {
  const actual = await vi.importActual<typeof import('vue')>('vue')
  return { ...actual, onMounted: vi.fn(), onUnmounted: vi.fn() }
})

type UseQuantStream = typeof import('./useQuantStream').useQuantStream
let useQuantStream: UseQuantStream

beforeEach(async () => {
  vi.resetModules()
  vi.clearAllMocks()
  mocks.getStatus.mockReturnValue('idle')
  ;({ useQuantStream } = await import('./useQuantStream'))
})

describe('useQuantStream 多实例连接所有权', () => {
  it('一个实例卸载不切断其他实例的连接，最后一个卸载才断开', () => {
    const a = useQuantStream({ autoConnect: true })
    const b = useQuantStream({ autoConnect: true })
    expect(mocks.connect).toHaveBeenCalledTimes(2)
    expect(mocks.disconnect).not.toHaveBeenCalled()

    a.destroy()
    expect(mocks.disconnect).not.toHaveBeenCalled()

    b.destroy()
    expect(mocks.disconnect).toHaveBeenCalledTimes(1)
  })

  it('autoConnect=false 的实例销毁不影响已有连接', () => {
    const a = useQuantStream({ autoConnect: true })
    const b = useQuantStream({ autoConnect: false })

    b.destroy()
    expect(mocks.disconnect).not.toHaveBeenCalled()

    a.destroy()
    expect(mocks.disconnect).toHaveBeenCalledTimes(1)
  })

  it('手动 disconnect 时其他所有者仍保留连接', () => {
    const a = useQuantStream({ autoConnect: true })
    const b = useQuantStream({ autoConnect: true })

    a.disconnect()
    expect(mocks.disconnect).not.toHaveBeenCalled()

    b.disconnect()
    expect(mocks.disconnect).toHaveBeenCalledTimes(1)
  })
})
