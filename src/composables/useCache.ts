import { invoke, isTauri } from './useTauri'

export function useCache() {
  async function setCache(key: string, value: string): Promise<void> {
    if (!isTauri()) {
      localStorage.setItem(`cache:${key}`, value)
      return
    }
    await invoke('set_cache', { key, value })
  }

  async function getCache(key: string): Promise<string | null> {
    if (!isTauri()) {
      return localStorage.getItem(`cache:${key}`)
    }
    return await invoke<string | null>('get_cache', { key })
  }

  async function deleteCache(key: string): Promise<void> {
    if (!isTauri()) {
      localStorage.removeItem(`cache:${key}`)
      return
    }
    await invoke('delete_cache', { key })
  }

  async function setCacheBatch(items: Record<string, string>): Promise<void> {
    if (!isTauri()) {
      for (const [key, value] of Object.entries(items)) {
        localStorage.setItem(`cache:${key}`, value)
      }
      return
    }
    await invoke('set_cache_batch', { items })
  }

  return { setCache, getCache, deleteCache, setCacheBatch }
}