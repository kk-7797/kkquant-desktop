// 网关 LLM Provider（第二阶段联调）：把对话转发到 kk-ai 网关，使 Agent 的 LLM 推理走后端。
// 两种模式：
//  ① 配置了 agentTeamCode：POST /ai/agent-team/execute-by-code/{code}
//     —— 服务端多角色 Agent 编排，工具在后端真实执行（策略/回测/交易/风控等），返回 finalAnswer。
//  ② 默认：POST /ai/generate/strategy/dialog（非流式）或 /strategy/dialog/stream（SSE 流式）
//     —— kk-ai 通用对话/策略生成，服务端可做策略相关 MCP 编排，返回 message / sourceCode / mcpCalls。
// 注：网关不是 OpenAI 兼容端点，不返回 tool_calls，故本 Provider 仅产出文本；
//     工具编排由网关侧完成（模式①）或由前端本地工具完成（模式②下 Agent 不触发本地工具）。
// 多轮记忆：kk-ai 按 sessionId 在 Redis 维护会话历史（30 分钟 TTL），前端持久化 sessionId，
//     每次请求带上即可实现跨轮上下文；清空对话时由 chat store 调 clearGatewaySession() 重置。

import { getBackendApi, getToken, resolveApiBase, API_BASE_LS_KEY } from '../runtime/deps'
import type { ChatCompletion, ChatMessage, McpToolDef, ToolCall } from '../types'
import { classifyTask } from './ModelRouter'

const SESSION_LS = 'aquant:gatewaySessionId'
/** 工具桥接端点：单轮 LLM 推理，原样返回 tool_calls（网关不消费工具）。 */
const TOOL_BRIDGE_PATH = '/ai/generate/strategy/dialog/tool-bridge'

/**
 * 把内核 ChatMessage 转成后端 AiCompletionRequest.MessageItem 结构。
 * 后端字段：role / content / toolCalls:[{id,type:"function",function:{name,arguments}}] / toolCallId / success。
 * 只携带模型推理必需字段，不透传前端 meta/ts。
 */
function toBridgeMessages(messages: ChatMessage[]): Record<string, unknown>[] {
  return messages.map((m) => {
    const row: Record<string, unknown> = { role: m.role, content: m.content ?? '' }
    if (m.role === 'assistant' && m.toolCalls?.length) {
      row.toolCalls = m.toolCalls.map((tc) => ({
        id: tc.id,
        type: 'function',
        function: { name: tc.name, arguments: JSON.stringify(tc.arguments ?? {}) }
      }))
    }
    if (m.role === 'tool' && m.toolCallId) row.toolCallId = m.toolCallId
    return row
  })
}

/** 工具定义转后端 ToolDef：{name, description, inputSchema}（后端直接吃 JSON Schema）。 */
function toBridgeTools(tools: McpToolDef[]): Record<string, unknown>[] {
  return tools.map((t) => ({
    name: t.name,
    description: t.description,
    inputSchema: t.inputSchema
  }))
}

/**
 * 解析后端透传的 toolCalls。
 * 后端结构：{id, type:"function", function:{name, arguments:"<json string>"}}。
 * 容错：arguments 可能是对象或 JSON 字符串；name 缺失的条目丢弃，避免引擎执行空工具名。
 */
function parseBridgeToolCalls(raw: unknown): ToolCall[] {
  if (!Array.isArray(raw)) return []
  const out: ToolCall[] = []
  for (const tc of raw) {
    const fn = (tc as any)?.function
    const name = fn?.name ?? (tc as any)?.name
    if (typeof name !== 'string' || !name) continue
    let args: Record<string, unknown> = {}
    const a = fn?.arguments ?? (tc as any)?.arguments
    if (typeof a === 'string') {
      try {
        const parsed = JSON.parse(a || '{}')
        if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) args = parsed
      } catch {
        /* 坏参数 JSON → 用空对象，让工具侧报错而不是崩引擎 */
      }
    } else if (a && typeof a === 'object' && !Array.isArray(a)) {
      args = a as Record<string, unknown>
    }
    out.push({
      id: String((tc as any)?.id ?? `call_${Math.random().toString(36).slice(2)}`),
      name,
      arguments: args
    })
  }
  return out
}

