/**
 * 服务器地址运行时配置 + 平台感知请求基座
 *
 * 桌面客户端生产构建（tauri build）中 webview 不再有 vite proxy，
 * 所有请求必须直连用户配置的网关地址；且 tauri webview 的 origin
 * （tauri://localhost / http://tauri.localhost）不在网关默认 CORS 白名单内，
 * 因此生产环境统一走 Rust 侧 HTTP，天然无 CORS 限制。
 *
 * 出网分两条路径（批次 B · 零出网收口）：
 * - 本机回环（127.0.0.1 / localhost）：走 `tauri-plugin-http`，capability 可精确限定到 localhost；
 * - 云端 / 自建网关：走自定义命令 `net_request` / `net_stream`，host 白名单在 Rust 侧校验，
 *   前端无法通过传参绕过（见 `src-tauri/src/commands/net.rs`）。
 *
 * `REMOTE_PROXY_ENABLED` 是灰度开关：B2 代码先就绪，默认仍走旧路径；
 * **在 B3 收窄 capability/CSP 之前必须把它打开并完成在线模式回归**，否则收窄会断在线。
 */
import { load, type Store } from '@tauri-apps/plugin-store'

const STORE_FILE = 'server-config.json'
const KEY_API_BASE_URL = 'apiBaseUrl'

/** 网关默认地址（本机部署 / tauri dev 场景） */
export const DEFAULT_API_BASE_URL = 'http://localhost:9999'

/** 远程代理强制开关：B3 起默认开启。回滚方式 = 改回 false + 恢复 capabilities/CSP 后重新打包 */
export const REMOTE_PROXY_ENABLED = true

/** 是否启用远程受控代理（回环流量不受影响） */
export function isRemoteProxyEnabled(): boolean {
  return REMOTE_PROXY_ENABLED
}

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
  // 必须 await：收窄 capability 后，首个远程请求若早于白名单落盘会被 Rust 侧拒绝
  await syncGatewayAllow(apiBaseUrl)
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
  await syncGatewayAllow(apiBaseUrl)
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

// ==================== 出网白名单同步（批次 B） ====================

/**
 * 把当前网关 host 写入 Rust 侧白名单。
 * 只传 host，不传完整 URL；官方域名后缀由 Rust 侧默认值与配置决定，
 * 前端不参与「哪些官方域名可信」的判断。
 */
function syncGatewayAllow(url: string): Promise<void> {
  if (!isTauriEnv() || !url) return Promise.resolve()
  return addAllowedHost(parseHost(url))
}

/**
 * 用户保存 BYOK 模型配置时，把它填写的接口 host 加入受控出网白名单。
 * 这是「保存配置」这一个用户动作授权该地址，不是随每次请求传 host；
 * Rust 侧仍只从持久化白名单读取，前端无法在单次请求里临时放宽。
 */
export function ensureOutboundHost(url: string): Promise<void> {
  if (!isTauriEnv() || !url) return Promise.resolve()
  return addAllowedHost(parseHost(url))
}

async function addAllowedHost(host: string): Promise<void> {
  if (!host) return
  try {
    const { invoke } = await import('@tauri-apps/api/core')
    const current = await invoke<{ hosts: string[]; official_suffixes: string[] }>(
      'get_gateway_allow'
    )
    const hosts = current?.hosts ?? []
    if (hosts.some((h) => h.toLowerCase() === host.toLowerCase())) return
    await invoke('set_gateway_allow', {
      cfg: { hosts: [...hosts, host], official_suffixes: current?.official_suffixes ?? [] }
    })
  } catch (e) {
    // 白名单写不进去时不影响本机/回环流量；远程代理路径会在 Rust 侧明确拒绝并报原因
    console.warn('[ServerConfig] 同步出网白名单失败：', e)
  }
}

/** 取 URL 的 host（不含端口）；解析失败返回 '' */
function parseHost(url: string): string {
  try {
    return new URL(url).hostname
  } catch {
    return ''
  }
}

/** 本机回环地址：这部分允许继续走 plugin-http（capability 可精确限定） */
function isLoopbackHost(host: string): boolean {
  const h = host.trim().toLowerCase()
  return h === 'localhost' || h === '127.0.0.1' || h === '::1' || h === '[::1]'
}

function headersToRecord(headers?: HeadersInit): Record<string, string> {
  const out: Record<string, string> = {}
  if (!headers) return out
  if (headers instanceof Headers) {
    headers.forEach((v, k) => {
      out[k] = v
    })
    return out
  }
  if (Array.isArray(headers)) {
    for (const [k, v] of headers) out[k] = v
    return out
  }
  return { ...(headers as Record<string, string>) }
}

/** 非文本请求体（FormData / Blob / ArrayBuffer）序列化为 base64，交给 Rust 原样发送 */
async function bodyToBase64(body: BodyInit): Promise<string> {
  const buf = await new Response(body).arrayBuffer()
  const bytes = new Uint8Array(buf)
  let binary = ''
  const CHUNK = 0x8000
  for (let i = 0; i < bytes.length; i += CHUNK) {
    binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK))
  }
  return btoa(binary)
}

interface NetResponse {
  status: number
  headers: Record<string, string>
  body: string
}

