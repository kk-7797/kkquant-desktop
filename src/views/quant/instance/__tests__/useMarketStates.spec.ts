import { beforeEach, describe, expect, it, vi } from 'vitest'

const api = vi.hoisted(() => ({ getInstanceStateList: vi.fn() }))
vi.mock('@/api/modules/quant', () => api)

import { useMarketStates } from '../composables/useMarketStates'

describe('useMarketStates 读取失败显式错误', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('状态快照读取失败记录错误并清空旧状态，重试成功后清除', async () => {
    api.getInstanceStateList
      .mockResolvedValueOnce({ data: { data: [{ instanceId: 'i1', marketState: 'degraded' }] } })
      .mockRejectedValueOnce(new Error('state 500'))
      .mockResolvedValueOnce({ data: { data: [{ instanceId: 'i2', marketState: 'streaming' }] } })
    const { marketStates, marketStatesError, loadMarketStates, marketStateText } = useMarketStates()
    await loadMarketStates()
    expect(marketStates.i1).toBe('degraded')
    expect(marketStateText('i1')).toContain('行情降级')

    await loadMarketStates()
    expect(marketStatesError.value).toBe('state 500')
    expect(marketStates.i1).toBeUndefined()
    expect(marketStateText('i1')).toBe('')

    await loadMarketStates()
    expect(marketStatesError.value).toBe('')
    expect(marketStates.i2).toBe('streaming')
  })
})