// Agent 内核的 HTTP 适配层：把 Agent 侧「backendApi」的语义（res.data 直接是业务数据）
// 架在 kk-desktop 既有的 axios 实例上，从而继承 Bearer / X-Tenant-Id / X-Client-Type /
// Tauri 适配器 / 401 统一处理等能力，避免 Agent 内核自带一套鉴权逻辑。

import type { AxiosResponse } from 'axios'
import http, { getBaseURL } from '@/api/base'

export interface ApiEnvelope<T = any> {
  code: number
  msg?: string
  message?: string
  data: T
}

/** 解包 R<T> 信封：调用方拿到 { data: 业务数据 }，与 Agent 侧 backendApi 的用法保持一致。 */
async function unwrap<T>(p: Promise<AxiosResponse>): Promise<{ data: T }> {
  const resp = await p
  const body: any = resp?.data
  if (body && typeof body === 'object' && 'code' in body) {
    return { data: body.data as T }
  }
  return { data: body as T }
}

export const backendApi = {
  get<T = any>(url: string, config?: Record<string, unknown>): Promise<{ data: T }> {
    return unwrap<T>(http.get(url, config))
  },
  post<T = any>(url: string, data?: unknown, config?: Record<string, unknown>): Promise<{ data: T }> {
    return unwrap<T>(http.post(url, data, config))
  },
  delete<T = any>(url: string, config?: Record<string, unknown>): Promise<{ data: T }> {
    return unwrap<T>(http.delete(url, config))
  },
}

// 供 gatewayProvider 的 fetch 流式请求使用（axios 无法读流）。
export const API_BASE_LS_KEY = 'kk:apiBase'

export function resolveApiBase(_stored: string | null, _envBase?: string): string {
  return getBaseURL()
}

export default http
