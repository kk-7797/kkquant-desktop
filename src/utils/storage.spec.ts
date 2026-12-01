// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest'

const { mockLoad, mockIsTauriEnv } = vi.hoisted(() => ({
  mockLoad: vi.fn(),
  mockIsTauriEnv: vi.fn(() => false)
}))

vi.mock('@tauri-apps/plugin-store', () => ({ load: mockLoad }))
vi.mock('@/config/server', () => ({ isTauriEnv: mockIsTauriEnv }))

import { secureStorage, secureSessionStorage, initSecureStorage } from './storage'

function makeMockStore(entries: [string, unknown][] = []) {
  return {
    entries: vi.fn().mockResolvedValue(entries),
    set: vi.fn().mockResolvedValue(undefined),
    get: vi.fn().mockResolvedValue(undefined),
    save: vi.fn().mockResolvedValue(undefined),
    delete: vi.fn().mockResolvedValue(undefined)
  }
}

async function freshStorageModule() {
  vi.resetModules()
  return await import('./storage')
}

describe('SecureStorage - localStorage backend', () => {
  beforeEach(() => {
    mockIsTauriEnv.mockReturnValue(false)
    localStorage.clear()
    sessionStorage.clear()
    vi.clearAllMocks()
  })

  it('prefixes keys with kk_', () => {
    secureStorage.set('foo', 'bar')
    expect(localStorage.getItem('kk_foo')).toBe('bar')
  })

  it('get returns value set', () => {
    secureStorage.set('foo', 'bar')
    expect(secureStorage.get('foo')).toBe('bar')
  })

  it('get returns null for missing key', () => {
    expect(secureStorage.get('nope')).toBeNull()
  })

  it('remove deletes key', () => {
    secureStorage.set('foo', 'bar')
    secureStorage.remove('foo')
    expect(secureStorage.get('foo')).toBeNull()
  })

  it('clear removes only prefixed keys', () => {
    secureStorage.set('a', '1')
    secureStorage.set('b', '2')
    localStorage.setItem('other', 'x')
    secureStorage.clear()
    expect(secureStorage.get('a')).toBeNull()
    expect(secureStorage.get('b')).toBeNull()
    expect(localStorage.getItem('other')).toBe('x')
  })

  it('useTauriStore is false in non-Tauri env', () => {
    expect(secureStorage.useTauriStore).toBe(false)
  })

  it('init is a no-op in non-Tauri env', async () => {
    await secureStorage.init()
    expect(secureStorage.useTauriStore).toBe(false)
    expect(mockLoad).not.toHaveBeenCalled()
  })

  it('getJSON parses stored JSON', () => {
    secureStorage.setJSON('obj', { a: 1 })
    expect(secureStorage.getJSON('obj')).toEqual({ a: 1 })
  })

  it('getJSON returns null for missing key', () => {
    expect(secureStorage.getJSON('missing')).toBeNull()
  })

  it('getJSON returns null for invalid JSON', () => {
    secureStorage.set('bad', '{not json')
    expect(secureStorage.getJSON('bad')).toBeNull()
  })

  it('setJSON serializes value', () => {
    secureStorage.setJSON('arr', [1, 2, 3])
    expect(localStorage.getItem('kk_arr')).toBe('[1,2,3]')
  })

  it('setItem string stores raw', () => {
    secureStorage.setItem('s', 'hello')
    expect(localStorage.getItem('kk_s')).toBe('hello')
  })

  it('setItem object stores JSON', () => {
    secureStorage.setItem('o', { x: 1 })
    expect(localStorage.getItem('kk_o')).toBe('{"x":1}')
  })

  it('getItem parses JSON object', () => {
    secureStorage.setItem('o', { x: 1 })
    expect(secureStorage.getItem('o')).toEqual({ x: 1 })
  })

  it('getItem returns raw string for non-JSON', () => {
    secureStorage.setItem('s', 'hello')
    expect(secureStorage.getItem('s')).toBe('hello')
  })

  it('getItem returns null for missing', () => {
    expect(secureStorage.getItem('missing')).toBeNull()
  })
})

describe('SecureStorage - sessionStorage backend', () => {
  beforeEach(() => {
    mockIsTauriEnv.mockReturnValue(false)
    sessionStorage.clear()
    localStorage.clear()
    vi.clearAllMocks()
  })

  it('uses sessionStorage when isSession', () => {
    secureSessionStorage.set('foo', 'bar')
    expect(sessionStorage.getItem('kk_foo')).toBe('bar')
    expect(localStorage.getItem('kk_foo')).toBeNull()
  })

  it('useTauriStore is always false for session storage', () => {
    expect(secureSessionStorage.useTauriStore).toBe(false)
  })

  it('init is a no-op for session storage even in Tauri env', async () => {
    mockIsTauriEnv.mockReturnValue(true)
    await secureSessionStorage.init()
    expect(secureSessionStorage.useTauriStore).toBe(false)
    expect(mockLoad).not.toHaveBeenCalled()
  })

  it('remove deletes from sessionStorage', () => {
    secureSessionStorage.set('foo', 'bar')
    secureSessionStorage.remove('foo')
    expect(secureSessionStorage.get('foo')).toBeNull()
  })

  it('clear removes prefixed keys from sessionStorage', () => {
    secureSessionStorage.set('a', '1')
    sessionStorage.setItem('other', 'x')
    secureSessionStorage.clear()
    expect(secureSessionStorage.get('a')).toBeNull()
    expect(sessionStorage.getItem('other')).toBe('x')
  })
})

