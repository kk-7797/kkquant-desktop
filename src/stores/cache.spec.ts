import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const invoke = vi.fn()
const isTauri = vi.fn(() => false)

vi.mock('@/composables/useTauri', () => ({
  invoke: (...args: unknown[]) => invoke(...args),
  isTauri: () => isTauri()
}))

import { useCacheStore } from './cache'

const DAY = 24 * 60 * 60 * 1000

describe('本地缓存 store', () => {
  beforeEach(() => {
    invoke.mockReset()
    isTauri.mockReturnValue(false)
    setActivePinia(createPinia())
  })

  it('自选股新增去重：相同 code 不重复入列', () => {
    const store = useCacheStore()
    store.addWatchlistItem({ code: '600000', name: '浦发银行', addedAt: 1 })
    store.addWatchlistItem({ code: '600000', name: '浦发银行', addedAt: 2 })
    store.addWatchlistItem({ code: '000001', name: '平安银行', addedAt: 3 })
    expect(store.watchlist.map(w => w.code)).toEqual(['000001', '600000'])
  })

  it('自选股按 code 删除', () => {
    const store = useCacheStore()
    store.addWatchlistItem({ code: '600000', name: '浦发银行', addedAt: 1 })
    store.addWatchlistItem({ code: '000001', name: '平安银行', addedAt: 2 })
    store.removeWatchlistItem('600000')
    expect(store.watchlist.map(w => w.code)).toEqual(['000001'])
  })

  it('最近访问：同路径重置顶，超过 20 条截断', () => {
    const store = useCacheStore()
    for (let i = 1; i <= 22; i++) {
      store.addRecentAccess({ path: `/p/${i}`, title: `页${i}`, accessedAt: i })
    }
    expect(store.recentAccess).toHaveLength(20)
    expect(store.recentAccess[0].path).toBe('/p/22')
    // 重复访问已存在路径：置顶且不新增条数
    store.addRecentAccess({ path: '/p/10', title: '页10', accessedAt: 99 })
    expect(store.recentAccess).toHaveLength(20)
    expect(store.recentAccess[0].path).toBe('/p/10')
  })

  it('回测缓存：新增后可按 id 取回', () => {
    const store = useCacheStore()
    store.addBacktestCache({ id: 'b1', strategyName: '双均线', result: { pnl: 12.34 }, cachedAt: Date.now() })
    expect(store.getBacktestCache('b1')?.strategyName).toBe('双均线')
    expect(store.getBacktestCache('missing')).toBeUndefined()
  })

  it('策略缓存：已存在则覆盖更新，不存在则新增', () => {
    const store = useCacheStore()
    store.addStrategyCache({ id: 's1', code: 'MA', synced: false, cachedAt: 1 })
    store.addStrategyCache({ id: 's2', code: 'RSI', synced: true, cachedAt: 2 })
    store.addStrategyCache({ id: 's1', code: 'MA', synced: true, cachedAt: 3 })
    expect(store.strategyCache).toHaveLength(2)
    expect(store.getStrategyCache('s1')?.synced).toBe(true)
    expect(store.getStrategyCache('s1')?.cachedAt).toBe(3)
  })

  it('过期回测缓存被清理，未过期保留', () => {
    const store = useCacheStore()
    const now = Date.now()
    store.addBacktestCache({ id: 'old', strategyName: '旧', result: {}, cachedAt: now - DAY - 1000 })
    store.addBacktestCache({ id: 'new', strategyName: '新', result: {}, cachedAt: now })
    store.clearExpiredCache()
    expect(store.backtestCache.map(b => b.id)).toEqual(['new'])
  })

  it('非 Tauri 环境加载本地缓存不触发 invoke', async () => {
    const store = useCacheStore()
    await store.loadFromLocal()
    expect(invoke).not.toHaveBeenCalled()
    expect(store.watchlist).toEqual([])
  })
})
