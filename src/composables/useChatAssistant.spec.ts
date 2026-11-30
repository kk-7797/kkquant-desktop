import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const ai = vi.hoisted(() => ({ chatAssistant: vi.fn() }))
const elMsg = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }))
vi.mock('@/api/modules/ai', () => ({ chatAssistant: ai.chatAssistant }))
vi.mock('element-plus', () => ({ ElMessage: elMsg }))

import { useChatAssistant, chatQuickPrompts } from './useChatAssistant'
import { useChatStore } from '@/stores/chat'

function setup() {
  setActivePinia(createPinia())
  localStorage.clear()
  elMsg.error.mockReset()
  elMsg.success.mockReset()
  return useChatAssistant()
}

beforeEach(() => {
  ai.chatAssistant.mockReset()
})

describe('useChatAssistant canSend', () => {
  it('空输入不可发送；有输入可发送；loading 中不可发送', () => {
    const ca = setup()
    expect(ca.canSend.value).toBe(false)
    ca.input.value = '你好'
    expect(ca.canSend.value).toBe(true)
    const store = useChatStore()
    store.loading = true
    expect(ca.canSend.value).toBe(false)
  })

  it('快捷提示常量共 4 条', () => {
    expect(chatQuickPrompts).toHaveLength(4)
  })
})

describe('useChatAssistant sendMessage', () => {
  it('成功：写入用户与助手消息，回填回复与会话 ID', async () => {
    ai.chatAssistant.mockResolvedValue({ data: { data: { message: '这是回复', sessionId: 's1' } } })
    const ca = setup()
    ca.input.value = '你好'
    await ca.sendMessage()

    const store = useChatStore()
    expect(store.messages[0].role).toBe('user')
    expect(store.messages[0].content).toBe('你好')
    expect(store.messages[1].role).toBe('assistant')
    expect(store.messages[1].content).toBe('这是回复')
    expect(store.messages[1].streaming).toBe(false)
    expect(store.sessionId).toBe('s1')
    expect(store.loading).toBe(false)
  })

  it('失败：助手消息标注错误并提示错误信息', async () => {
    ai.chatAssistant.mockRejectedValue(new Error('网络中断'))
    const ca = setup()
    ca.input.value = '你好'
    await ca.sendMessage()

    const store = useChatStore()
    const last = store.messages[store.messages.length - 1]
    expect(last.content).toBe('调用失败: 网络中断')
    expect(last.error).toBe(true)
    expect(elMsg.error).toHaveBeenCalledWith('网络中断')
    expect(store.loading).toBe(false)
  })

  it('空输入或 loading 中不发起请求', async () => {
    const ca = setup()
    await ca.sendMessage()
    expect(ai.chatAssistant).not.toHaveBeenCalled()

    ca.input.value = '在吗'
    const store = useChatStore()
    store.loading = true
    await ca.sendMessage()
    expect(ai.chatAssistant).not.toHaveBeenCalled()
  })
})

describe('useChatAssistant stopGenerating', () => {
  it('停止生成：收尾助手消息并解除 loading', () => {
    const ca = setup()
    const store = useChatStore()
    store.addMessage({ role: 'assistant', content: '进行中', streaming: true, timestamp: 1 })
    ca.stopGenerating()
    expect(store.messages[0].streaming).toBe(false)
    expect(store.loading).toBe(false)
  })
})
