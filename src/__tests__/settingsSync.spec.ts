/**
 * F09 设置同步（P7）：锁四件事。
 * 1. 单机模式一个云端请求都不发（AC-14 的"单机不发起设置请求"）；
 * 2. 在线模式云端覆盖本机，并回写本机缓存；
 * 3. 云端读失败回退本机并标 stale，不能显示成"已同步"；
 * 4. 保存失败保留用户刚改的值（不回滚）并置 dirty（AC-14 的另一半）。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const getCloudSettings = vi.fn()
const putCloudSettings = vi.fn()
const getLocalCache = vi.fn()
const putLocalCache = vi.fn()
const markSynced = vi.fn()
const resetLocal = vi.fn()

let userState = { isStandalone: false, isLogin: true }

vi.mock('@/stores/user', () => ({
  useUserStore: () => userState
}))
vi.mock('@/api/modules/user', () => ({
  getUserSettings: (...args: unknown[]) => getCloudSettings(...args),
  putUserSettings: (...args: unknown[]) => putCloudSettings(...args)
}))
vi.mock('@/api/modules/local', () => ({
  getLocalSettingsCache: (...args: unknown[]) => getLocalCache(...args),
  putLocalSettingsCache: (...args: unknown[]) => putLocalCache(...args),
  markLocalSettingsSynced: (...args: unknown[]) => markSynced(...args),
  resetLocalSettings: (...args: unknown[]) => resetLocal(...args)
}))

import { useSettingsStore } from '@/stores/settings'
import { DEFAULT_SETTINGS } from '@/config/settings-whitelist'

beforeEach(() => {
  vi.clearAllMocks()
  userState = { isStandalone: false, isLogin: true }
  setActivePinia(createPinia())
  getLocalCache.mockResolvedValue({
    settings: { 'ui.mode': 'PRO', 'notify.advice': '0' },
    dirty: false,
    syncedAt: null,
    ownerKey: 'PERSON:u1',
    source: 'cache'
  })
  getCloudSettings.mockResolvedValue({ data: { data: { 'ui.mode': 'STANDARD', 'sync.memory': '1' } } })
  putCloudSettings.mockResolvedValue({ data: { code: 200 } })
  putLocalCache.mockResolvedValue({ dirty: true, settings: {} })
  markSynced.mockResolvedValue({ dirty: false, settings: {} })
})

describe('settings store hydrate', () => {
  it('单机模式只读本机缓存，绝不发起云端设置请求', async () => {
    userState = { isStandalone: true, isLogin: false }
    const store = useSettingsStore()
    await store.hydrate()

    expect(getLocalCache).toHaveBeenCalledTimes(1)
    expect(getCloudSettings).not.toHaveBeenCalled()
    expect(putCloudSettings).not.toHaveBeenCalled()
    expect(store.status).toBe('local')
    expect(store.statusText).toBe('本机生效')
    expect(store.get('ui.mode')).toBe('PRO')
  })

  it('在线模式云端覆盖本机，并把合并结果回写本机缓存', async () => {
    const store = useSettingsStore()
    await store.hydrate()

    expect(getCloudSettings).toHaveBeenCalledTimes(1)
    // 云端 ui.mode=STANDARD 覆盖本机 PRO；本机独有的 notify.advice=0 保留
    expect(store.get('ui.mode')).toBe('STANDARD')
    expect(store.get('notify.advice')).toBe('0')
    expect(store.get('sync.memory')).toBe('1')
    expect(store.mergedFrom).toBe('cloud')
    expect(store.status).toBe('synced')
    expect(markSynced).toHaveBeenCalledWith(expect.objectContaining({ 'ui.mode': 'STANDARD' }))
  })

  it('云端读失败：用本机值兜底并标 stale，不冒充已同步', async () => {
    getCloudSettings.mockRejectedValue(new Error('网关不可达'))
    const store = useSettingsStore()
    await store.hydrate()

    expect(store.get('ui.mode')).toBe('PRO')
    expect(store.stale).toBe(true)
    expect(store.status).toBe('dirty')
    expect(store.statusText).toBe('云端未同步')
    expect(store.mergedFrom).toBe('local')
  })

  it('云端返回空对象时不清空本机值', async () => {
    getCloudSettings.mockResolvedValue({ data: { data: {} } })
    const store = useSettingsStore()
    await store.hydrate()
    // 空对象仍是合法对象：合并后本机 PRO 保持，但不会被清成空
    expect(store.get('ui.mode')).toBe('PRO')
    expect(store.stale).toBe(false)
  })

  it('在线水合不等慢的本机缓存：先上云端值，缓存晚到只补云端没有的键', async () => {
    // 引擎冷启动时本机缓存要 6s 才超时；首屏不能一直摆默认值
    getLocalCache.mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve({
        settings: { 'ui.mode': 'PRO', 'notify.advice': '0' },
        dirty: false,
        syncedAt: null,
        ownerKey: 'PERSON:u1',
        source: 'cache'
      }), 900))
    )
    const store = useSettingsStore()
    const started = Date.now()
    await store.hydrate()
    const cost = Date.now() - started

    expect(cost).toBeLessThan(800)
    expect(store.get('ui.mode')).toBe('STANDARD')   // 云端值，不被慢缓存盖回去
    expect(store.mergedFrom).toBe('cloud')

    await new Promise((r) => setTimeout(r, 700))    // 等缓存到货
    // 云端没返回的键才用缓存补，云端已有的键一律以云端为准
    expect(store.get('notify.advice')).toBe('0')
    expect(store.get('ui.mode')).toBe('STANDARD')
  })
})

describe('settings store set', () => {
  it('在线改设置：白名单键整体 PUT，成功后清 dirty', async () => {
    const store = useSettingsStore()
    await store.hydrate()
    const result = await store.set('notify.alert', false)

    expect(result.synced).toBe(true)
    expect(putCloudSettings).toHaveBeenCalledTimes(1)
    const payload = putCloudSettings.mock.calls[0][0] as Record<string, string>
    expect(payload['notify.alert']).toBe('0')
    // 不夹带任何非白名单键
    expect(payload['broker.apiKey']).toBeUndefined()
    expect(payload['local_ai_token']).toBeUndefined()
    expect(store.isOn('notify.alert')).toBe(false)
    expect(store.dirty).toBe(false)
  })

  it('保存失败：保留用户刚改的值、标 dirty、写本机缓存，不回滚', async () => {
    putCloudSettings.mockRejectedValue(new Error('503 设置服务不可用'))
    const store = useSettingsStore()
    await store.hydrate()
    const result = await store.set('notify.alert', '0')

    expect(result.synced).toBe(false)
    expect(store.isOn('notify.alert')).toBe(false)
    expect(store.dirty).toBe(true)
    expect(store.statusText).toBe('云端未同步')
    expect(putLocalCache).toHaveBeenCalledWith(expect.objectContaining({ 'notify.alert': '0' }))
  })

  it('密钥类键在客户端就被拒，连本机缓存都不写', async () => {
    const store = useSettingsStore()
    await expect(store.set('broker.apiKey', 'sk-live')).rejects.toThrow('不允许上云')
    expect(putCloudSettings).not.toHaveBeenCalled()
    expect(putLocalCache).not.toHaveBeenCalled()
  })

  it('非法取值抛错且不改内存值', async () => {
    const store = useSettingsStore()
    await expect(store.set('sync.interval', 5)).rejects.toThrow('30')
    expect(store.get('sync.interval')).toBe(DEFAULT_SETTINGS['sync.interval'])
  })
})
