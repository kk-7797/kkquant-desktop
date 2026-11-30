import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const updateUserCapability = vi.fn()
const getUserCapability = vi.fn()

vi.mock('@/api/modules/user-capability', () => ({
  getUserCapability: (...args: unknown[]) => getUserCapability(...args),
  updateUserCapability: (...args: unknown[]) => updateUserCapability(...args)
}))

const storage = new Map<string, string>()
vi.mock('@/utils/storage', () => ({
  secureStorage: {
    get: (k: string) => storage.get(k) ?? null,
    set: (k: string, v: string) => storage.set(k, v),
    remove: (k: string) => storage.delete(k)
  }
}))

import { useUserCapabilityStore } from './user-capability'
import { DEFAULT_USER_CAPABILITY, USER_CAPABILITY_STORAGE_KEY } from '@/types/user-capability'

describe('用户能力标签 store', () => {
  beforeEach(() => {
    storage.clear()
    updateUserCapability.mockReset()
    getUserCapability.mockReset()
    setActivePinia(createPinia())
  })

  it('默认是 STANDARD 普通模式', () => {
    const store = useUserCapabilityStore()
    expect(store.capability).toBe(DEFAULT_USER_CAPABILITY)
    expect(store.isStandard).toBe(true)
    expect(store.isProfessional).toBe(false)
    expect(store.synced).toBe(false)
  })

  it('切换专业模式：本地即时生效，后端成功后 synced=true 并落本地缓存', async () => {
    updateUserCapability.mockResolvedValue({ data: { code: 200 } })
    const store = useUserCapabilityStore()
    await store.setCapability('PROFESSIONAL')
    expect(store.capability).toBe('PROFESSIONAL')
    expect(store.isProfessional).toBe(true)
    expect(store.synced).toBe(true)
    expect(updateUserCapability).toHaveBeenCalledWith('PROFESSIONAL')
    expect(storage.get(USER_CAPABILITY_STORAGE_KEY)).toBe('PROFESSIONAL')
  })

  it('后端同步失败：本地保留切换结果，synced=false 降级', async () => {
    updateUserCapability.mockRejectedValue(new Error('网络异常'))
    const store = useUserCapabilityStore()
    await store.setCapability('PROFESSIONAL')
    expect(store.capability).toBe('PROFESSIONAL')
    expect(store.synced).toBe(false)
  })

  it('非法能力值被拒绝：不调后端、不改值、不写缓存', async () => {
    const store = useUserCapabilityStore()
    // @ts-expect-error 故意传入非法值校验守卫
    await store.setCapability('VIP')
    expect(store.capability).toBe(DEFAULT_USER_CAPABILITY)
    expect(updateUserCapability).not.toHaveBeenCalled()
    expect(storage.has(USER_CAPABILITY_STORAGE_KEY)).toBe(false)
  })

  it('初始化：本地兜底先生效，后端返回合法值后覆盖并标记已同步', async () => {
    storage.set(USER_CAPABILITY_STORAGE_KEY, 'PROFESSIONAL')
    getUserCapability.mockResolvedValue({ data: { data: { capability: 'STANDARD' } } })
    const store = useUserCapabilityStore()
    await store.initCapability()
    expect(store.capability).toBe('STANDARD')
    expect(store.synced).toBe(true)
  })

  it('初始化后端不可用：保留本地兜底，synced=false', async () => {
    storage.set(USER_CAPABILITY_STORAGE_KEY, 'PROFESSIONAL')
    getUserCapability.mockRejectedValue(new Error('离线'))
    const store = useUserCapabilityStore()
    await store.initCapability()
    expect(store.capability).toBe('PROFESSIONAL')
    expect(store.synced).toBe(false)
  })

  it('后端返回非法能力值：不覆盖本地兜底', async () => {
    storage.set(USER_CAPABILITY_STORAGE_KEY, 'PROFESSIONAL')
    getUserCapability.mockResolvedValue({ data: { data: { capability: 'UNKNOWN' } } })
    const store = useUserCapabilityStore()
    await store.initCapability()
    expect(store.capability).toBe('PROFESSIONAL')
    expect(store.synced).toBe(false)
  })

  it('登出重置：回到默认普通模式、清除本地缓存', () => {
    const store = useUserCapabilityStore()
    store.capability = 'PROFESSIONAL'
    store.synced = true
    storage.set(USER_CAPABILITY_STORAGE_KEY, 'PROFESSIONAL')
    store.resetCapability()
    expect(store.capability).toBe(DEFAULT_USER_CAPABILITY)
    expect(store.synced).toBe(false)
    expect(storage.has(USER_CAPABILITY_STORAGE_KEY)).toBe(false)
  })
})
