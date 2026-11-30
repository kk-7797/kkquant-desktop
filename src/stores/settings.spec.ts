import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const mocks = vi.hoisted(() => ({
  getUserSettings: vi.fn(),
  putUserSettings: vi.fn(),
  getLocalSettingsCache: vi.fn(),
  markLocalSettingsSynced: vi.fn(),
  putLocalSettingsCache: vi.fn(),
  resetLocalSettings: vi.fn(),
}))
const standalone = vi.hoisted(() => ({ value: false }))

vi.mock('@/api/modules/user', () => ({
  getUserSettings: mocks.getUserSettings,
  putUserSettings: mocks.putUserSettings,
}))
vi.mock('@/api/modules/local', () => ({
  getLocalSettingsCache: mocks.getLocalSettingsCache,
  markLocalSettingsSynced: mocks.markLocalSettingsSynced,
  putLocalSettingsCache: mocks.putLocalSettingsCache,
  resetLocalSettings: mocks.resetLocalSettings,
}))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({ isStandalone: standalone.value }),
}))

import { useSettingsStore } from './settings'

function setup() {
  setActivePinia(createPinia())
  return useSettingsStore()
}

beforeEach(() => {
  standalone.value = false
  mocks.getUserSettings.mockReset().mockResolvedValue({ data: { data: {} } })
  mocks.putUserSettings.mockReset().mockResolvedValue({ ok: true })
  mocks.getLocalSettingsCache.mockReset().mockResolvedValue(null)
  mocks.markLocalSettingsSynced.mockReset().mockResolvedValue(null)
  mocks.putLocalSettingsCache.mockReset().mockResolvedValue(null)
  mocks.resetLocalSettings.mockReset().mockResolvedValue(null)
})

describe('settings store 默认值与读取', () => {
  it('get 回退默认值，未知键返回空串', () => {
    const store = setup()
    expect(store.get('ui.mode')).toBe('STANDARD')
    expect(store.isOn('notify.advice')).toBe(true)
    expect(store.get('no.such.key')).toBe('')
  })
})

describe('settings store 在线模式 set/push', () => {
  it('set 合法开关：本机即时生效并成功上云', async () => {
    const store = setup()
    const res = await store.set('notify.advice', false)
    expect(res.synced).toBe(true)
    expect(store.get('notify.advice')).toBe('0')
    expect(mocks.putUserSettings).toHaveBeenCalled()
  })

  it('set 上云失败：保留刚改的值，置 dirty/stale 并回传错误', async () => {
    mocks.putUserSettings.mockRejectedValue(new Error('网络中断'))
    const store = setup()
    const res = await store.set('notify.advice', false)
    expect(res.synced).toBe(false)
    expect(res.error).toBe('网络中断')
    expect(store.get('notify.advice')).toBe('0') // 不回滚
    expect(store.dirty).toBe(true)
    expect(store.stale).toBe(true)
  })

  it('权限拒绝类失败标注 permissionDenied 文案', async () => {
    mocks.putUserSettings.mockRejectedValue(new Error('没有权限'))
    const store = setup()
    await store.set('notify.advice', false)
    expect(store.statusText).toBe('本机生效（账号无云端设置权限）')
  })

  it('非白名单键直接抛错，不写值', async () => {
    const store = setup()
    await expect(store.set('broker.account', '123456')).rejects.toThrow('不允许上云')
    expect(mocks.putUserSettings).not.toHaveBeenCalled()
  })
})

describe('settings store 单机模式', () => {
  it('set 只写本机，不出网', async () => {
    standalone.value = true
    const store = setup()
    const res = await store.set('notify.advice', false)
    expect(res.synced).toBe(false)
    expect(mocks.putUserSettings).not.toHaveBeenCalled()
    expect(store.status).toBe('local')
    expect(store.statusText).toBe('本机生效')
  })

  it('push 单机返回 false，不调用云端', async () => {
    standalone.value = true
    const store = setup()
    const ok = await store.push()
    expect(ok).toBe(false)
    expect(mocks.putUserSettings).not.toHaveBeenCalled()
  })

  it('hydrate 单机只读本地缓存，不发云端请求', async () => {
    standalone.value = true
    mocks.getLocalSettingsCache.mockResolvedValue({
      settings: { 'notify.advice': '0' }, dirty: false, syncedAt: null,
    })
    const store = setup()
    await store.hydrate()
    expect(mocks.getUserSettings).not.toHaveBeenCalled()
    expect(store.get('notify.advice')).toBe('0')
    expect(store.mergedFrom).toBe('local')
  })
})

describe('settings store 状态机与重置', () => {
  it('在线未改动时为已同步', () => {
    const store = setup()
    expect(store.status).toBe('synced')
    expect(store.statusText).toBe('设置已同步')
  })

  it('reset 回默认并清空脏标记', async () => {
    const store = setup()
    await store.set('notify.advice', false)
    store.reset()
    expect(store.get('notify.advice')).toBe('1')
    expect(store.dirty).toBe(false)
    expect(store.stale).toBe(false)
    expect(store.hydrated).toBe(false)
  })
})
