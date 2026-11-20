// 敏感凭证存储抽象（设计 §8.2 / §9.3：API Key 经 safeStorage 加密落盘）。
//
// 三种实现按环境自动选择：Electron safeStorage → Tauri plugin-store → localStorage 回退。
//
// 【接口为异步】因为原生壳层的加解密（Electron safeStorage / Tauri store）本身是异步 IPC，
// 同步接口无法真正拿到明文（旧实现把 Promise 强转成 string，拿到的是 Promise 而非明文）。
//
// 【实际生效范围】本项目当前无 Electron 壳层，且 src-tauri 未注册 store 插件、
// package.json 也未安装 @tauri-apps/plugin-store —— 因此实际命中 local（localStorage 明文）。
// 启用操作系统级加密需先补齐：npm i @tauri-apps/api @tauri-apps/plugin-store，
// 并在 src-tauri 注册 tauri_plugin_store（见 TauriSecureStorage.doLoad 告警文案）。
//
// 【冷启动同步读取】路由守卫、Pinia state 初始化等场景无法 await，因此额外提供：
//   - getSync()：仅同步实现（localStorage）提供的可选同步读取；
//   - secureGetCached()：先查写穿缓存，再回退 getSync()。原生壳层在首次异步补水完成前
//     返回 null，随后由 secureGet() 异步补齐（见 user.hydrateToken / models.hydrateApiKeys）。

export interface SecureStorage {
  get(key: string): Promise<string | null>
  set(key: string, value: string): Promise<void>
  remove(key: string): Promise<void>
  /** 可选同步读取：仅同步实现提供，供冷启动同步场景使用。异步实现不提供此方法。 */
  getSync?: (key: string) => string | null
}

// Electron 主进程通过 preload 暴露的 IPC（encryptString/decryptString 以 base64 字符串交互）
interface ElectronApi {
  safeStorage?: {
    encryptString?: (plain: string) => Promise<string> | string
    decryptString?: (cipher: string) => Promise<string> | string
  }
  encryptString?: (plain: string) => Promise<string> | string
  decryptString?: (cipher: string) => Promise<string> | string
}

// @tauri-apps/plugin-store 的 Store 实例形态（鸭子类型，避免静态依赖 @tauri-apps 包）
interface TauriStoreLike {
  get: (key: string) => Promise<unknown>
  set: (key: string, value: unknown) => Promise<void>
  remove?: (key: string) => Promise<void>
  save?: () => Promise<void>
}

const PREFIX = 'aquant:secure:'

// localStorage 回退实现（同步能力完备，提供 getSync）
class LocalSecureStorage implements SecureStorage {
  async get(key: string): Promise<string | null> {
    return localStorage.getItem(PREFIX + key)
  }
  getSync(key: string): string | null {
    return localStorage.getItem(PREFIX + key)
  }
  async set(key: string, value: string): Promise<void> {
    localStorage.setItem(PREFIX + key, value)
  }
  async remove(key: string): Promise<void> {
    localStorage.removeItem(PREFIX + key)
  }
}

// Electron：调用主进程 safeStorage 做操作系统级加密，落盘为 base64 密文
class ElectronSecureStorage implements SecureStorage {
  private api: ElectronApi
  constructor(api: ElectronApi) {
    this.api = api
  }
  private async encrypt(plain: string): Promise<string> {
    const fn = this.api.safeStorage?.encryptString ?? this.api.encryptString
    if (!fn) throw new Error('electron safeStorage 不可用')
    return await fn(plain)
  }
  private async decrypt(cipher: string): Promise<string> {
    const fn = this.api.safeStorage?.decryptString ?? this.api.decryptString
    if (!fn) throw new Error('electron safeStorage 不可用')
    return await fn(cipher)
  }
  async get(key: string): Promise<string | null> {
    const c = localStorage.getItem(PREFIX + key)
    if (!c) return null
    try {
      return await this.decrypt(c)
    } catch {
      return null
    }
  }
  async set(key: string, value: string): Promise<void> {
    // 加密失败必须抛给调用方，不能静默丢弃凭证
    const c = await this.encrypt(value)
    localStorage.setItem(PREFIX + key, c)
  }
  async remove(key: string): Promise<void> {
    localStorage.removeItem(PREFIX + key)
  }
}

// Tauri v2：通过 @tauri-apps/plugin-store 持久化（异步 IPC）。
// 注意：该插件 **不会** 挂在 window.__TAURI__ 上，必须动态 import；
// 且 Store.get() 返回 Promise，必须 await（早期实现直接返回 null 的根因）。
class TauriSecureStorage implements SecureStorage {
  private store: TauriStoreLike | null = null
  private loading: Promise<TauriStoreLike | null> | null = null

  /** 懒加载 store（仅调用一次，失败则回退 null → 由调用方降级处理）。 */
  private async load(): Promise<TauriStoreLike | null> {
    if (this.store) return this.store
    if (!this.loading) this.loading = this.doLoad()
    this.store = await this.loading
    return this.store
  }

