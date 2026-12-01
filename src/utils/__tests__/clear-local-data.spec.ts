// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'

const storage = vi.hoisted(() => ({ clear: vi.fn() }))

vi.mock('@/utils/storage', () => ({ secureStorage: storage }))

import { clearLocalPersistedData } from '../clear-local-data'

describe('clearLocalPersistedData 清除前端本地持久化', () => {
  beforeEach(() => {
    storage.clear.mockReset()
    localStorage.clear()
    sessionStorage.clear()
    localStorage.setItem('kk:market', 'us')
    localStorage.setItem('ai_chat_dock_state', '1')
    sessionStorage.setItem('kk.modeChoiceConfirmed', '1')
  })

  it('清空 secureStorage、localStorage 与 sessionStorage', () => {
    clearLocalPersistedData()

    expect(storage.clear).toHaveBeenCalledTimes(1)
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
  })

  it('localStorage / sessionStorage 不可用时不抛错', () => {
    const origLocal = localStorage
    const origSession = sessionStorage
    Object.defineProperty(window, 'localStorage', { value: { clear: () => { throw new Error('denied') } } })
    Object.defineProperty(window, 'sessionStorage', { value: { clear: () => { throw new Error('denied') } } })

    expect(() => clearLocalPersistedData()).not.toThrow()
    expect(storage.clear).toHaveBeenCalledTimes(1)

    Object.defineProperty(window, 'localStorage', { value: origLocal })
    Object.defineProperty(window, 'sessionStorage', { value: origSession })
  })
})