describe('SecureStorage - Tauri plugin-store backend', () => {
  beforeEach(() => {
    mockIsTauriEnv.mockReturnValue(true)
    vi.clearAllMocks()
  })

  it('init loads store and fills memoryCache from entries', async () => {
    const mockStore = makeMockStore([['kk_a', '1'], ['kk_b', '2']])
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    expect(mockLoad).toHaveBeenCalledWith('secure-storage.json', { autoSave: false })
    expect(secureStorage.useTauriStore).toBe(true)
    expect(secureStorage.get('a')).toBe('1')
    expect(secureStorage.get('b')).toBe('2')
  })

  it('init is idempotent', async () => {
    const mockStore = makeMockStore()
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    await secureStorage.init()
    expect(mockLoad).toHaveBeenCalledTimes(1)
  })

  it('init degrades to memory-only when load throws', async () => {
    mockLoad.mockRejectedValue(new Error('boom'))
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    // initialized=true & isTauriEnv=true → useTauriStore true, store null → memory-only
    expect(secureStorage.useTauriStore).toBe(true)
    secureStorage.set('x', '1')
    expect(secureStorage.get('x')).toBe('1')
  })

  it('set writes to memoryCache and persists to store', async () => {
    const mockStore = makeMockStore()
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    secureStorage.set('foo', 'bar')
    expect(secureStorage.get('foo')).toBe('bar')
    await vi.waitFor(() => expect(mockStore.set).toHaveBeenCalledWith('kk_foo', 'bar'))
    await vi.waitFor(() => expect(mockStore.save).toHaveBeenCalled())
  })

  it('remove deletes from memoryCache and store', async () => {
    const mockStore = makeMockStore([['kk_foo', 'bar']])
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    secureStorage.remove('foo')
    expect(secureStorage.get('foo')).toBeNull()
    await vi.waitFor(() => expect(mockStore.delete).toHaveBeenCalledWith('kk_foo'))
  })

  // 1.0.40：store 是 autoSave:false，只 delete 不 save 的话文件里旧值还在，
  // 重启后刚删掉的偏好（例如上个账号的交易模式）会复活。这条守住"remove 也要落盘"。
  it('remove persists to disk without a following set', async () => {
    const mockStore = makeMockStore([['kk_quant_trading_mode', 'LIVE']])
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    secureStorage.remove('quant_trading_mode')
    await vi.waitFor(() => expect(mockStore.delete).toHaveBeenCalledWith('kk_quant_trading_mode'))
    await vi.waitFor(() => expect(mockStore.save).toHaveBeenCalled())
    expect(secureStorage.get('quant_trading_mode')).toBeNull()
  })

  it('clear removes all prefixed keys from memoryCache and store', async () => {
    const mockStore = makeMockStore([['kk_a', '1'], ['kk_b', '2']])
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    secureStorage.clear()
    expect(secureStorage.get('a')).toBeNull()
    expect(secureStorage.get('b')).toBeNull()
    await vi.waitFor(() => expect(mockStore.delete).toHaveBeenCalled())
    // 清空同样必须落盘，否则重启后整套偏好原样回来
    await vi.waitFor(() => expect(mockStore.save).toHaveBeenCalled())
  })

  it('getJSON/setJSON work via Tauri memoryCache', async () => {
    const mockStore = makeMockStore()
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    secureStorage.setJSON('obj', { a: 1 })
    expect(secureStorage.getJSON('obj')).toEqual({ a: 1 })
  })

  it('getItem/setItem work via Tauri memoryCache', async () => {
    const mockStore = makeMockStore()
    mockLoad.mockResolvedValue(mockStore)
    const { secureStorage } = await freshStorageModule()
    await secureStorage.init()
    secureStorage.setItem('o', { x: 1 })
    expect(secureStorage.getItem('o')).toEqual({ x: 1 })
    secureStorage.setItem('s', 'hello')
    expect(secureStorage.getItem('s')).toBe('hello')
  })
})

describe('initSecureStorage', () => {
  beforeEach(() => {
    mockIsTauriEnv.mockReturnValue(true)
    vi.clearAllMocks()
  })

  it('initializes the singleton secureStorage', async () => {
    const mockStore = makeMockStore([['kk_token', 'abc']])
    mockLoad.mockResolvedValue(mockStore)
    const { initSecureStorage, secureStorage } = await freshStorageModule()
    await initSecureStorage()
    expect(secureStorage.useTauriStore).toBe(true)
    expect(secureStorage.get('token')).toBe('abc')
  })

  it('is a no-op in non-Tauri env', async () => {
    mockIsTauriEnv.mockReturnValue(false)
    const { initSecureStorage, secureStorage } = await freshStorageModule()
    await initSecureStorage()
    expect(secureStorage.useTauriStore).toBe(false)
    expect(mockLoad).not.toHaveBeenCalled()
  })
})
