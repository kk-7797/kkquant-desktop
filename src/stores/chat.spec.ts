import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useChatStore } from './chat'

function setup() {
  setActivePinia(createPinia())
  return useChatStore()
}

beforeEach(() => {
  localStorage.clear()
})

describe('chat store 可见性与注入', () => {
  it('初始为隐藏', () => {
    const store = setup()
    expect(store.visible).toBe(false)
  })

  it('open 置可见并清零未读；close 隐藏；toggle 往返', () => {
    const store = setup()
    store.open()
    expect(store.visible).toBe(true)
    store.close()
    expect(store.visible).toBe(false)
    store.toggle()
    expect(store.visible).toBe(true)
    store.toggle()
    expect(store.visible).toBe(false)
  })

  it('injectPrompt 写入待发词并打开面板；空词不注入', () => {
    const store = setup()
    store.injectPrompt('帮我看下持仓')
    expect(store.pendingPrompt).toBe('帮我看下持仓')
    expect(store.visible).toBe(true)

    const store2 = setup()
    store2.injectPrompt('')
    expect(store2.pendingPrompt).toBe('')
  })
})

describe('chat store 停靠偏好', () => {
  it('setDocked 持久化偏好，停靠时清未读', () => {
    const store = setup()
    store.setDocked(true)
    expect(store.docked).toBe(true)
    expect(localStorage.getItem('ai_chat_dock_state')).toBe('1')
    expect(store.visible).toBe(true)
    expect(store.unreadCount).toBe(0)

    store.setDocked(false)
    expect(store.docked).toBe(false)
    expect(localStorage.getItem('ai_chat_dock_state')).toBe('0')
  })
})

describe('chat store 消息与未读', () => {
  it('隐藏时 assistant 消息累计未读；open 清零；可见态新增不累计', () => {
    const store = setup()
    store.addMessage({ role: 'user', content: 'hi', timestamp: 1 })
    expect(store.unreadCount).toBe(0)

    store.addMessage({ role: 'assistant', content: 'a', timestamp: 2 })
    expect(store.unreadCount).toBe(1)

    store.open()
    expect(store.unreadCount).toBe(0)
    store.addMessage({ role: 'assistant', content: 'b', timestamp: 3 })
    store.addMessage({ role: 'tool', content: 'tool', toolName: 'x', timestamp: 4 })
    expect(store.unreadCount).toBe(0)
  })

  it('resetSession 原地清空并保持数组引用不变', () => {
    const store = setup()
    store.addMessage({ role: 'user', content: 'x', timestamp: 1 })
    store.sessionId = 's-1'
    const arr = store.messages
    store.resetSession()
    expect(store.messages).toBe(arr)
    expect(store.messages).toHaveLength(0)
    expect(store.sessionId).toBe('')
    expect(store.loading).toBe(false)
  })
})

describe('chat store 用量累计', () => {
  it('addUsage 累加 Token 并更新最近模型；无模型不覆盖', () => {
    const store = setup()
    store.addUsage({ promptTokens: 10, completionTokens: 5, model: 'gpt-x' })
    expect(store.usage.promptTokens).toBe(10)
    expect(store.usage.completionTokens).toBe(5)
    expect(store.lastModel).toBe('gpt-x')

    store.addUsage({ promptTokens: 7, completionTokens: 3 })
    expect(store.usage.promptTokens).toBe(17)
    expect(store.usage.completionTokens).toBe(8)
    expect(store.lastModel).toBe('gpt-x')
  })
})

describe('chat store 消息内容更新', () => {
  it('流式 assistant 增量追加，非流式不追加', () => {
    const store = setup()
    store.addMessage({ role: 'assistant', content: '开', streaming: true, timestamp: 1 })
    store.updateLastAssistantContent('仓')
    expect(store.messages[0].content).toBe('开仓')

    store.finishLastAssistant()
    store.updateLastAssistantContent('不应追加')
    expect(store.messages[0].content).toBe('开仓')
  })

  it('setLastAssistantContent 整段覆盖最后一条 assistant', () => {
    const store = setup()
    store.addMessage({ role: 'assistant', content: '旧', timestamp: 1 })
    store.setLastAssistantContent('新整段')
    expect(store.messages[0].content).toBe('新整段')
  })

  it('tool 消息就地更新；遇 assistant 后更早的 tool 不再被更新', () => {
    const store = setup()
    store.addMessage({ role: 'user', content: 'u', timestamp: 1 })
    store.addMessage({ role: 'tool', content: '调用中', toolName: 'calc', timestamp: 2 })
    store.updateLastTool('结果', true)
    expect(store.messages[1].content).toBe('结果')
    expect(store.messages[1].streaming).toBe(false)

    const store2 = setup()
    store2.addMessage({ role: 'tool', content: 't1', timestamp: 1 })
    store2.addMessage({ role: 'assistant', content: 'a', timestamp: 2 })
    store2.updateLastTool('不应命中 tool')
    expect(store2.messages[0].content).toBe('t1')
  })
})

describe('chat store 窗口位置与尺寸', () => {
  it('setPosition/setSize 写入；resetPosition 回默认', () => {
    const store = setup()
    store.setPosition({ x: 100, y: 200 })
    expect(store.position).toEqual({ x: 100, y: 200 })
    store.setSize({ width: 500, height: 700 })
    expect(store.size).toEqual({ width: 500, height: 700 })
    store.resetPosition()
    expect(store.position).toEqual({ x: -1, y: -1 })
  })
})
