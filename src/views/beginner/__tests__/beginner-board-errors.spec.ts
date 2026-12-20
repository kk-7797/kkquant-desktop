import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const api = vi.hoisted(() => ({
  getLocalPaperCanGoLive: vi.fn(),
  listLocalAdvice: vi.fn(),
  listLocalStrategies: vi.fn(),
  getLocalPaperSummaryTyped: vi.fn(),
}))
vi.mock('@/api/modules/local', () => api)

vi.mock('@/composables/useEngineStatus', async () => {
  const { ref } = await import('vue')
  return {
    useEngineStatus: () => ({
      health: ref(null),
      trust: ref(null),
      engineOnline: ref(true),
      warming: ref(false),
      lastUpdatedAt: ref(0),
      dispose: vi.fn(),
    }),
  }
})

vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn().mockResolvedValue(undefined), replace: vi.fn().mockResolvedValue(undefined) }) }))

import BeginnerBoard from '../BeginnerBoard.vue'

describe('渐进披露看板部分失败显式提示并可重试', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localStorage.setItem('kk-onboarding-done', '1')
    sessionStorage.clear()
    api.getLocalPaperCanGoLive.mockResolvedValue({ ok: true, reasons: [] })
    api.listLocalAdvice.mockResolvedValue({ items: [] })
    api.listLocalStrategies.mockResolvedValue({ items: [] })
    api.getLocalPaperSummaryTyped.mockResolvedValue({ cash: 1000, positions: [] })
  })

  it('部分接口失败时展示具体失败项与原因，成功项照常展示；重试成功后清除告警', async () => {
    api.listLocalStrategies.mockRejectedValueOnce(new Error('strategies 500'))
    api.getLocalPaperSummaryTyped.mockRejectedValueOnce(new Error('paper 500'))
    const w = mount(BeginnerBoard)
    await flushPromises()
    expect(w.text()).toContain('部分数据读取失败')
    expect(w.text()).toContain('本机策略库（strategies 500）')
    expect(w.text()).toContain('模拟盘概览（paper 500）')
    expect(w.text()).not.toContain('待确认建议（')
    await w.find('.load-error .bk-btn').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('部分数据读取失败')
    expect(w.text()).toContain('模拟盘现金 1,000.00 元')
    w.unmount()
  })
})