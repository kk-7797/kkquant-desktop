/**
 * 把 axios / 网关错误翻成人能读的短句。
 *
 * 起因（2026-11-29 真机反馈）：登录后工作台报「净值曲线读取失败：
 * Request failed with status code 503」，用户看不出是服务没部署、还是自己网络坏了。
 * 这里只做「状态码 → 人话」的映射，不吞错误；调用方仍自己决定要不要重试。
 */

/** 取 HTTP 状态码：优先 response.status，其次从 axios 文案里兜底解析。 */
export function httpStatusOf(reason: unknown): number | null {
  const resp = (reason as { response?: { status?: number } } | null)?.response
  const status = resp?.status
  if (typeof status === 'number' && Number.isFinite(status)) return status
  const msg = (reason as { message?: string } | null)?.message
  const hit = typeof msg === 'string' ? msg.match(/status code (\d{3})/i) : null
  return hit ? Number(hit[1]) : null
}

/**
 * 生成一句面向用户的错误说明。
 * @param what 读的是什么（如「净值曲线」），用于拼句首
 */
export function describeApiError(reason: unknown, what: string): string {
  const status = httpStatusOf(reason)
  if (status === 503) return `${what}暂时读不到：云端服务未就绪（503），稍后会自动重试`
  if (status === 401 || status === 403) return `${what}暂时读不到：登录状态已失效，请重新登录`
  if (status === 404) return `${what}暂时读不到：云端还没有这个接口（404），服务可能未部署`
  if (status === 502 || status === 504) return `${what}暂时读不到：云端网关超时（${status}），稍后会自动重试`
  if (status != null) return `${what}暂时读不到（HTTP ${status}）`
  const msg = (reason as { message?: string } | null)?.message
  if (typeof msg === 'string' && msg.trim()) return `${what}暂时读不到：${msg}`
  return `${what}暂时读不到：服务不可达`
}
