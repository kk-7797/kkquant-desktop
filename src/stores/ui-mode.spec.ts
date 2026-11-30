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
    set: (k: string, v: string) => storage.set(k, v),
    remove: (k: string) => storage.delete(k)
  }
}))

import { useUiModeStore } from './ui-mode'
import { DEFAULT_UI_MODE, UI_MODE_SETTING_KEY, UI_MODE_STORAGE_KEY } from '@/types/ui-mode'

describe('界面模式 store', () => {
  beforeEach(() => {
    storage.clear()
    updateUserSettings.mockReset()
    getUserSettings.mockReset()
    setActivePinia(createPinia())
  })

  it('默认是 STANDARD 简易模式', () => {
    const store = useUiModeStore()
    expect(store.mode).toBe(DEFAULT_UI_MODE)
    expect(store.isStandard).toBe(true)
    expect(store.isPro).toBe(false)
    expect(store.synced).toBe(false)
  })

  it('切换专业模式：本地即时生效，后端成功后 synced=true 并落缓存', async () => {
    updateUserSettings.mockResolvedValue({ data: { code: 200 } })
    const store = useUiModeStore()
    await store.setMode('PRO')
    expect(store.mode).toBe('PRO')
    expect(store.isPro).toBe(true)
    expect(store.synced).toBe(true)
    expect(updateUserSettings).toHaveBeenCalledWith({ [UI_MODE_SETTING_KEY]: 'PRO' })
    expect(storage.get(UI_MODE_STORAGE_KEY)).toBe('PRO')
  })

  it('后端同步失败：本地保留切换结果，synced=false 降级', async () => {
    updateUserSettings.mockRejectedValue(new Error('网络异常'))
    const store = useUiModeStore()
    await store.setMode('PRO')
    expect(store.mode).toBe('PRO')
    expect(store.synced).toBe(false)
  })

  it('非法模式值被拒绝：不调后端、不改值、不写缓存', async () => {
    const store = useUiModeStore()
    // @ts-expect-error 故意传入非法值校验守卫
    await store.setMode('ULTRA')
    expect(store.mode).toBe(DEFAULT_UI_MODE)
    expect(updateUserSettings).not.toHaveBeenCalled()
    expect(storage.has(UI_MODE_STORAGE_KEY)).toBe(false)
  })

  it('初始化：本地兜底先生效，后端合法值覆盖并标记已同步', async () => {
    storage.set(UI_MODE_STORAGE_KEY, 'PRO')
    getUserSettings.mockResolvedValue({ data: { data: { [UI_MODE_SETTING_KEY]: 'STANDARD' } } })
    const store = useUiModeStore()
    await store.initUiMode()
    expect(store.mode).toBe('STANDARD')
    expect(store.synced).toBe(true)
  })

  it('初始化后端不可用：保留本地兜底，synced=false', async () => {
    storage.set(UI_MODE_STORAGE_KEY, 'PRO')
    getUserSettings.mockRejectedValue(new Error('离线'))
    const store = useUiModeStore()
    await store.initUiMode()
    expect(store.mode).toBe('PRO')
    expect(store.synced).toBe(false)
  })

  it('后端返回非法模式：不覆盖本地兜底', async () => {
    storage.set(UI_MODE_STORAGE_KEY, 'PRO')
    getUserSettings.mockResolvedValue({ data: { data: { [UI_MODE_SETTING_KEY]: 'UNKNOWN' } } })
    const store = useUiModeStore()
    await store.initUiMode()
    expect(store.mode).toBe('PRO')
    expect(store.synced).toBe(false)
  })

  it('登出重置：回到默认简易模式、清除本地缓存', () => {
    const store = useUiModeStore()
    store.mode = 'PRO'
    store.synced = true
    storage.set(UI_MODE_STORAGE_KEY, 'PRO')
    store.resetUiMode()
    expect(store.mode).toBe(DEFAULT_UI_MODE)
    expect(store.synced).toBe(false)
    expect(storage.has(UI_MODE_STORAGE_KEY)).toBe(false)
  })
})
