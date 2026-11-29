import axios, { type AxiosInstance, type AxiosRequestConfig, type InternalAxiosRequestConfig, type AxiosResponse, type AxiosError } from 'axios'
import { useUserStore } from '@/stores/user'
import { useDesktopStore } from '@/stores/desktop'
import { getApiBaseUrl, isTauriEnv } from '@/config/server'
import { tauriAdapter } from './tauri-adapter'
import { ElMessage } from 'element-plus'
import {
  STANDALONE_BLOCK_MESSAGE,
  authHeaderPatch,
  classifyTransportFailure,
  decideAuthFailure,
  extractServerMessage,
  isAuthEndpointUrl,
  shouldBlockInStandalone,
  type RouteSnapshot
} from './interceptor-rules'

export { STANDALONE_BLOCK_MESSAGE }

interface BackendResponseBody {
  code?: number | string
  msg?: string
  message?: string
  data?: unknown
}

interface BusinessError extends Error {
  code?: number | string
  data?: unknown
}

/**
 * 导航依赖由 `main.ts` 在路由就绪后注入（P3-3）。
 *
 * 过去这里是模块顶层 `import router`，于是每个 `api/*` 的消费者在单测里都
 * 间接加载真实路由，四个 spec 各写过一段"为什么要 mock createRouter"。
 * 现在 base.ts 不 import router：没注入就只是不跳转，不会因为拿不到路由而崩。
 */
interface AuthNavigation {
  currentRoute(): RouteSnapshot | null
  navigate(path: string): void
}

let authNavigation: AuthNavigation | null = null

export function configureAuthNavigation(nav: AuthNavigation): void {
  authNavigation = nav
}

/**
 * 用真实请求结果维护"离线模式"状态（在线模式专用）。
 *
 * `navigator.onLine` 在 WebView2 里近似恒 true，网关不可达时它仍然是 true，
 * 状态条就永远显示"在线"。真正能说明网关可达性的只有请求本身：拿到响应 = 可达，
 * 连响应都没有（网络错误）= 不可达。单机模式不参与（本来就不出网）。
 */
function syncOfflineStateFromNetwork(reachable: boolean): void {
  try {
    if (useUserStore().isStandalone) return
    const desktop = useDesktopStore()
    if (reachable) desktop.exitOfflineMode()
    else desktop.enterOfflineMode()
  } catch {
    // 非应用上下文（单测里没有 active pinia）时忽略：离线态只是展示用途
  }
}

/** 401 认证失败处理（P0-1 加固，与 kk-vue config.ts 同步） */
let lastLogoutAt = 0

function handleAuthFailure(data?: unknown, requestConfig?: AxiosRequestConfig): void {
  const userStore = useUserStore()
  const skipAuthRedirect = Boolean(requestConfig && (requestConfig as Record<string, unknown>).skipAuthRedirect)

  const decision = decideAuthFailure({
    data,
    skipAuthRedirect,
    standalone: userStore.isStandalone,
    lastLogoutAt,
    now: Date.now(),
    current: authNavigation?.currentRoute() ?? null
  })

  if (decision.kind === 'notice') {
    ElMessage.error(decision.message)
    return
  }
  if (decision.kind === 'ignore') return

  lastLogoutAt = decision.now
  // 只清凭证，不把模式切成单机：401 是"要重新登录"，不是"用户改用单机模式"
  userStore.expireLogin()
  if (decision.rememberPath && authNavigation) {
    // 记下当前页面：重新登录后回跳原位，别让人从"策略运行详情"被踢回工作台首页
    const current = authNavigation.currentRoute()
    if (current) userStore.setRedirectPath(current.fullPath)
  }
  if (decision.navigateTo && authNavigation) {
    authNavigation.navigate(decision.navigateTo)
  }
}

const http: AxiosInstance = axios.create({
  baseURL: '',
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
  // Tauri 环境下走 Rust 侧 HTTP，绕过 webview CORS（生产构建 origin 不在网关白名单）
  adapter: isTauriEnv() ? tauriAdapter : undefined
})

