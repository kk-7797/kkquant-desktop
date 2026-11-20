/**
 * 策略智能体「新会话 / 重置」回归测试（2026-11-18 用户报"新会话 重置不能使用"）。
 *
 * 根因：Pinia 的 setup store 会把 ref 解包成裸值，`useAgentChat()` 在组件 setup 期
 * 把 `store.messages` 固定成一个数组对象抛给模板。`resetSession()` 里写
 * `messages.value = []` 是**换了一个新数组**，模板和 `watch(() => chat.messages.length)`
 * 仍指着旧的，于是点「新会话」后旧消息原样留在面板里 —— 现象就是按钮没生效。
 *
 * 这里锁住两条契约：
 * 1. 重置必须原地清空（引用不变），组件早先拿到的数组也要跟着变空；
 * 2. 重置必须把 loading 归零，否则「新会话」按钮会一直处于禁用态。
 */
import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useChatStore } from '@/stores/chat'

describe('策略智能体 · 新会话重置', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
  })

  it('重置后，组件 setup 期捕获的 messages 引用也应为空（不能换成新数组）', () => {
    const store = useChatStore()
    // 模拟 useAgentChat() 的返回：messages 就是这个数组对象本身
    const capturedByComponent = store.messages

    store.addMessage({ role: 'user', content: '写一个均线策略', timestamp: 1 })
    store.addMessage({ role: 'assistant', content: '好的', streaming: true, timestamp: 2 })
    store.sessionId = 'sess-abc12345'
    expect(capturedByComponent.length).toBe(2)

    store.resetSession()

    // 修复前这里会是 2：界面因此看起来"没重置"
    expect(capturedByComponent.length).toBe(0)
    expect(capturedByComponent).toBe(store.messages)
    expect(store.messages.length).toBe(0)
    expect(store.sessionId).toBe('')
  })

  it('重置会把 loading 归零，避免「新会话」按钮永久禁用', () => {
    const store = useChatStore()
    store.loading = true
    store.resetSession()
    expect(store.loading).toBe(false)
  })

  it('重置不清掉窗口位置/停靠偏好（只重置会话）', () => {
    const store = useChatStore()
    store.setDocked(false)
    store.setPosition({ x: 120, y: 80 })
    store.resetSession()
    expect(store.docked).toBe(false)
    expect(store.position.x).toBe(120)
    expect(store.position.y).toBe(80)
  })
})