function loadSessionId(): string | null {
  try {
    return localStorage.getItem(SESSION_LS)
  } catch {
    return null
  }
}

function saveSessionId(id: string) {
  try {
    localStorage.setItem(SESSION_LS, id)
  } catch {
    /* localStorage 不可用时忽略 */
  }
}

/** 清空网关会话（清空对话时调用，下一轮将开启新会话）。 */
export function clearGatewaySession() {
  try {
    localStorage.removeItem(SESSION_LS)
  } catch {
    /* ignore */
  }
}

/**
 * 提取网关返回的自然语言正文。
 * kk-ai 在 dialog（策略 JSON）场景下会把答案包在 JSON 对象里返回（如 {"answer":"..."}），
 * 直接展示会出现一串原始 JSON；这里按常见字段抽出可读文本，非 JSON 则原样返回。
 */
function extractReplyText(raw: unknown): string {
  if (raw == null) return ''
  if (typeof raw !== 'string') return String(raw)
  const s = raw.trim()
  if (s.startsWith('{') || s.startsWith('[')) {
    try {
      const o = JSON.parse(s) as Record<string, unknown>
      for (const k of ['answer', 'message', 'content', 'text', 'reply', 'summary', 'result']) {
        const v = o?.[k]
        if (typeof v === 'string' && v.trim()) return v
      }
    } catch {
      /* 非 JSON，按原文展示 */
    }
  }
  return s
}

function parseSseEvent(raw: string): { event: string; data: string } {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of raw.split(/\r?\n/)) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).replace(/^ /, ''))
  }
  return { event, data: dataLines.join('\n') }
}

/**
 * SSE 流式对话：POST /ai/generate/strategy/dialog/stream。
 * 事件：chunk（{"delta"} 增量文本）/ done（{sessionId, message} 完整结果）/ error（失败）。
 * 用 fetch 而非 axios（axios 浏览器端不支持流式读取）。
 */
async function streamDialog(
  body: Record<string, unknown>,
  signal: AbortSignal | undefined,
  onToken: (delta: string) => void
): Promise<{ message: string; sessionId?: string }> {
  let base = ''
  try {
    // 内核不依赖 Vite 类型：构建期注入值由宿主决定，读不到就当没有。
    const env = (import.meta as unknown as { env?: Record<string, string | undefined> }).env
    base = resolveApiBase(localStorage.getItem(API_BASE_LS_KEY), env?.VITE_API_BASE)
  } catch {
    /* 默认相对路径（开发代理） */
  }
  const token = getToken()
  const res = await fetch(`${base}/ai/generate/strategy/dialog/stream`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(token && token !== 'cookie-based' ? { Authorization: `Bearer ${token}` } : {})
    },
    body: JSON.stringify(body),
    signal: signal ?? null
  })
  if (!res.ok || !res.body) {
    let msg = `网关流式请求失败（${res.status}）`
    try {
      const o = JSON.parse(await res.text())
      msg = o?.msg || o?.message || msg
    } catch {
      /* 非 JSON 错误体 */
    }
    throw new Error(msg)
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buf = ''
  let message = ''
  let sessionId: string | undefined
  let accumulated = ''
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buf += decoder.decode(value, { stream: true })
    const parts = buf.split(/\r?\n\r?\n/)
    buf = parts.pop() ?? ''
    for (const rawEvent of parts) {
      const { event, data } = parseSseEvent(rawEvent)
      if (!data) continue
      if (event === 'chunk') {
        try {
          const delta = JSON.parse(data)?.delta
          if (typeof delta === 'string' && delta) {
            accumulated += delta
            onToken(delta)
          }
        } catch {
          /* 忽略坏帧 */
        }
      } else if (event === 'done') {
        try {
          const o = JSON.parse(data)
          if (typeof o?.message === 'string') message = o.message
          if (typeof o?.sessionId === 'string') sessionId = o.sessionId
        } catch {
          /* ignore */
        }
      } else if (event === 'error') {
        let m = 'AI 生成失败'
        try {
          const o = JSON.parse(data)
          m = o?.message || o?.msg || m
        } catch {
          if (data.trim()) m = data.trim()
        }
        throw new Error(m)
      }
    }
  }
  return { message: message || accumulated, sessionId }
}