interface NetStreamEvent {
  kind: 'start' | 'chunk' | 'done' | 'error'
  status?: number
  headers?: Record<string, string>
  data?: number[]
  message?: string
}

async function toNetRequest(url: string, init?: RequestInit) {
  const isText = init?.body === undefined || typeof init.body === 'string'
  return {
    url,
    // HTTP 方法大小写敏感：小写 post/get 会被网关当成扩展方法直接 400（响应体为空），
    // 所以这里统一转大写，避免所有非回环请求被网关拒绝。
    method: (init?.method ?? 'GET').toUpperCase(),
    headers: headersToRecord(init?.headers),
    body: isText ? ((init?.body as string | undefined) ?? null) : null,
    body_base64: !isText ? await bodyToBase64(init!.body as BodyInit) : null,
    timeout_ms: null
  }
}

/** method 统一大写；其余字段原样保留 */
function normalizeInit(init?: RequestInit): RequestInit | undefined {
  if (!init?.method) return init
  const upper = String(init.method).toUpperCase()
  if (upper === init.method) return init
  return { ...init, method: upper }
}

/** 把 init.signal 的 abort 语义接到 invoke 的 Promise 上（axios 超时依赖它） */
function raceAbort<T>(task: Promise<T>, signal?: AbortSignal | null): Promise<T> {
  if (!signal) return task
  if (signal.aborted) return Promise.reject(new DOMException('Aborted', 'AbortError'))
  return Promise.race([
    task,
    new Promise<never>((_, reject) => {
      signal.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')), {
        once: true
      })
    })
  ])
}

/** 非回环 host 的一次性请求：走 Rust 受控命令 */
async function proxyFetch(url: string, init?: RequestInit): Promise<Response> {
  const { invoke } = await import('@tauri-apps/api/core')
  const req = await toNetRequest(url, init)
  const resp = await raceAbort(invoke<NetResponse>('net_request', { req }), init?.signal)
  // 204/205/304 不允许携带响应体，否则 Response 构造会抛错
  const noBody = resp.status === 204 || resp.status === 205 || resp.status === 304
  return new Response(noBody ? null : resp.body, {
    status: resp.status,
    headers: resp.headers
  })
}

/**
 * 平台感知的 fetch：
 * - 纯浏览器：原生 fetch
 * - Tauri + 本机回环：plugin-http（Rust/reqwest，无 CORS）
 * - Tauri + 非回环：Rust 受控命令 `net_request`（白名单校验）
 */
export function platformFetch(url: string, init?: RequestInit): Promise<Response> {
  if (!isTauriEnv()) return fetch(url, init)
  const host = parseHost(url)
  if (!isRemoteProxyEnabled() || !host || isLoopbackHost(host)) {
    // 动态导入避免污染浏览器 dev bundle；Tauri 下模块已随应用加载
    return import('@tauri-apps/plugin-http').then((m) => m.fetch(url, normalizeInit(init)))
  }
  return proxyFetch(url, init)
}

/**
 * 流式请求（SSE / 长连接）。
 * 本机回环与浏览器直接复用 `platformFetch`；非回环走 `net_stream`，
 * 把 Rust 推送的分块拼成 ReadableStream，调用方（quant-sse）无需改解析逻辑。
 */
export async function platformStreamFetch(url: string, init?: RequestInit): Promise<Response> {
  const host = parseHost(url)
  if (!isTauriEnv() || !isRemoteProxyEnabled() || !host || isLoopbackHost(host)) {
    return platformFetch(url, init)
  }

  const { Channel, invoke } = await import('@tauri-apps/api/core')
  const id = `stream-${Date.now()}-${Math.random().toString(36).slice(2)}`
  const channel = new Channel<NetStreamEvent>()
  const req = await toNetRequest(url, init)

  let controller: ReadableStreamDefaultController<Uint8Array> | null = null
  let settleStart: ((v: { status: number; headers: Record<string, string> }) => void) | null = null
  let failStart: ((e: unknown) => void) | null = null
  const started = new Promise<{ status: number; headers: Record<string, string> }>(
    (resolve, reject) => {
      settleStart = resolve
      failStart = reject
    }
  )

  const body = new ReadableStream<Uint8Array>({
    start(c) {
      controller = c
    },
    cancel() {
      void invoke('net_abort', { id }).catch(() => {})
    }
  })

  channel.onmessage = (msg) => {
    const e = msg as NetStreamEvent
    if (e.kind === 'start') {
      settleStart?.({ status: e.status ?? 200, headers: e.headers ?? {} })
    } else if (e.kind === 'chunk') {
      controller?.enqueue(new Uint8Array(e.data ?? []))
    } else if (e.kind === 'done') {
      controller?.close()
    } else if (e.kind === 'error') {
      const err = new Error(e.message ?? '流式请求失败')
      failStart?.(err)
      try {
        controller?.error(err)
      } catch {
        // 流已关闭时忽略
      }
    }
  }

  init?.signal?.addEventListener(
    'abort',
    () => {
      void invoke('net_abort', { id }).catch(() => {})
    },
    { once: true }
  )

  void invoke('net_stream', { id, req, onEvent: channel }).catch((e) => {
    failStart?.(e)
    try {
      controller?.error(e)
    } catch {
      // 流已关闭时忽略
    }
  })

  const head = await started
  return new Response(body, { status: head.status, headers: head.headers })
}