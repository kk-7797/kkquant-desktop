/**
 * 设置页「高级设置」折叠区在两种模式下的副标题文案。
 *
 * 单机模式下这块内容（服务端 AI 渠道、Agent 接入令牌）本来就配不了，
 * 副标题必须先把这件事说出来，而不是让用户点开才看到一句"属于在线能力"。
 */
export function advancedSectionHint(hasRealLogin: boolean): string {
  return hasRealLogin ? '服务端渠道、接入令牌、工具执行模式' : '需登录在线模式后才可配置'
}

/**
 * MCP 工具连不上时，影响的不是"这个开关"，而是 Agent 能不能调工具：
 * 行情、回测、下单这些动作全走工具通道。所以失败要写清后果和该去检查哪儿。
 */
export function mcpFailureHint(hasRealLogin: boolean, apiBaseUrl = ''): string {
  if (hasRealLogin) {
    const base = apiBaseUrl ? `（${apiBaseUrl}）` : ''
    return `工具走后端网关${base}：连不上时 Agent 调不了行情、回测与下单。先在登录页「服务器设置」确认地址可通，再回来重试。`
  }
  return '工具走本机引擎：先到上方「本机运行环境」确认引擎已响应（Python 与依赖就绪），再回来重试。'
}

export function mcpSuccessLabel(count: number): string {
  return `${count} 个工具可用`
}

/** 接入令牌行的权限范围展示所需的最小结构 */
export interface TokenScopeView {
  scopeNames: string[]
  tradeEnabled: boolean
}

/**
 * 令牌 scope 行文案：多个权限名用「/」拼接；开通交易权限时追加「（含交易）」；
 * 无 scope 且未开通交易时兜底显示占位符，避免空白一格。
 */
export function tokenScopeText(token: TokenScopeView): string {
  const names = Array.isArray(token.scopeNames) ? token.scopeNames.join('/') : ''
  return token.tradeEnabled ? `${names}（含交易）` : names || '—'
}

/** 云端区块（渠道健康 / 接入令牌）读不到数据时给用户看的东西 */
export interface CloudLoadError {
  /** 一句话结论 */
  title: string
  /** 下一步该做什么 */
  hint: string
  kind: 'network' | 'endpoint' | 'auth' | 'server' | 'unknown'
}

interface AxiosLikeError {
  message?: string
  code?: string
  response?: { status?: number; data?: { message?: string; msg?: string; error?: string } }
}

const NOUN = { channels: '渠道健康', tokens: '接入令牌' } as const

function rawMessage(e: AxiosLikeError): string {
  const data = e.response?.data
  return String(data?.message || data?.msg || data?.error || e.message || '').trim()
}

/**
 * 渠道健康表 / 令牌表的失败态：以前渠道表失败会静默变成「暂无渠道」，
 * 令牌表只糊一条 "读取失败：网络连接失败" —— 都看不出是"没数据"还是"连不上"，
 * 也不知道该改哪儿。这里统一翻成「结论 + 地址 + 下一步」。
 */
export function describeCloudLoadError(
  what: keyof typeof NOUN,
  err: unknown,
  apiBaseUrl = ''
): CloudLoadError {
  const e = (err ?? {}) as AxiosLikeError
  const noun = NOUN[what]
  const base = apiBaseUrl ? `（${apiBaseUrl}）` : ''
  const status = e.response?.status

  if (status == null) {
    const code = String(e.code || '').toUpperCase()
    const msg = String(e.message || '')
    const networkish =
      ['ECONNABORTED', 'ETIMEDOUT', 'ERR_NETWORK', 'ECONNREFUSED', 'ENOTFOUND', 'ERR_CONNECTION_REFUSED'].includes(code) ||
      /timeout|network error|connection|refused|failed to fetch/i.test(msg)
    if (networkish) {
      return {
        kind: 'network',
        title: `连不上服务端${base}`,
        hint: `${noun}要请求服务端才能读到。确认服务端已启动、地址与端口正确（可在登录页「服务器设置」里改），再点重试。`
      }
    }
    return { kind: 'unknown', title: `读取${noun}失败`, hint: rawMessage(e) || '接口异常，稍后重试。' }
  }

  if (status === 404 || status === 405) {
    return {
      kind: 'endpoint',
      title: `这个地址没有${noun}接口${base}`,
      hint: '多半是网关指向了别的服务；改成 KK 服务端地址后重试。'
    }
  }

  if (status === 401 || status === 403) {
    return {
      kind: 'auth',
      title: `登录态已失效${base}`,
      hint: '重新登录再刷新；令牌与渠道管理需要在线账号权限。'
    }
  }

  if (status >= 500) {
    return {
      kind: 'server',
      title: `服务端出错（HTTP ${status}）`,
      hint: '跟账号无关：稍后重试，或把这条提示发给服务端维护者。'
    }
  }

  return { kind: 'unknown', title: `读取${noun}失败（HTTP ${status}）`, hint: rawMessage(e) || '稍后重试。' }
}
