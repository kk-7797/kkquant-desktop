import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  heartbeat: vi.fn(),
  presence: vi.fn(),
  snapshotItems: vi.fn(),
  snapshot: vi.fn(),
}))
vi.mock('@/api/modules/mobile-control', () => ({
  reportHeartbeat: mocks.heartbeat,
  reportDevicePresence: mocks.presence,
  fetchLocalStrategySnapshotItems: mocks.snapshotItems,
  reportStrategySnapshot: mocks.snapshot,
}))

async function loadAgent() {
  vi.resetModules()
  return await import('@/utils/mobile-control-agent')
}

type Agent = Awaited<ReturnType<typeof loadAgent>>

describe('mobile-control-agent 本机上报编排', () => {
  let agent: Agent

  beforeEach(async () => {
    vi.useFakeTimers()
    mocks.heartbeat.mockReset().mockResolvedValue({ status: 'online' })
    mocks.presence.mockReset().mockResolvedValue(undefined)
    mocks.snapshotItems.mockReset().mockResolvedValue([])
    mocks.snapshot.mockReset().mockResolvedValue(0)
    agent = await loadAgent()
  })

  afterEach(() => {
    agent.stopMobileControlAgent()
    vi.clearAllTimers()
    vi.useRealTimers()
  })

  it('初始状态为未运行', () => {
    expect(agent.isMobileControlAgentRunning()).toBe(false)
  })

  it('启动后立即上报一次心跳（心跳+在场）与一次快照，且重复启动不重启', async () => {
    agent.startMobileControlAgent()
    expect(agent.isMobileControlAgentRunning()).toBe(true)

    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.heartbeat).toHaveBeenCalledTimes(1)
    expect(mocks.presence).toHaveBeenCalledTimes(1)
    expect(mocks.snapshotItems).toHaveBeenCalledTimes(1)
    expect(mocks.snapshot).toHaveBeenCalledWith([])

    agent.startMobileControlAgent()
    await vi.advanceTimersByTimeAsync(0)
    expect(mocks.heartbeat).toHaveBeenCalledTimes(1)
  })

  it('按 30s 周期重复心跳、60s 周期重复快照', async () => {
    agent.startMobileControlAgent()
    await vi.advanceTimersByTimeAsync(0)

    await vi.advanceTimersByTimeAsync(30_000)
    expect(mocks.heartbeat).toHaveBeenCalledTimes(2)
    expect(mocks.presence).toHaveBeenCalledTimes(2)

    await vi.advanceTimersByTimeAsync(30_000)
    expect(mocks.heartbeat).toHaveBeenCalledTimes(3)
    expect(mocks.snapshot).toHaveBeenCalledTimes(2)
  })

  it('停止后不再触发周期上报', async () => {
    agent.startMobileControlAgent()
    await vi.advanceTimersByTimeAsync(0)

    agent.stopMobileControlAgent()
    expect(agent.isMobileControlAgentRunning()).toBe(false)

    await vi.advanceTimersByTimeAsync(90_000)
    expect(mocks.heartbeat).toHaveBeenCalledTimes(1)
    expect(mocks.snapshot).toHaveBeenCalledTimes(1)
  })

  it('心跳/快照任一失败不影响另一路，下一周期照常重试', async () => {
    mocks.heartbeat.mockRejectedValue(new Error('net'))
    mocks.snapshotItems.mockRejectedValue(new Error('snapshot fail'))
    agent.startMobileControlAgent()
    await vi.advanceTimersByTimeAsync(0)

    // 失败被吞掉，不抛错；在场心跳仍成功
    expect(mocks.presence).toHaveBeenCalledTimes(1)

    await vi.advanceTimersByTimeAsync(30_000)
    expect(mocks.heartbeat).toHaveBeenCalledTimes(2)
  })
})
