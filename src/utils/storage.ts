import { load, type Store } from '@tauri-apps/plugin-store'
import { isTauriEnv } from '@/config/server'

const PREFIX = 'kk_'
const STORE_FILE = 'secure-storage.json'

class SecureStorage {
  private prefix: string
  private isSession: boolean
  private memoryCache: Map<string, string> = new Map()
  private store: Store | null = null
  private initialized = false

  constructor(prefix: string = PREFIX, isSession: boolean = false) {
    this.prefix = prefix
    this.isSession = isSession
  }

  async init(): Promise<void> {
    if (this.initialized || this.isSession || !isTauriEnv()) return
    try {
      this.store = await load(STORE_FILE, { autoSave: false })
      const entries = await this.store.entries()
      for (const [k, v] of entries) {
        this.memoryCache.set(String(k), String(v))
      }
    } catch (e) {
      console.warn('[SecureStorage] 初始化失败，降级 localStorage：', e)
    }
    this.initialized = true
  }

  private fullKey(key: string): string {
    return this.prefix + key
  }

  private get backend(): Storage {
    return this.isSession ? sessionStorage : localStorage
  }

  get useTauriStore(): boolean {
    return !this.isSession && isTauriEnv() && this.initialized
  }

  get(key: string): string | null {
    const fk = this.fullKey(key)
    if (this.useTauriStore) {
      return this.memoryCache.get(fk) ?? null
    }
    try {
      return this.backend.getItem(fk)
    } catch {
      return null
    }
  }

  set(key: string, value: string): void {
    const fk = this.fullKey(key)
    if (this.useTauriStore) {
      this.memoryCache.set(fk, value)
      this.store?.set(fk, value).then(() => this.store?.save()).catch(() => {})
      return
    }
    try {
      this.backend.setItem(fk, value)
    } catch {
      // ignore quota errors
    }
  }

  remove(key: string): void {
    const fk = this.fullKey(key)
    if (this.useTauriStore) {
      this.memoryCache.delete(fk)
      this.store?.delete(fk).then(() => this.store?.save()).catch(() => {})
      return
    }
    try {
      this.backend.removeItem(fk)
    } catch {
      // ignore
    }
  }

  clear(): void {
    if (this.useTauriStore) {
      for (const k of this.memoryCache.keys()) {
        if (k.startsWith(this.prefix)) {
          this.memoryCache.delete(k)
          this.store?.delete(k).catch(() => {})
        }
      }
      this.store?.save().catch(() => {})
      return
    }
    try {
      Object.keys(this.backend)
        .filter(k => k.startsWith(this.prefix))
        .forEach(k => this.backend.removeItem(k))
    } catch {
      // ignore
    }
  }

  getJSON<T>(key: string): T | null {
    const value = this.get(key)
    if (!value) return null
    try {
      return JSON.parse(value) as T
    } catch {
      return null
    }
  }

  setJSON(key: string, value: unknown): void {
    this.set(key, JSON.stringify(value))
  }

  getItem<T = string>(key: string): T | null {
    const value = this.get(key)
    if (value === null) return null
    try {
      return JSON.parse(value) as T
    } catch {
      return value as unknown as T
    }
  }

  setItem<T>(key: string, value: T): void {
    if (typeof value === 'string') {
      this.set(key, value)
    } else {
      this.setJSON(key, value)
    }
  }
}

export const secureStorage = new SecureStorage()
export const secureSessionStorage = new SecureStorage(PREFIX, true)

export async function initSecureStorage(): Promise<void> {
  await secureStorage.init()
}
