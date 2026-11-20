/**
 * 宿主依赖注入点（W5-0）。
 *
 * agent-core 是从 `apps/Agent/src/core` 抽出来的独立包，**不允许**再反向引用
 * 宿主 App 的 `@/services/api`、`@/stores/user`——否则抽包就只是复制，换一个
 * 宿主（kk-desktop / 手机壳）立刻编译不过。
 *
 * 宿主在启动时调用一次 `configureAgentCore({...})` 注入三件事：
 * - `backendApi`：带鉴权与信封解包的 HTTP 客户端（网关 REST 用）；
 * - `getToken`：取当前登录 token（流式 fetch 手工拼 Authorization 用）；
 * - `resolveApiBase`：计算网关基地址（默认相对路径，走 Vite 代理）。
 *
 * 没注入就调用网关型能力时**抛错而不是静默降级**——一个连不上后端的
 * Agent 假装答完，比直接报错更难排查。
 */
export interface AgentBackendApi {
  get: <T = unknown>(url: string, config?: unknown) => Promise<T>
  post: <T = unknown>(url: string, body?: unknown, config?: unknown) => Promise<T>
}

export interface AgentCoreHost {
  backendApi?: AgentBackendApi
  getToken?: () => string | null
  resolveApiBase?: (fromStorage: string | null, fromEnv?: string) => string
}

const NOT_CONFIGURED =
  'AGENT_CORE_NOT_CONFIGURED：未注入宿主依赖，先调用 configureAgentCore({ backendApi, getToken, resolveApiBase })'

/** 运行时网关地址的本地覆盖键（宿主可自定义同名键覆盖） */
export const API_BASE_LS_KEY = 'aquant:apiBase'

let host: AgentCoreHost = {}

export function configureAgentCore(next: AgentCoreHost): void {
  host = { ...host, ...next }
}

export function resetAgentCoreHost(): void {
  host = {}
}

export function getBackendApi(): AgentBackendApi {
  if (!host.backendApi) throw new Error(NOT_CONFIGURED)
  return host.backendApi
}

export function getToken(): string | null {
  return host.getToken ? host.getToken() : null
}

/** 基地址：宿主给了实现就用宿主的，否则退回空串（相对路径，走代理）。 */
export function resolveApiBase(fromStorage: string | null, fromEnv?: string): string {
  if (host.resolveApiBase) return host.resolveApiBase(fromStorage, fromEnv)
  return ''
}
