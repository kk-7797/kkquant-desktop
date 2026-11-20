import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { invoke, isTauri } from '@/composables/useTauri'

export interface WatchlistItem {
  code: string
  name: string
  addedAt: number
}

export interface RecentAccessItem {
  path: string
  title: string
  accessedAt: number
}

export interface BacktestCacheItem {
  id: string
  strategyName: string
  result: any
  cachedAt: number
}

export interface StrategyCacheItem {
  id: string
  code: string
  synced: boolean
  cachedAt: number
}

const MAX_RECENT_ACCESS = 20
const CACHE_TTL_MS = 24 * 60 * 60 * 1000

export const useCacheStore = defineStore('cache', () => {
  const watchlist = ref<WatchlistItem[]>([])
  const recentAccess = ref<RecentAccessItem[]>([])
  const backtestCache = ref<BacktestCacheItem[]>([])
  const strategyCache = ref<StrategyCacheItem[]>([])

  const isCacheExpired = (cachedAt: number): boolean => {
    return Date.now() - cachedAt > CACHE_TTL_MS
  }

  async function loadFromLocal() {
    if (!isTauri()) return
    try {
      const wl = await invoke<string>('get_cache', { key: 'watchlist' })
      if (wl) watchlist.value = JSON.parse(wl)
      const ra = await invoke<string>('get_cache', { key: 'recent_access' })
      if (ra) recentAccess.value = JSON.parse(ra)
    } catch {
      // 加载失败时使用空数组
    }
  }

  async function persistWatchlist() {
    if (!isTauri()) return
    try {
      await invoke('set_cache', { key: 'watchlist', value: JSON.stringify(watchlist.value) })
    } catch { /* ignore */ }
  }

  async function persistRecentAccess() {
    if (!isTauri()) return
    try {
      await invoke('set_cache', { key: 'recent_access', value: JSON.stringify(recentAccess.value) })
    } catch { /* ignore */ }
  }

  function addWatchlistItem(item: WatchlistItem) {
    if (!watchlist.value.find(w => w.code === item.code)) {
      watchlist.value.unshift(item)
      persistWatchlist()
    }
  }

  function removeWatchlistItem(code: string) {
    watchlist.value = watchlist.value.filter(w => w.code !== code)
    persistWatchlist()
  }

  function addRecentAccess(item: RecentAccessItem) {
    recentAccess.value = recentAccess.value.filter(r => r.path !== item.path)
    recentAccess.value.unshift(item)
    if (recentAccess.value.length > MAX_RECENT_ACCESS) {
      recentAccess.value = recentAccess.value.slice(0, MAX_RECENT_ACCESS)
    }
    persistRecentAccess()
  }

  function addBacktestCache(item: BacktestCacheItem) {
    backtestCache.value.unshift(item)
  }

  function getBacktestCache(id: string): BacktestCacheItem | undefined {
    return backtestCache.value.find(b => b.id === id)
  }

  function addStrategyCache(item: StrategyCacheItem) {
    const idx = strategyCache.value.findIndex(s => s.id === item.id)
    if (idx >= 0) strategyCache.value[idx] = item
    else strategyCache.value.unshift(item)
  }

  function getStrategyCache(id: string): StrategyCacheItem | undefined {
    return strategyCache.value.find(s => s.id === id)
  }

  function clearExpiredCache() {
    backtestCache.value = backtestCache.value.filter(b => !isCacheExpired(b.cachedAt))
  }

  return {
    watchlist,
    recentAccess,
    backtestCache,
    strategyCache,
    isCacheExpired,
    loadFromLocal,
    addWatchlistItem,
    removeWatchlistItem,
    addRecentAccess,
    addBacktestCache,
    getBacktestCache,
    addStrategyCache,
    getStrategyCache,
    clearExpiredCache
  }
})