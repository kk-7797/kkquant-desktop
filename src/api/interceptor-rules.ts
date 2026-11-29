/**
 * `api/base.ts` 的拦截器决策规则（纯函数，不碰 store / router / axios）。
 *
 * 为什么要抽出来（P3-3）：`base.ts` 过去在模块顶层 `import router`，导致所有
 * `api/*` 的消费者在单测里都间接加载真实路由，四个测试文件各自写过
 * "为什么要 mock createRouter"的注释。把"该做什么动作"变成纯函数之后，
 * 路由与 store 只在 base.ts 里接线，规则本身可以脱离应用上下文断言。
 */

export const LOGIN_PATH = '/login'
/** 登录页的两个入口路径：已经在这两个页面上再刷新时不需要记回跳地址 */
export const LOGIN_ENTRY_PATHS = ['/login', '/login-entry']
export const DEFAULT_AUTH_EXPIRED_MESSAGE = '登录已过期，请重新登录'
export const NETWORK_FAILURE_MESSAGE = '网络连接失败，请检查网络设置'
/** 401 去重窗口：并发请求同时 401 时只处理第一次 */
export const LOGOUT_DEDUP_MS = 1000

const AUTH_SERVICE_UNAVAILABLE_KEYWORDS = ['认证服务暂不可用']
const AUTH_ENDPOINT_PATTERN = /\/auth\/(login|captcha|refresh)/

export interface RouteSnapshot {
  path: string
  fullPath: string
  name: string | null
}

export interface AuthFailureInput {
  /** 401 响应体（业务码在 body.code 里） */
  data: unknown
  /** 请求配置上的 skipAuthRedirect：调用方自己处理登录失效（如后台静默刷新） */
  skipAuthRedirect: boolean
  /** 当前是单机模式：没有账号，不能被任何云端 401 送到登录页 */
  standalone: boolean
  /** 上一次真正触发登出的时间戳（0 表示没有） */
  lastLogoutAt: number
  now: number
  dedupMs?: number
  /** 当前路由快照；非应用上下文（测试/启动早期）为 null */
  current: RouteSnapshot | null
}

export type AuthFailureDecision =
  /** 只提示，不动登录态（基础设施故障 / 调用方自处理） */
  | { kind: 'notice'; message: string }
  /** 去重窗口内的重复 401 */
  | { kind: 'ignore'; reason: 'dedup' }
  /** 清凭证；rememberPath 表示要记住当前页，navigateTo 为 null 表示不跳 */
  | { kind: 'expire'; now: number; rememberPath: boolean; navigateTo: string | null }

function bodyOf(data: unknown): { msg?: unknown; message?: unknown } | null {
  if (!data || typeof data !== 'object') return null
  return data as { msg?: unknown; message?: unknown }
}

/** 服务端文案优先用 msg，其次 message，最后兜底 */
export function extractServerMessage(data: unknown, fallback = DEFAULT_AUTH_EXPIRED_MESSAGE): string {
  const body = bodyOf(data)
  const msg = body?.msg
  if (typeof msg === 'string' && msg.trim()) return msg.trim()
  const message = body?.message
  if (typeof message === 'string' && message.trim()) return message.trim()
  return fallback
}

/** 网关自身故障（"认证服务暂不可用"）不等于用户登录失效，不能踢全局 */
export function isAuthServiceUnavailable(data: unknown): boolean {
  const body = bodyOf(data)
  const raw = body?.msg ?? body?.message
  if (typeof raw !== 'string') return false
  return AUTH_SERVICE_UNAVAILABLE_KEYWORDS.some(kw => raw.includes(kw))
}

export function decideAuthFailure(input: AuthFailureInput): AuthFailureDecision {
  const message = extractServerMessage(input.data)

  if (isAuthServiceUnavailable(input.data)) return { kind: 'notice', message }
  if (input.skipAuthRedirect) return { kind: 'notice', message }

  const dedupMs = input.dedupMs ?? LOGOUT_DEDUP_MS
  if (input.lastLogoutAt > 0 && input.now - input.lastLogoutAt < dedupMs) {
    return { kind: 'ignore', reason: 'dedup' }
  }

  // 单机模式：凭证照清（本来就没有），但不跳登录页
  if (input.standalone) return { kind: 'expire', now: input.now, rememberPath: false, navigateTo: null }

  const current = input.current
  const onLoginPage = !current || !current.name || LOGIN_ENTRY_PATHS.includes(current.path)
  return { kind: 'expire', now: input.now, rememberPath: !onLoginPage, navigateTo: LOGIN_PATH }
}

/** 登录/验证码/刷新令牌这类公开接口不带 Authorization（含 logout 要走 token） */
export function isAuthEndpointUrl(url?: string): boolean {
  return typeof url === 'string' && AUTH_ENDPOINT_PATTERN.test(url)
}

/**
 * 单机模式零出网的硬约束：这个 axios 实例只打云端网关，单机模式下任何一次走它
 * 都说明本该被能力矩阵挡住。公开接口放行。
 */
export function shouldBlockInStandalone(isStandalone: boolean, url?: string): boolean {
  return isStandalone && !isAuthEndpointUrl(url)
}

/** 需要附加到请求头上的鉴权字段（空对象表示不附加） */
export function authHeaderPatch(input: {
  isAuthEndpoint: boolean
  token?: string | null
  tenantId?: string | null
}): Record<string, string> {
  if (input.isAuthEndpoint || !input.token) return {}
  const patch: Record<string, string> = { Authorization: `Bearer ${input.token}` }
  if (input.tenantId) patch['X-Tenant-Id'] = input.tenantId
  return patch
}

/** 单机拦截器的拒绝对文（响应侧要认它，别被"网络连接失败"盖掉） */
export const STANDALONE_BLOCK_MESSAGE =
  '单机模式不连接服务端：该功能需要切到在线模式并登录后使用'

export function isStandaloneBlockMessage(message?: string): boolean {
  return String(message || '').startsWith(STANDALONE_BLOCK_MESSAGE)
}

export interface TransportFailureDecision {
  /** 是否把界面切到"离线模式" */
  setOffline: boolean
  /** 改写错误文案；null 表示保持原样 */
  message: string | null
}

/**
 * 没有响应时的处理：只有"真的连不上网关"才置离线态；
 * 主动取消（请求被 abort）与单机拦截都不是网络故障。
 */
export function classifyTransportFailure(input: {
  hasResponse: boolean
  canceled: boolean
  message?: string
}): TransportFailureDecision {
  if (input.hasResponse) return { setOffline: false, message: null }
  if (input.canceled) return { setOffline: false, message: null }
  if (isStandaloneBlockMessage(input.message)) return { setOffline: false, message: null }
  return { setOffline: true, message: NETWORK_FAILURE_MESSAGE }
}
