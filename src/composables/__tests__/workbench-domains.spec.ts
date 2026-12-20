import { beforeEach, describe, expect, it, vi } from 'vitest'
import { computed, ref } from 'vue'

const mocks = vi.hoisted(() => ({
  listLocalRuns: vi.fn(),
  getLocalChannelAccount: vi.fn(),
}))

vi.mock('@/api/modules/local', () => ({
  listLocalRuns: (...a: unknown[]) => mocks.listLocalRuns(...a),
  getLocalChannelAccount: (...a: unknown[]) => mocks.getLocalChannelAccount(...a),
}))
vi.mock('@/utils/live-channel', () => ({ resolveLiveChannel: () => 'fqgate' }))
vi.mock('@/utils/channel-label', () => ({ channelLabelText: () => 'FQGate' }))

import { useWorkbenchRuns } from '../useWorkbenchRuns'
import { useWorkbenchLive } from '../useWorkbenchLive'

beforeEach(() => {
  vi.clearAllMocks()
})

describe('Workbench 数据域 composable', () => {
  it('loadRuns 丢弃过期代次响应，当前代次才落 runs/runsError', async () => {
    const isLive = ref(false)
    mocks.listLocalRuns.mockResolvedValue({ items: [{ id: 'r1', mode: 'sim', status: 'running' }] })
    let current = false
    const runsDomain = useWorkbenchRuns({ isLive: computed(() => isLive.value), isCurrent: () => current })

    await runsDomain.loadRuns(1)
    expect(runsDomain.runs.value).toEqual([])

    current = true
    await runsDomain.loadRuns(2)
    expect((runsDomain.runs.value as unknown as Array<{ id: string }>)[0].id).toBe('r1')
    expect(runsDomain.runsError.value).toBe('')
  })

  it('模拟模式 loadLiveAccount 不发请求并清空账户；实盘才按运行通道读取', async () => {
    const isLive = ref(false)
    const runs = ref([] as never)
    const live = useWorkbenchLive({ isLive: computed(() => isLive.value), runs, isCurrent: () => true })
    await live.loadLiveAccount(1)
    expect(mocks.getLocalChannelAccount).not.toHaveBeenCalled()
    expect(live.liveAccount.value).toBeNull()

    isLive.value = true
    mocks.getLocalChannelAccount.mockResolvedValue({
      ok: true,
      channel: 'fqgate',
      account: { totalAsset: 123456, availableAmount: 1000, positions: [] },
    })
    await live.loadLiveAccount(2)
    expect(mocks.getLocalChannelAccount).toHaveBeenCalledWith('fqgate')
    expect(live.liveField('totalAsset')).toBe(123456)
    expect(live.liveChannelLabel.value).toBe('FQGate')
  })
})