export class GatewayAiProvider {
  private agentTeamCode?: string

  constructor(opts?: { agentTeamCode?: string }) {
    this.agentTeamCode = opts?.agentTeamCode
  }

  /**
   * 工具桥接：把完整 messages + tools 交给网关做一次 LLM 推理，原样取回 tool_calls。
   * 工具由客户端 AgentEngine 在自己侧执行（走原生 REST，服务端闸门不变）。
   * 内部单轮，不支持流式（流式场景工具编排交给同步桥接，文本仍可打字机由上层处理）。
   */
  private async chatWithToolBridge(
    messages: ChatMessage[],
    tools: McpToolDef[],
    signal?: AbortSignal
  ): Promise<ChatCompletion | null> {
    const res = await getBackendApi().post(
      TOOL_BRIDGE_PATH,
      {
        scene: 'assistant',
        messages: toBridgeMessages(messages),
        tools: toBridgeTools(tools),
        toolChoice: 'auto'
      },
      { timeout: 120000, ...(signal ? { signal } : {}) }
    )
    const d = (res as any)?.data ?? res ?? {}
    if (d?.ok === false && d?.error) throw new Error(`网关工具桥接返回异常：${d.error}`)
    const toolCalls = parseBridgeToolCalls(d.toolCalls)
    // 网关可能包一层 R 信封：data 才是业务体；若 d.message 存在则是错误文案
    if (!toolCalls.length && !d.content && !d.message && d.msg) {
      throw new Error(String(d.msg))
    }
    return {
      content: typeof d.content === 'string' ? d.content : null,
      toolCalls,
      model: d.modelCode || 'gateway-tool-bridge',
      usage: {
        promptTokens: d.promptTokens ?? 0,
        completionTokens: d.completionTokens ?? 0
      }
    }
  }

