/**
 * 模型接口地址的兼容层。
 *
 * 各家「OpenAI 兼容」的 Base URL 口径并不统一：
 * - OpenAI/DeepSeek：`https://api.deepseek.com/v1`
 * - 讯飞 MaaS：`https://maas-api.cn-huabei-1.xf-yun.com/v2`
 * - LongCat：文档写 `https://api.longcat.chat/openai`，实际请求是 `/openai/v1/chat/completions`
 * - 也经常有人直接把完整 `/chat/completions` 粘进来
 *
 * 这里不猜服务商，只做三件事：去掉尾巴、补齐常见版本段、生成同 host 的候选路径。
 */
export type ModelProtocol = 'openai' | 'anthropic'

const CHAT_COMPLETIONS = '/chat/completions'
const ANTHROPIC_MESSAGES = '/v1/messages'

/** 归一化用户填写的 Base URL：允许带完整 endpoint、尾部斜杠。 */
export function normalizeModelBaseUrl(raw: string): string {
  let url = raw.trim().replace(/\/+$/, '')
  if (!url) return ''
  // 用户直接粘贴完整接口地址时，去掉 endpoint，回到 Base URL。
  url = url.replace(/\/chat\/completions$/i, '')
  url = url.replace(/\/v1\/messages$/i, '')
  url = url.replace(/\/+$/, '')
  // OpenAI 兼容服务的惯例是带版本段；根路径和 LongCat 的 /openai 都补 /v1。
  // 已经有 /v1、/v2 或自定义 /api 之类路径的不动，避免把用户特意填的路径改坏。
  if (!url) return ''
  try {
    const u = new URL(url)
    const path = u.pathname.replace(/\/+$/, '')
    if (!path || path === '/openai') {
      u.pathname = `${path}/v1`.replace(/\/{2,}/g, '/')
      return u.toString().replace(/\/+$/, '')
    }
  } catch {
    // 非标准 URL 交给调用方报错，这里不强行拼
  }
  return url
}

/** 生成最终请求地址。Anthropic 兼容两种写法：域名 或 已经带 /v1 的地址。 */
export function modelChatEndpoint(baseUrl: string, protocol: ModelProtocol): string {
  const base = normalizeModelBaseUrl(baseUrl)
  if (!base) return ''
  if (protocol === 'anthropic') {
    return /\/v1$/i.test(base) ? `${base}/messages` : `${base}${ANTHROPIC_MESSAGES}`
  }
  return `${base}${CHAT_COMPLETIONS}`
}

/**
 * 测试连通性时按顺序尝试的地址。只换同 host 的版本段，不跨域、不把密钥发给别的服务。
 * 解决「v1 路由存在但模型只挂在 v2」「LongCat 文档少写 /v1」这类差异。
 */
export function modelChatCandidates(baseUrl: string, protocol: ModelProtocol): string[] {
  const primary = modelChatEndpoint(baseUrl, protocol)
  if (!primary) return []
  const out = [primary]

  if (protocol === 'openai') {
    if (/\/v1\/chat\/completions$/i.test(primary)) {
      out.push(primary.replace(/\/v1\/chat\/completions$/i, '/v2/chat/completions'))
    } else if (/\/v2\/chat\/completions$/i.test(primary)) {
      out.push(primary.replace(/\/v2\/chat\/completions$/i, '/v1/chat/completions'))
    } else {
      // 没有版本段（例如只填了域名或 /api）：补一个 /v1 再试。
      out.push(primary.replace(/\/chat\/completions$/i, '/v1/chat/completions'))
    }
  }

  return [...new Set(out)]
}

/** 从实际成功的 endpoint 反推可保存的 Base URL。 */
export function baseUrlFromEndpoint(endpoint: string, protocol: ModelProtocol): string {
  if (protocol === 'anthropic') {
    return endpoint.replace(/\/v1\/messages$/i, '').replace(/\/+$/, '')
  }
  return endpoint.replace(/\/chat\/completions$/i, '').replace(/\/+$/, '')
}

/** 清理用户从文档/聊天窗口复制来的 Key：去掉包裹引号和误带的 Bearer 前缀。 */
export function normalizeApiKey(raw: string): string {
  let key = (raw || '').trim()
  if (
    (key.startsWith('"') && key.endsWith('"')) ||
    (key.startsWith("'") && key.endsWith("'"))
  ) {
    key = key.slice(1, -1).trim()
  }
  return key.replace(/^Bearer\s+/i, '').trim()
}

/** 把服务端错误体压成一句可操作的提示，保留原始 detail 方便排查。 */
export function explainModelHttpError(status: number, body: string, endpoint = ''): string {
  const raw = (body || '').trim()
  let detail = raw.slice(0, 240)
  try {
    const json = JSON.parse(raw)
    detail =
      json?.error?.message ||
      json?.message ||
      json?.error?.code ||
      json?.code ||
      detail
  } catch {
    // 非 JSON 就保留原文
  }
  if (status === 401 && /无效的\s*AppId|invalid_app_id/i.test(raw)) {
    if (/longcat/i.test(endpoint)) {
      return 'LongCat不识别这把 Key（HTTP 401）：这是 AppId 格式，不是 LongCat API Key。请到 LongCat 控制台「API Keys」重新创建 Key'
    }
    return '该服务不识别这把 Key（HTTP 401）：它看起来是 AppId 格式，请确认复制的是 API Key，而不是 AppId/Secret'
  }
  if (status === 401 && /apikey not found|hmac signature/i.test(raw)) {
    const scope = /xf-yun\.com/i.test(endpoint) ? '讯飞' : '该服务'
    return `${scope}没有识别这把 API Key（HTTP 401）：请确认 Key 与 Base URL 属于同一家服务商，且不要带 Bearer 前缀`
  }
  const suffix = detail ? `：${detail}` : ''
  if (status === 401) return `密钥无效或没有带上（HTTP 401）${suffix}`
  if (status === 403) return `密钥无权限，或账号未开通该模型（HTTP 403）${suffix}`
  if (status === 404) return `接口路径或模型不存在（HTTP 404）${suffix}`
  if (status === 429) return `限流或额度不足（HTTP 429）${suffix}`
  if (status === 400 || status === 422) return `请求参数或模型不兼容（HTTP ${status}）${suffix}`
  if (status >= 500) return `模型服务端错误（HTTP ${status}）${suffix}`
  return `HTTP ${status}${suffix}`
}
