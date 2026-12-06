/**
 * 登录失败分流：把 axios 错误翻成「下一步该做什么」，而不是把后端原文糊到提示条上。
 *
 * 深度测试里三种失败长得很像但处理完全不同：
 *   - 连不上 / 超时   → 地址错或服务没起，要去「服务器设置」改网关；
 *   - 404 / 405       → 那个地址不是 KK 服务端（常见于只起了个占位服务）；
 *   - 401 / 400 / 403 → 账号密码不对或没有该空间权限；
 *   - 5xx             → 服务端自己崩了，跟账号无关。
 */
export interface LoginErrorView {
  /** 一句话结论，直接进 ElMessage */
  text: string
  /** 去哪修：不解问题时给的第二句话，可为空 */
  hint: string
  /** 归类：用固定枚举，方便后面按类埋点或加「打开服务器设置」按钮 */
  kind: 'network' | 'endpoint' | 'credentials' | 'server' | 'unknown'
}

interface AxiosLikeError {
  message?: string
  code?: string
  response?: { status?: number; data?: { message?: string; msg?: string; error?: string } | string }
}

function backendMessage(err: AxiosLikeError): string {
  const data = err.response?.data
  if (typeof data === 'string') {
    // Rust 代理路径有时把响应体原样交回，axios 不会帮我们解析成对象
    const text = data.trim()
    if (!text) return ''
    try {
      const parsed = JSON.parse(text) as { message?: string; msg?: string; error?: string }
      return String(parsed.message || parsed.msg || parsed.error || '').trim()
    } catch {
      return text.slice(0, 160)
    }
  }
  return String(data?.message || data?.msg || data?.error || '').trim()
}

export function resolveLoginError(err: unknown, apiBaseUrl = ''): LoginErrorView {
  const e = (err ?? {}) as AxiosLikeError
  const status = e.response?.status
  const base = apiBaseUrl ? `（${apiBaseUrl}）` : ''
  const raw = backendMessage(e)

  if (status == null) {
    // 没有 response：先认 axios 的网络类错误码，再退化到文案匹配；
    // 别把一条普通业务异常也误判成「连不上」，那样会把用户引去改网关。
    const code = String(e.code || '').toUpperCase()
    const msg = String(e.message || '')
    const networkish =
      ['ECONNABORTED', 'ETIMEDOUT', 'ERR_NETWORK', 'ECONNREFUSED', 'ENOTFOUND', 'ERR_CONNECTION_REFUSED'].includes(code) ||
      /timeout|network error|connection|refused|failed to fetch/i.test(msg)
    if (!networkish) {
      return { kind: 'unknown', text: msg || '登录失败，请重试', hint: '' }
    }
    if (code === 'ECONNABORTED' || /timeout/i.test(msg)) {
      return { kind: 'network', text: `连接服务端超时${base}`, hint: '检查网关地址与网络后重试，或先在「服务器设置」里改成可用的地址。' }
    }
    return { kind: 'network', text: `连不上服务端${base}`, hint: '确认服务端已启动、地址与端口正确；可在登录页「服务器设置」里修改。' }
  }

  if (status === 404 || status === 405) {
    return {
      kind: 'endpoint',
      text: `这个地址没有登录接口${base}`,
      hint: '多半是网关指向了别的服务。请改成 KK 服务端的地址（形如 http://host:端口）后再试。'
    }
  }

  if (status === 401 || status === 403) {
    return { kind: 'credentials', text: raw || '账号或密码不对', hint: '注意大小写与空格；连续失败多次可能被限流，稍等再试。' }
  }

  if (status === 400) {
    const hint = raw
      ? '服务端拒绝了这组参数：核对用户名/密码与租户或空间；刚改过密码请用新密码。'
      : '服务端只回了 HTTP 400、没给原因：先确认该网关上有这个账号，或直接用单机模式（不需要登录）。'
    return { kind: 'credentials', text: raw || '登录参数被拒绝（HTTP 400）', hint }
  }

  if (status >= 500) {
    return { kind: 'server', text: `服务端出错（HTTP ${status}）`, hint: '这不是账号问题：稍后重试，或把这段提示发给服务端维护者。' }
  }

  return { kind: 'unknown', text: raw || (e.message || '登录失败，请重试'), hint: '' }
}
