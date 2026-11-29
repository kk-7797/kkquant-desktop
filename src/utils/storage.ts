/**
 * 本机持久化（**注意：不是加密存储**）
 *
 * `secure-storage.json` 这个名字来自历史命名，实际是 Tauri plugin-store 的明文 JSON，
 * 浏览器 dev 下还会回落到 localStorage。里面放的是 token、租户、租约等**敏感但可重新
 * 获取**的凭证，不是不可泄露的密钥：
 *  - 能读你用户目录的进程，本来也能读本地数据库与备份，明文落盘没有额外扩大威胁面；
 *  - 但请不要在这里存"泄露即造成资金损失"的长期密钥（如券商主密码）；
 *  - 真要加密，需要接 DPAPI / Stronghold，属于另一项工程，别靠改名制造安全感。
 */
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
      const store = this.store
      if (store) {
        // 与 set 对齐：store 是 autoSave:false，不显式 save 就只删了内存、文件里还留着旧值，
        // 重启后会把刚删掉的凭证/偏好读回来（例如登出后上个账号的交易模式复活）。
        store.delete(fk).then(() => store.save()).catch(() => {})
      }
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
