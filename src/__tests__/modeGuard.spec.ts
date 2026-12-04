/** AC-12：ONLINE → STANDALONE 必须先过本机守卫，拒绝时保持在线且不丢凭证。 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/composables/useTauri', () => ({
  isTauri: vi.fn(() => false),
  invoke: vi.fn(),
  listen: vi.fn().mockResolvedValue(vi.fn()),
}))

import { useUserStore } from '@/stores/user'

beforeEach(() => {
  setActivePinia(createPinia())
  localStorage.clear()
  sessionStorage.clear()
})

describe('AC-12 模式切换守卫', () => {
  it('LIVE 运行实例存在时拒绝切换，模式与 token 保持不变', () => {
    const store = useUserStore()
    store.setToken('tok-live')
    store.modeGuard = {
      canSwitchToStandalone: false,
      liveRunCount: 1,
      unconfirmedOrderCount: 0,
      reason: '存在 LIVE 运行实例',
    }

    expect(store.switchMode('STANDALONE')).toBe(false)
    expect(store.sessionMode).toBe('ONLINE')
    expect(store.token).toBe('tok-live')
    expect(store.modeGuardRejection).toContain('LIVE')
  })

  it('存在未确认资金动作时同样拒绝', () => {
    const store = useUserStore()
    store.setToken('tok-unconfirmed')
    store.modeGuard = {
      canSwitchToStandalone: false,
      liveRunCount: 0,
      unconfirmedOrderCount: 1,
      reason: '存在未确认资金动作',
    }

    expect(store.switchMode('STANDALONE')).toBe(false)
    expect(store.sessionMode).toBe('ONLINE')
    expect(store.token).toBe('tok-unconfirmed')
  })

  it('守卫放行时正常切换并清理凭证', () => {
    const store = useUserStore()
    store.setToken('tok-ok')
    store.modeGuard = {
      canSwitchToStandalone: true,
      liveRunCount: 0,
      unconfirmedOrderCount: 0,
      reason: '',
    }

    expect(store.switchMode('STANDALONE')).toBe(true)
    expect(store.isStandalone).toBe(true)
    expect(store.token).toBe('')
    expect(store.modeGuardRejection).toBe('')
  })
})