http.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  // 运行时读取：生产为用户配置的网关地址，纯浏览器 dev 为 ''（走 vite proxy）
  config.baseURL = getApiBaseUrl()
  const userStore = useUserStore()
  // 登录/验证码等公开接口不带 Authorization/X-Tenant-Id，避免残留 token 触发 TenantPropagationFilter 403。
  // 注意**不包含 logout**：退出登录必须带 token 去服务端销毁会话，否则本地清了、服务端
  // 会话还活着（共享设备/抓包场景下等于假退出），见 2026-11-21 代码审查。
  const isAuthEndpoint = isAuthEndpointUrl(config.url)
  // 单机模式零出网（硬约束，2026-11-16）：与其让它打到网关拿 401、再触发
  // "登录态失效"的连锁反应，不如在发出前就拒掉，并把原因说清楚。
  if (shouldBlockInStandalone(userStore.isStandalone, config.url)) {
    return Promise.reject(
      new Error(STANDALONE_BLOCK_MESSAGE)
    ) as unknown as InternalAxiosRequestConfig
  }
  if (config.headers) {
    const patch = authHeaderPatch({
      isAuthEndpoint,
      token: userStore.token,
      tenantId: userStore.tenantId
    })
    Object.assign(config.headers, patch)
    // 无条件携带：登录等未携带 token 的请求同样需要网关识别客户端类型
    config.headers['X-Client-Type'] = 'desktop'
    if (config.method === 'get' && config.params) {
      config.params._t = Date.now()
    }
    config.headers['X-Request-ID'] = `${Date.now()}-${Math.random().toString(36).substring(2, 11)}`
  }
  return config
})

http.interceptors.response.use(
  (response: AxiosResponse) => {
    const { data, status } = response
    // 拿到网关响应 = 网关可达（在线模式的"离线模式"状态以此为准，不信 navigator.onLine）
    syncOfflineStateFromNetwork(true)
    if (data instanceof Blob) return response
    if (status >= 200 && status < 300) {
      if (data && typeof data === 'object' && 'code' in data) {
        const { code, msg, message } = data
        if (code === 200 || code === 0 || code === '0' || code === '200') {
          return response
        }
        if (code === 401 || code === '401') {
          handleAuthFailure(data, response.config)
          const err = new Error('登录已过期，请重新登录') as BusinessError
          err.code = 401
          err.data = data
          return Promise.reject(err)
        }
        const error = new Error(msg || message || '业务错误') as BusinessError
        error.code = code
        error.data = data
        throw error
      }
      return response
    }
    return response
  },
  (error: AxiosError) => {
    const status = error.response?.status
    if (status === 401) {
      handleAuthFailure(error.response?.data, error.config)
      return Promise.reject(error)
    }
    if (status) {
      // 有响应就说明网关可达：用服务端文案覆盖 axios 默认的 "Request failed with status code 500"
      const serverMessage = extractServerMessage(error.response?.data, '')
      if (serverMessage) error.message = serverMessage
    } else {
      const decision = classifyTransportFailure({
        hasResponse: false,
        canceled: error.code === 'ERR_CANCELED',
        message: error.message
      })
      if (decision.setOffline) syncOfflineStateFromNetwork(false)
      if (decision.message) error.message = decision.message
    }
    return Promise.reject(error)
  }
)

/**
 * API 基础地址：Tauri 环境为用户配置的网关地址（默认 http://localhost:9999），
 * 纯浏览器 dev 为 ''（走 vite proxy）
 */
export function getBaseURL(): string {
  return getApiBaseUrl()
}

export interface PageParams {
  pageNum?: number
  pageSize?: number
  sortField?: string
  sortOrder?: 'asc' | 'desc'
}

export interface PageResult<T = any> {
  list: T[]
  total: number
  pageNum: number
  pageSize: number
  pages?: number
}

export default http
