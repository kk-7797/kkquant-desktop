import { beforeEach, describe, expect, it, vi } from 'vitest'

const tauri = vi.hoisted(() => ({ invoke: vi.fn(), isTauri: { value: false } }))
vi.mock('./useTauri', () => ({
  invoke: tauri.invoke,
  isTauri: () => tauri.isTauri.value,
}))

import { useCache } from './useCache'

beforeEach(() => {
  localStorage.clear()
  tauri.invoke.mockReset().mockResolvedValue(null)
  tauri.isTauri.value = false
})

describe('useCache 非 Tauri（localStorage）', () => {
  it('set/get 读写缓存，前缀 cache:', async () => {
    const cache = useCache()
    await cache.setCache('k1', 'v1')
    expect(localStorage.getItem('cache:k1')).toBe('v1')
    expect(await cache.getCache('k1')).toBe('v1')
    expect(await cache.getCache('missing')).toBeNull()
  })

  it('deleteCache 删除条目', async () => {
    const cache = useCache()
    await cache.setCache('k', 'v')
    await cache.deleteCache('k')
    expect(await cache.getCache('k')).toBeNull()
  })

  it('setCacheBatch 批量写入', async () => {
    const cache = useCache()
    await cache.setCacheBatch({ a: '1', b: '2' })
    expect(localStorage.getItem('cache:a')).toBe('1')
    expect(localStorage.getItem('cache:b')).toBe('2')
  })
})

describe('useCache Tauri 转发', () => {
  it('在线内核走 invoke 命令并透传参数', async () => {
    tauri.isTauri.value = true
    tauri.invoke.mockResolvedValue('remote-v')
    const cache = useCache()

    await cache.setCache('k', 'v')
    expect(tauri.invoke).toHaveBeenCalledWith('set_cache', { key: 'k', value: 'v' })

    await cache.getCache('k')
    expect(tauri.invoke).toHaveBeenCalledWith('get_cache', { key: 'k' })

    await cache.deleteCache('k')
    expect(tauri.invoke).toHaveBeenCalledWith('delete_cache', { key: 'k' })

    await cache.setCacheBatch({ a: '1' })
    expect(tauri.invoke).toHaveBeenCalledWith('set_cache_batch', { items: { a: '1' } })
  })
})
