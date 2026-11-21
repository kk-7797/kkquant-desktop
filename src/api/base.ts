import axios, { type AxiosInstance, type AxiosRequestConfig, type InternalAxiosRequestConfig, type AxiosResponse, type AxiosError } from 'axios'
import { useUserStore } from '@/stores/user'
import { useDesktopStore } from '@/stores/desktop'
import router from '@/router'
import { getApiBaseUrl, isTauriEnv } from '@/config/server'
import { tauriAdapter } from './tauri-adapter'
import { ElMessage } from 'element-plus'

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

/** 单机模式（零出网）的拒绝文案：拦截器抛、响应拦截器都要认这一句，别改字面 */
export const STANDALONE_BLOCK_MESSAGE =
  '单机模式不连接服务端：该功能需要切到在线模式并登录后使用'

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

/**
 * 401 认证失败处理（P0-1 加固，与 kk-vue config.ts 同步）
 * 区分基础设施故障（"认证服务暂不可用"）与真正登录失效，避免单点故障踢全局。
 */
let lastLogoutAt = 0
const LOGOUT_DEDUP_MS = 1000
const AUTH_SERVICE_UNAVAILABLE_KEYWORDS = ['认证服务暂不可用']

function isAuthServiceUnavailable(data: unknown): boolean {
  if (!data || typeof data !== 'object') return false
  const msg = (data as BackendResponseBody)?.msg || (data as BackendResponseBody)?.message
  if (typeof msg !== 'string') return false
  return AUTH_SERVICE_UNAVAILABLE_KEYWORDS.some(kw => msg.includes(kw))
}

function handleAuthFailure(data?: unknown, requestConfig?: AxiosRequestConfig): void {
  const serverMessage = (data as BackendResponseBody)?.msg || (data as BackendResponseBody)?.message || '登录已过期，请重新登录'

  if (isAuthServiceUnavailable(data)) {
    ElMessage.error(serverMessage)
    return
  }

  if (requestConfig && (requestConfig as Record<string, unknown>).skipAuthRedirect) {
    ElMessage.error(serverMessage)
    return
  }

  const now = Date.now()
  if (now - lastLogoutAt < LOGOUT_DEDUP_MS) {
    return
  }
  lastLogoutAt = now

  const userStore = useUserStore()
  // 只清凭证，不把模式切成单机：401 是"要重新登录"，不是"用户改用单机模式"
  userStore.expireLogin()
  // 单机模式没有账号，绝不能被任意一次云侧 401 送到登录页：单机下所有云端能力都该
  // 在能力矩阵里就拦住（到这里的请求本身是缺陷），把人踢去 /login 只会让用户看到
  // "单机模式却在要登录"的错乱界面。
  if (userStore.isStandalone) return
  // 记下当前页面：重新登录后回跳原位，别让人从"策略运行详情"被踢回工作台首页
  const current = router.currentRoute.value
  if (current && current.path !== '/login' && current.path !== '/login-entry' && current.name) {
    userStore.setRedirectPath(current.fullPath)
  }
  router.push('/login')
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
  const isAuthEndpoint = typeof config.url === 'string' && /\/auth\/(login|captcha|refresh)/.test(config.url)
  // 单机模式零出网（硬约束，2026-11-16）：这个 axios 实例只会打云端网关，单机模式下
  // 任何一次走它都说明调用的功能本该被能力矩阵挡住。与其让它打到网关拿 401、再触发
  // "登录态失效"的连锁反应，不如在发出前就拒掉，并把原因说清楚。登录等公开接口放行。
  if (userStore.isStandalone && !isAuthEndpoint) {
    return Promise.reject(
      new Error(STANDALONE_BLOCK_MESSAGE)
    ) as unknown as InternalAxiosRequestConfig
  }
  if (!isAuthEndpoint && userStore.token && config.headers) {
    config.headers.Authorization = `Bearer ${userStore.token}`
    if (userStore.tenantId) {
      config.headers['X-Tenant-Id'] = userStore.tenantId
    }
  }
  if (config.headers) {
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
      const data = error.response?.data as BackendResponseBody | undefined
      const serverMessage = data?.msg || data?.message
      if (typeof serverMessage === 'string' && serverMessage.trim()) {
        error.message = serverMessage.trim()
      }
    } else if (
      error.code !== 'ERR_CANCELED' &&
      // 单机模式在请求拦截器里主动拒掉的那条，别被下面这句通用文案盖掉——
      // "网络连接失败"会让人去查网线，实际是模式边界
      !String(error.message || '').startsWith(STANDALONE_BLOCK_MESSAGE)
    ) {
      // 连响应都没有：网关不可达（掉线 / 网关没起 / 地址填错），离线态由这里置上
      syncOfflineStateFromNetwork(false)
      error.message = '网络连接失败，请检查网络设置'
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