  async chat(
    messages: ChatMessage[],
    tools: McpToolDef[],
    signal?: AbortSignal,
    onToken?: (delta: string) => void
  ): Promise<ChatCompletion> {
    const lastUser = [...messages].reverse().find((m) => m.role === 'user')?.content ?? ''
    if (!lastUser.trim()) {
      return { content: '（空消息）', toolCalls: [], model: 'gateway-ai', usage: { promptTokens: 0, completionTokens: 0 } }
    }
    try {
      // ⓪ 工具桥接：客户端内核带了工具清单，走网关单轮推理原样取回 tool_calls，
      //    由本地 AgentEngine 执行工具（在线模式与 BYOK 直连共用同一套 ReAct 状态机）。
      //    Agent Team 模式（①）除外——它的工具已由服务端多角色编排执行，无需前端桥接。
      //    桥接失败（老版本网关无此端点/网络抖动）自动降级到下面的文本对话，保证对话可用。
      if (!this.agentTeamCode && tools.length > 0) {
        try {
          const bridged = await this.chatWithToolBridge(messages, tools, signal)
          if (bridged) {
            // 桥接是单轮非流式：若上层要打字机，把最终文本一次性吐给 onToken，
            // 让引擎创建 assistant 气泡（引擎最终以 completion.content 为准，内容不丢）。
            if (bridged.toolCalls.length === 0 && bridged.content && onToken) onToken(bridged.content)
            return bridged
          }
        } catch (e) {
          if ((e as Error)?.name === 'AbortError') throw e
          // 用户主动中断上抛；其余降级到文本对话
        }
      }

      // ① 优先：Agent Team 多角色编排（服务端执行真实工具）
      if (this.agentTeamCode) {
        const r = await getBackendApi().post(
          `/ai/agent-team/execute-by-code/${encodeURIComponent(this.agentTeamCode)}`,
          { query: lastUser },
          { timeout: 120000 }
        )
        const d = (r as any).data ?? {}
        if (d.ok === false && d.error) {
          throw new Error(`网关 Agent Team 返回异常：${d.error}`)
        }
        const finalAnswer = d.finalAnswer || d.thoughtProcess || ''
        const parts: string[] = []
        if (finalAnswer) parts.push(finalAnswer)
        if (Array.isArray(d.memberResults) && d.memberResults.length) {
          parts.push('\n\n— 多角色论证 —')
          for (const m of d.memberResults) {
            parts.push(`\n• ${m.member || m.role || '成员'}：${m.result || ''}`)
          }
        }
        return {
          content: parts.join('\n'),
          toolCalls: [],
          model: 'gateway-team',
          usage: { promptTokens: 0, completionTokens: 0 }
        }
      }
      // ② 默认：网关对话（LLM 推理经 kk-ai）
      // scene 按意图选择：策略类需求走 dialog（返回结构化策略 JSON → sourceCode），
      // 其余走 assistant（通用中文对话，直接返回自然语言），避免把闲聊塞进策略 JSON 模式。
      const scene = classifyTask(lastUser) === 'CODE_GEN' ? 'dialog' : 'assistant'
      const sessionId = loadSessionId()

      // ②a assistant 场景支持 SSE 流式（打字机效果）；
      //     dialog 场景是 JSON 响应模式，chunk 为 JSON 片段无法增量渲染，保持非流式。
      if (scene === 'assistant' && onToken) {
        try {
          const r = await streamDialog(
            { message: lastUser, scene, ...(sessionId ? { sessionId } : {}) },
            signal,
            onToken
          )
          if (r.sessionId) saveSessionId(r.sessionId)
          return {
            content: extractReplyText(r.message) || '（网关未返回内容）',
            toolCalls: [],
            model: 'gateway-ai',
            usage: { promptTokens: 0, completionTokens: 0 }
          }
        } catch (e) {
          // 用户主动停止直接上抛；其余流式失败（部分浏览器/代理对 SSE 长连接
          // 支持不佳，表现为 net::ERR_ABORTED / Failed to fetch）自动降级为非流式重试，
          // 保证对话可用。已推送的增量文本会被非流式完整结果覆盖（引擎以 completion.content 为准）。
          if ((e as Error)?.name === 'AbortError') throw e
        }
      }

      // ②b 非流式对话
      const res = await getBackendApi().post(
        '/ai/generate/strategy/dialog',
        { message: lastUser, scene, ...(sessionId ? { sessionId } : {}) },
        { timeout: 120000 }
      )
      const d = (res as any).data ?? {}
      if (d.sessionId) saveSessionId(d.sessionId)
      const parts: string[] = []
      const text = extractReplyText(d.message)
      if (text) parts.push(text)
      // dialog 场景解析出策略时返回 sourceCode（此前误用 strategyCode 标识符，展示成一行代码名）。
      if (d.sourceCode) {
        const title = d.suggestedName ? `已生成策略「${d.suggestedName}」` : '已生成策略'
        parts.push(`${title}：\n\n\`\`\`python\n${d.sourceCode}\n\`\`\``)
      }
      if (Array.isArray(d.warnings) && d.warnings.length) parts.push(`⚠ ${d.warnings.join('；')}`)
      if (Array.isArray(d.mcpCalls) && d.mcpCalls.length) {
        const names = d.mcpCalls
          .map((c: any) => (typeof c === 'string' ? c : c?.tool || c?.name))
          .filter(Boolean)
        if (names.length) parts.push(`（网关侧已执行工具：${names.join('、')}）`)
      }
      return {
        content: parts.join('\n\n') || '（网关未返回内容）',
        toolCalls: [],
        model: d.modelCode || 'gateway-ai',
        usage: { promptTokens: 0, completionTokens: 0 }
      }
    } catch (e: any) {
      // 用户主动中断直接上抛（引擎按 AbortError 处理，不进错误条）；
      // 其余错误上抛给引擎走 onError → 错误条 + 重试，而不是伪装成一条 AI 回复。
      if ((e as Error)?.name === 'AbortError') throw e
      const msg =
        e?.response?.data?.msg || e?.response?.data?.message || e?.message || '网关 LLM 调用失败'
      throw new Error(msg)
    }
  }
}
