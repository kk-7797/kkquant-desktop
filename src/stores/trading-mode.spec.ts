import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const updateUserSettings = vi.fn()
const getUserSettings = vi.fn()

vi.mock('@/api/modules/user', () => ({
  updateUserSettings: (...args: unknown[]) => updateUserSettings(...args),
  getUserSettings: (...args: unknown[]) => getUserSettings(...args)
}))

const storage = new Map<string, string>()
vi.mock('@/utils/storage', () => ({
  secureStorage: {
    get: (k: string) => storage.get(k) ?? null,
    set: (k: string, v: string) => {
      storage.set(k, v)
    },
    remove: (k: string) => {
      storage.delete(k)
    }
  }
}))

import { useTradingModeStore } from './trading-mode'

describe('交易运行模式 store', () => {
  beforeEach(() => {
    storage.clear()
    updateUserSettings.mockReset()
    setActivePinia(createPinia())
  })

  it('单机模式只落本地：不请求服务端、不报失败、synced=false', async () => {
    const store = useTradingModeStore()
    const res = await store.setMode('LIVE', { localOnly: true })
    expect(res).toEqual({ synced: false })
    expect(store.mode).toBe('LIVE')
    expect(store.synced).toBe(false)
    expect(updateUserSettings).not.toHaveBeenCalled()
    expect(storage.get('quant_trading_mode')).toBe('LIVE')
  })

  it('在线模式保存成功：synced=true 并写服务端设置', async () => {
    updateUserSettings.mockResolvedValue({ data: { code: 200 } })
    const store = useTradingModeStore()
    const res = await store.setMode('LIVE')
    expect(res).toEqual({ synced: true })
    expect(store.synced).toBe(true)
    expect(updateUserSettings).toHaveBeenCalledWith({ 'quant.trading_mode': 'LIVE' })
  })

  it('在线模式保存失败：回滚并抛出（不被当成单机静默成功）', async () => {
    updateUserSettings.mockResolvedValue({ data: { code: 500, msg: '设置服务不可用' } })
    const store = useTradingModeStore()
    expect(store.mode).toBe('SIM')
    await expect(store.setMode('LIVE')).rejects.toBeTruthy()
    expect(store.mode).toBe('SIM')
    expect(store.synced).toBe(false)
    expect(store.saving).toBe(false)
  })
})
