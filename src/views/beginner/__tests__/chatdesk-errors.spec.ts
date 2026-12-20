/**
 * 对话优先工作台：右栏账户/待拍板读取失败与驳回失败显式提示，支持重试。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'

const localApi = vi.hoisted(() => ({
  getLocalPaperSummaryTyped: vi.fn(),
  listLocalAdvice: vi.fn(),
  decideLocalAdvice: vi.fn(),
}))
vi.mock('@/api/modules/local', () => localApi)
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn(() => Promise.resolve()) }) }))
vi.mock('@/stores/chat', () => ({ useChatStore: () => ({ loading: false, setDocked: vi.fn() }) }))
vi.mock('@/composables/useAgentChat', () => ({
  useAgentChat: () => ({
    messages: [],
    input: ref(''),
    canSend: ref(false),
    renderMessage: (s: string) => s || '',
    sendQuickPrompt: vi.fn(),
    sendMessage: vi.fn(),
  }),
}))

import ChatDesk from '../ChatDesk.vue'

const stubs = { MessageFidelity: true }

describe('对话优先工作台右栏错误态', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    localApi.getLocalPaperSummaryTyped.mockResolvedValue({ cash: 1000, positions: {}, trades: 2 })
    localApi.listLocalAdvice.mockResolvedValue({ items: [] })
    localApi.decideLocalAdvice.mockResolvedValue({})
  })

  it('账户与待拍板读取失败显式提示，重试后恢复', async () => {
    localApi.getLocalPaperSummaryTyped
      .mockRejectedValueOnce(new Error('paper 500'))
      .mockResolvedValueOnce({ cash: 1000, positions: {}, trades: 2 })
    localApi.listLocalAdvice
      .mockRejectedValueOnce(new Error('advice 500'))
      .mockResolvedValueOnce({ items: [{ id: 'a1', symbol: 'SH600000', side: 'buy', qty: 100 }] })
    const w = mount(ChatDesk, { global: { stubs, directives: { permission: {} } } })
    await flushPromises()
    expect(w.text()).toContain('待拍板事项读取失败：advice 500')
    expect(w.text()).toContain('账户数据读取失败：paper 500')
    expect(w.text()).not.toContain('暂时没有需要你拍板的事')

    const adviceBox = w.findAll('.panel-error').find((el) => el.text().includes('待拍板事项读取失败'))!
    await adviceBox.find('button').trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('待拍板事项读取失败')
    expect(w.text()).not.toContain('账户数据读取失败')
    expect(w.text()).toContain('SH600000')
    expect(w.text()).toContain('1,000.00')
    w.unmount()
  })

  it('驳回归档失败保留事项并显式提示，重试成功移除', async () => {
    localApi.listLocalAdvice.mockResolvedValue({ items: [{ id: 'a1', symbol: 'SH600000', side: 'buy', qty: 100 }] })
    localApi.decideLocalAdvice
      .mockRejectedValueOnce(new Error('decide 500'))
      .mockResolvedValueOnce({})
    const w = mount(ChatDesk, { global: { stubs, directives: { permission: {} } } })
    await flushPromises()
    const dismissBtn = () => w.findAll('button').find((b) => b.text().includes('再想想'))!
    await dismissBtn().trigger('click')
    await flushPromises()
    expect(w.text()).toContain('驳回归档失败：decide 500')
    expect(w.text()).toContain('SH600000')

    await dismissBtn().trigger('click')
    await flushPromises()
    expect(w.text()).not.toContain('驳回归档失败')
    expect(w.text()).not.toContain('SH600000')
    expect(localApi.decideLocalAdvice).toHaveBeenCalledTimes(2)
    w.unmount()
  })
})