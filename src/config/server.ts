/**
 * 服务器地址运行时配置
 *
 * 桌面客户端生产构建（tauri build）中 webview 不再有 vite proxy，
 * 所有请求必须直连用户配置的网关地址；且 tauri webview 的 origin
 * （tauri://localhost / http://tauri.localhost）不在网关默认 CORS 白名单内，
 * 因此生产环境统一走 Rust 侧 HTTP（@tauri-apps/plugin-http），天然无 CORS 限制。
 *
 * 环境行为：
 * - Tauri 环境（tauri dev / tauri build）：baseURL = plugin-store 持久化的网关地址，默认 http://localhost:9999
 * - 纯浏览器 dev（pnpm dev）：baseURL = ''（走 vite proxy）
 */
import { load, type Store } from '@tauri-apps/plugin-store'

const STORE_FILE = 'server-config.json'
const KEY_API_BASE_URL = 'apiBaseUrl'

/** 网关默认地址（本机部署 / tauri dev 场景） */
export const DEFAULT_API_BASE_URL = 'http://localhost:9999'

/** 是否运行在 Tauri webview 内 */
export function isTauriEnv(): boolean {
  return typeof window !== 'undefined' && '__TAURI_INTERNALS__' in window
}

/** plugin-store 实例（仅 Tauri 环境下有效） */
let store: Store | null = null

/** 当前生效的 API 基础地址（'' 表示走 vite proxy） */
let apiBaseUrl = ''

/**
 * 初始化服务器配置（main.ts 在 app.mount 之前调用，确保首个请求前就绪）
 */
export async function initServerConfig(): Promise<void> {
  if (!isTauriEnv()) {
    // 纯浏览器 dev：请求走 vite proxy
    apiBaseUrl = ''
    return
  }
  try {
    store = await load(STORE_FILE, { autoSave: false })
    const saved = await store.get<string>(KEY_API_BASE_URL)
    apiBaseUrl = normalizeUrl(saved ?? '')
  } catch (e) {
    console.warn('[ServerConfig] 读取服务器配置失败，使用默认地址：', e)
    apiBaseUrl = DEFAULT_API_BASE_URL
  }
  if (!apiBaseUrl) apiBaseUrl = DEFAULT_API_BASE_URL
}

/** 获取当前 API 基础地址 */
export function getApiBaseUrl(): string {
  return apiBaseUrl
}

/**
 * 设置并持久化网关地址（立即生效，无需重启）
 */
export async function setApiBaseUrl(url: string): Promise<void> {
  const normalized = normalizeUrl(url)
  if (normalized) apiBaseUrl = normalized
  if (store) {
    await store.set(KEY_API_BASE_URL, apiBaseUrl)
    await store.save()
  }
}

/** 去除首尾空白与尾部斜杠，保留 http(s):// 前缀校验 */
function normalizeUrl(url: string): string {
  const trimmed = url.trim().replace(/\/+$/, '')
  if (!trimmed) return ''
  if (!/^https?:\/\/.+/.test(trimmed)) {
    throw new Error(`无效的服务器地址：${url}（需以 http:// 或 https:// 开头）`)
  }
  return trimmed
}

/**
 * 平台感知的 fetch：
 * - Tauri 环境走 Rust 侧（tauri-plugin-http），无 CORS 限制
 * - 纯浏览器走原生 fetch
 */
export function platformFetch(url: string, init?: RequestInit): Promise<Response> {
  if (isTauriEnv()) {
    // 动态导入避免污染浏览器 dev bundle；Tauri 下模块已随应用加载
    return import('@tauri-apps/plugin-http').then((m) => m.fetch(url, init))
  }
  return fetch(url, init)
}