  private async doLoad(): Promise<TauriStoreLike | null> {
    try {
      // 变量 + @vite-ignore：让打包器不做静态解析，Web 构建不会因缺依赖而失败
      const spec = '@tauri-apps/plugin-store'
      const mod = (await import(/* @vite-ignore */ spec)) as {
        Store?: { get: (file: string) => Promise<TauriStoreLike> }
      }
      if (!mod?.Store) throw new Error('模块未导出 Store')
      return (await mod.Store.get('aquant-secure.json')) ?? null
    } catch (e) {
      console.warn(
        '[SecureStorage] Tauri store 不可用，回退 localStorage。' +
          '请安装依赖并在 Rust 侧注册插件后重新构建：' +
          'npm i @tauri-apps/api @tauri-apps/plugin-store；' +
          'src-tauri/Cargo.toml 增加 tauri-plugin-store 并在 lib.rs 调用 .plugin(tauri_plugin_store::Builder::new().build())',
        e
      )
      return null
    }
  }

  async get(key: string): Promise<string | null> {
    const s = await this.load()
    if (!s) return null
    const v = await s.get(key)
    return typeof v === 'string' ? v : null
  }

  async set(key: string, value: string): Promise<void> {
    const s = await this.load()
    if (!s) throw new Error('Tauri store 不可用，凭证未写入安全存储')
    await s.set(key, value)
    if (s.save) await s.save()
  }

  async remove(key: string): Promise<void> {
    const s = await this.load()
    if (!s) return
    if (s.remove) await s.remove(key)
    if (s.save) await s.save()
  }
}

/** 是否运行在 Tauri v2 容器内（v2 注入 __TAURI_INTERNALS__，v1 为 __TAURI__）。 */
function isTauri(): boolean {
  if (typeof window === 'undefined') return false
  const w = window as unknown as { __TAURI_INTERNALS__?: unknown; __TAURI__?: unknown }
  return !!w.__TAURI_INTERNALS__ || !!w.__TAURI__
}

// 环境检测：优先原生壳层，失败回退 localStorage
function detectImpl(): SecureStorage {
  try {
    if (typeof window !== 'undefined') {
      const w = window as unknown as { electronAPI?: ElectronApi }
      if (w.electronAPI?.safeStorage || w.electronAPI?.encryptString) {
        return new ElectronSecureStorage(w.electronAPI!)
      }
      if (isTauri()) {
        // 注意：即便处于 Tauri 容器，若未安装 @tauri-apps/plugin-store 或未注册 Rust 插件，
        // TauriSecureStorage 内部 load() 会失败并告警，届时仍需业务侧容忍降级。
        return new TauriSecureStorage()
      }
    }
  } catch (e) {
    console.warn('[SecureStorage] 原生壳层检测失败，回退 localStorage', e)
  }
  return new LocalSecureStorage()
}

let impl: SecureStorage = detectImpl()

/** 写穿缓存：set 后立即写入，get 后回填，保证同步读取能拿到本会话内的最新值。 */
const cache = new Map<string, string>()

export function setSecureStorage(s: SecureStorage) {
  impl = s
  cache.clear()
}
export function secureStorage(): SecureStorage {
  return impl
}

/**
 * 当前生效的后端名称（electron / tauri / local），用于运维自检与设置页展示。
 * 只有 electron/tauri 才是操作系统级加密存储；local 表示明文落 localStorage。
 */
export function secureBackendName(): 'electron' | 'tauri' | 'local' {
  if (impl instanceof TauriSecureStorage) return 'tauri'
  if (impl instanceof ElectronSecureStorage) return 'electron'
  return 'local'
}

/**
 * 冷启动同步读取：先查写穿缓存，再回退同步实现的 getSync()。
 * 原生壳层（Electron/Tauri）首次异步补水前返回 null，之后由 secureGet() 补齐。
 */
export function secureGetCached(key: string): string | null {
  if (cache.has(key)) return cache.get(key) ?? null
  const v = impl.getSync?.(key) ?? null
  if (v != null) cache.set(key, v)
  return v
}

/** 异步读取（原生壳层解密），并把明文回填到缓存。 */
export async function secureGet(key: string): Promise<string | null> {
  try {
    const v = await impl.get(key)
    if (v != null) cache.set(key, v)
    else cache.delete(key)
    return v
  } catch (e) {
    console.warn('[SecureStorage] get 失败', e)
    return null
  }
}

/** 异步写入（原生壳层加密）；先写缓存保证后续同步读取立即可见。 */
export async function secureSet(key: string, value: string): Promise<void> {
  cache.set(key, value)
  await impl.set(key, value)
}

/** 异步删除并清缓存。 */
export async function secureRemove(key: string): Promise<void> {
  cache.delete(key)
  await impl.remove(key)
}
