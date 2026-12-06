/**
 * axios 自定义 adapter（Tauri 环境）
 *
 * 将 axios 请求转发到 tauri-plugin-http（Rust 侧 reqwest），
 * 彻底绕过 webview 的 CORS 限制（生产构建 webview origin 为
 * tauri://localhost / http://tauri.localhost，不在网关 CORS 白名单内）。
 *
 * 保留 axios 拦截器、validateStatus、timeout 语义，
 * 现有 api/modules/* 调用代码零改动。
 */
import { AxiosError, AxiosHeaders, type AxiosAdapter, type AxiosResponse, type InternalAxiosRequestConfig } from 'axios'
import { platformFetch } from '@/config/server'

/** 序列化 GET 参数（含 base.ts 注入的 _t 缓存戳） */
function buildUrl(config: InternalAxiosRequestConfig): string {
  let url = config.url ?? ''
  const base = config.baseURL ?? ''
  if (base && !/^https?:\/\//.test(url)) url = base + url
  if (config.params) {
    const qs = new URLSearchParams()
    Object.entries(config.params as Record<string, unknown>).forEach(([k, v]) => {
      if (v !== undefined && v !== null) qs.append(k, String(v))
    })
    const s = qs.toString()
    if (s) url += (url.includes('?') ? '&' : '?') + s
  }
  return url
}

/** 提取请求头（AxiosHeaders 实例 → 普通 record） */
function extractHeaders(config: InternalAxiosRequestConfig): Record<string, string> {
  const headers: Record<string, string> = {}
  if (config.headers) {
    const plain = AxiosHeaders.from(config.headers).toJSON() as Record<string, unknown>
    for (const [k, v] of Object.entries(plain)) {
      if (v !== undefined && v !== null) headers[k] = String(v)
    }
  }
  return headers
}

export const tauriAdapter: AxiosAdapter = async (config) => {
  const url = buildUrl(config)
  const controller = new AbortController()


  // axios 超时：超时即 abort，语义与默认 adapter 一致
  // （项目内未使用 axios 请求级取消，无需透传外部 signal）
  let timeoutTimer: ReturnType<typeof setTimeout> | null = null
  if (config.timeout && config.timeout > 0) {
    timeoutTimer = setTimeout(() => {
      controller.abort()
    }, config.timeout)
  }

  const onResponse = (status: number, statusText: string, data: unknown, raw: unknown): AxiosResponse => ({
    data,
    status,
    statusText,
    headers: {},
    config,
    request: raw
  })

  try {
    // body：axios 在 adapter 之前已完成 transformRequest 序列化
    const body = config.data === undefined ? undefined : (config.data as BodyInit)

    const resp = await platformFetch(url, {
      // axios 的 method 一律小写；HTTP 方法区分大小写，小写会被网关当成扩展方法
      // 直接 400（且无响应体），必须转成大写再发。
      method: (config.method ?? 'get').toUpperCase(),
      headers: extractHeaders(config),
      body,
      signal: controller.signal
    })

    const text = await resp.text()
    let data: unknown = text
    try {
      // 与后端 R<T> JSON 契约一致；非 JSON（文本/空）保持原样
      if (text) data = JSON.parse(text)
    } catch {
      // 保留原始文本
    }

    // 诊断：4xx/5xx 只记录 URL、状态码与响应体长度，禁止落请求头或响应体（含凭证/个人信息）
    if (resp.status >= 400) {
      try { await (await import('@tauri-apps/plugin-log')).error(`[adapter] ${config.method ?? 'GET'} ${url} -> ${resp.status} ${resp.statusText} bodyLen=${text.length}`) } catch { /* ignore */ }
    }

    const response = onResponse(resp.status, resp.statusText, data, resp)

    const validate = config.validateStatus ?? ((s: number) => s >= 200 && s < 300)
    if (!validate(resp.status)) {
      throw new AxiosError(
        `Request failed with status code ${resp.status}`,
        resp.status === 401 ? AxiosError.ERR_BAD_REQUEST : String(resp.status),
        config,
        resp,
        response
      )
    }

    return response
  } catch (e) {
    if (e instanceof AxiosError) throw e

    // 网络错误的具体原因（URL 不在 http scope、相对地址、连接被拒）会被下面的统一
    // 文案盖住，线上排障只能靠这条日志。只记 url 与原因，不落请求头。
    const detail = e instanceof Error ? `${e.name}: ${e.message}` : String(e)
    try {
      const log = await import('@tauri-apps/plugin-log')
      await log.error(`[adapter] ${config.method ?? 'GET'} ${url} -> ${detail}`)
    } catch { /* 日志不可用时忽略 */ }

    // AbortError / 网络错误 → 统一 AxiosError（与浏览器 fetch 错误文案对齐）
    const aborted = e instanceof DOMException && e.name === 'AbortError'
    const err = new AxiosError(
      aborted ? 'timeout of ' + (config.timeout ?? 0) + 'ms exceeded' : '网络连接失败，请检查网络设置',
      aborted ? AxiosError.ECONNABORTED : 'ERR_NETWORK',
      config
    )
    throw err
  } finally {
    if (timeoutTimer) clearTimeout(timeoutTimer)
  }
}
