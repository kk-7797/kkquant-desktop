// LLM 供应商客户端（BYOK 直连，设计 §8.2）。
// 归一化为统一的 ChatProvider 接口：输入消息 + 工具清单，返回 ChatCompletion（归一化 tool_calls）。
// 支持 OpenAI 兼容端点（OpenAI / DeepSeek / GLM / 自定义）与 Anthropic 两种协议。

import type { ChatCompletion, ChatMessage, McpToolDef, ModelConfig, ToolCall } from '../types'

/** 宿主注入的 HTTP 实现：桌面端用它走 Rust 受控代理，浏览器/测试默认用原生 fetch。 */
export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>

export interface ChatProviderOptions {
  config: ModelConfig
  model: string
  /** 非流式请求的 HTTP 实现；不传则用原生 fetch。 */
  fetchImpl?: FetchLike
  /** 流式请求的 HTTP 实现；不传则复用 fetchImpl。 */
  streamFetchImpl?: FetchLike
}

/**
 * 统一 Base URL 口径：允许用户填域名、/v1、/v2，或直接粘完整 endpoint。
 * LongCat 文档的 `https://api.longcat.chat/openai` 实际要走 `/openai/v1/...`，这里补齐。
 */
function normalizeProviderBase(baseUrl: string): string {
  let base = (baseUrl || '').trim().replace(/\/+$/, '')
  base = base.replace(/\/chat\/completions$/i, '')
  base = base.replace(/\/v1\/messages$/i, '')
  base = base.replace(/\/+$/, '')
  const m = base.match(/^(https?:\/\/[^/]+)(\/.*)?$/i)
  if (!m) return base
  const root = m[1]
  const path = (m[2] || '').replace(/\/+$/, '')
  if (!path || path === '/openai') return `${root}${path}/v1`
  return base
}

function providerEndpoint(baseUrl: string, protocol: 'openai' | 'anthropic'): string {
  const base = normalizeProviderBase(baseUrl)
  if (protocol === 'anthropic') {
    return /\/v1$/i.test(base) ? `${base}/messages` : `${base}/v1/messages`
  }
  return `${base}/chat/completions`
}

/** 用户可能把 `Bearer ` 一起粘进 Key；请求头只应出现一次 Bearer。 */
function cleanApiKey(key: string): string {
  return (key || '').trim().replace(/^Bearer\s+/i, '').trim()
}

/**
 * 流式请求的"空闲看门狗"：每收到一段数据就 touch()，超过 idleMs 没有任何字节就 abort。
 *
 * 没有它的时候，模型端点假死/Base URL 写错/被防火墙丢包，界面上会一直停在"正在回复"，
 * 用户感知就是"点一下就卡死"。这里只在真正无数据时才中止，正常长回答不受影响。
 */
function createIdleWatchdog(idleMs: number) {
  const controller = new AbortController()
  let timer: ReturnType<typeof setTimeout> | null = null
  let timedOut = false
  const arm = () => {
    if (timer) clearTimeout(timer)
    timer = setTimeout(() => {
      timedOut = true
      controller.abort()
    }, idleMs)
  }
  arm()
  return {
    signal: controller.signal,
    timedOut: () => timedOut,
    touch: arm,
    abort: () => controller.abort(),
    dispose: () => {
      if (timer) clearTimeout(timer)
      timer = null
    }
  }
}

export interface ChatProvider {
  chat(
    messages: ChatMessage[],
    tools: McpToolDef[],
    signal?: AbortSignal,
    onToken?: (delta: string) => void
  ): Promise<ChatCompletion>
}

function roleToOpenAI(role: ChatMessage['role']): 'system' | 'user' | 'assistant' | 'tool' {
  return role
}

function toOpenAITools(tools: McpToolDef[]) {
  return tools.map((t) => ({
    type: 'function',
    function: {
      name: t.name,
      description: t.description,
      parameters: t.inputSchema
    }
  }))
}

export class OpenAICompatibleProvider implements ChatProvider {
  private config: ModelConfig
  private model: string
  private fetchImpl: FetchLike
  private streamFetchImpl: FetchLike

  constructor(opts: ChatProviderOptions) {
    this.config = opts.config
    this.model = opts.model
    this.fetchImpl = opts.fetchImpl ?? ((input, init) => fetch(input, init))
    this.streamFetchImpl = opts.streamFetchImpl ?? this.fetchImpl
  }

  async chat(
    messages: ChatMessage[],
    tools: McpToolDef[],
    signal?: AbortSignal,
    onToken?: (delta: string) => void
  ): Promise<ChatCompletion> {
    const body: Record<string, unknown> = {
      model: this.model,
      messages: messages.map((m) => this.mapMessage(m)),
      tools: toOpenAITools(tools),
      tool_choice: 'auto',
      temperature: 0.3,
      stream: !!onToken
    }
    if (onToken) return this.streamChat(body, signal, onToken)
    const resp = await this.fetchImpl(providerEndpoint(this.config.baseUrl, 'openai'), {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${cleanApiKey(this.config.apiKey)}`,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(body),
      signal
    })
    const text = await resp.text()
    if (!resp.ok) throw new Error(`http ${resp.status}: ${text.slice(0, 500)}`)
    let data: any
    try {
      data = JSON.parse(text)
    } catch {
      throw new Error(`模型返回非 JSON：${text.slice(0, 200)}`)
    }
    const choice = data.choices?.[0]
    const msg = choice?.message ?? {}
    const toolCalls: ToolCall[] = (msg.tool_calls ?? []).map((tc: any) => ({
      id: tc.id,
      name: tc.function?.name,
      arguments: safeParse(tc.function?.arguments ?? '{}')
    }))
    const usage = data.usage ?? {}
    return {
      content: msg.content ?? null,
      toolCalls,
      model: data.model ?? this.model,
      usage: {
        promptTokens: usage.prompt_tokens ?? 0,
        completionTokens: usage.completion_tokens ?? 0
      }
    }
  }

  private mapMessage(m: ChatMessage): Record<string, unknown> {
    if (m.role === 'tool') {
      return { role: 'tool', tool_call_id: m.toolCallId, content: m.content }
    }
    if (m.role === 'assistant' && m.toolCalls?.length) {
      return {
        role: 'assistant',
        content: m.content || null,
        tool_calls: m.toolCalls.map((tc) => ({
          id: tc.id,
          type: 'function',
          function: { name: tc.name, arguments: JSON.stringify(tc.arguments) }
        }))
      }
    }
    return { role: roleToOpenAI(m.role), content: m.content }
  }

  /**
   * 流式分支：请求 stream:true，逐块读取 SSE，解析 data: 行；
   * 文本增量通过 onToken 回调实时上抛，tool_calls 按 index 累加重建。
   * 仅兼容 OpenAI 格式的供应商支持；其余供应商忽略 onToken，按整段返回。
   */
  private async streamChat(
    body: Record<string, unknown>,
    signal: AbortSignal | undefined,
    onToken: (delta: string) => void
  ): Promise<ChatCompletion> {
    const idleMs = 30000
    const wd = createIdleWatchdog(idleMs)
    if (signal) {
      if (signal.aborted) wd.abort()
      else signal.addEventListener('abort', () => wd.abort(), { once: true })
    }
    const resp = await this.streamFetchImpl(providerEndpoint(this.config.baseUrl, 'openai'), {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${cleanApiKey(this.config.apiKey)}`,
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(body),
      signal: wd.signal
    })
    if (!resp.ok || !resp.body) {
      wd.dispose()
      const text = await resp.text().catch(() => '')
      throw new Error(`stream http ${resp.status}: ${text}`)
    }
    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''
    let content = ''
    let model = this.model
    const toolAcc = new Map<number, { id?: string; name?: string; args: string }>()
    while (true) {
      let chunkValue: Uint8Array | undefined
      let chunkDone = false
      try {
        const chunk = await reader.read()
        chunkValue = chunk.value
        chunkDone = chunk.done
      } catch (e) {
        wd.dispose()
        if (wd.timedOut()) {
          throw new Error(
            `模型响应超时（${Math.round(idleMs / 1000)}s 没收到任何数据，请检查 Base URL / 密钥 / 网络）：${this.config.baseUrl}`
          )
        }
        throw e
      }
      if (chunkDone) break
      wd.touch()
      buf += decoder.decode(chunkValue, { stream: true })
      const lines = buf.split('\n')
      buf = lines.pop() ?? ''
      for (const line of lines) {
        const t = line.trim()
        if (!t.startsWith('data:')) continue
        const data = t.slice(5).trim()
        if (data === '[DONE]') continue
        let json: any
        try {
          json = JSON.parse(data)
        } catch {
          continue
        }
        if (json.model) model = json.model
        const delta = json.choices?.[0]?.delta ?? {}
        if (delta.content) {
          content += delta.content
          onToken(delta.content)
        }
        const tcs = delta.tool_calls
        if (Array.isArray(tcs)) {
          for (const call of tcs) {
            const idx = call.index ?? 0
            const acc = toolAcc.get(idx) ?? { args: '' }
            if (call.id) acc.id = call.id
            if (call.function?.name) acc.name = call.function.name
            if (call.function?.arguments) acc.args += call.function.arguments
            toolAcc.set(idx, acc)
          }
        }
      }
    }
    const toolCalls: ToolCall[] = []
    for (const [, acc] of toolAcc) {
      toolCalls.push({
        id: acc.id ?? `call_${Math.random().toString(36).slice(2)}`,
        name: acc.name ?? '',
        arguments: safeParse(acc.args)
      })
    }
    wd.dispose()
    return { content: content || null, toolCalls, model, usage: { promptTokens: 0, completionTokens: 0 } }
  }
}

export class AnthropicProvider implements ChatProvider {
  private config: ModelConfig
  private model: string
  private fetchImpl: FetchLike
  private streamFetchImpl: FetchLike

  constructor(opts: ChatProviderOptions) {
    this.config = opts.config
    this.model = opts.model
    this.fetchImpl = opts.fetchImpl ?? ((input, init) => fetch(input, init))
    this.streamFetchImpl = opts.streamFetchImpl ?? this.fetchImpl
  }

  async chat(
    messages: ChatMessage[],
    tools: McpToolDef[],
    signal?: AbortSignal,
    onToken?: (delta: string) => void
  ): Promise<ChatCompletion> {
    // Anthropic 协议：system 单独传，tools 结构不同，tool_call 以 content block 表达。
    const system = messages.find((m) => m.role === 'system')?.content ?? ''
    const conv = messages
      .filter((m) => m.role !== 'system')
      .map((m) => this.mapMessage(m))
    const body: Record<string, unknown> = {
      model: this.model,
      max_tokens: 4096,
      system,
      messages: conv,
      tools: tools.map((t) => ({
        name: t.name,
        description: t.description,
        input_schema: t.inputSchema
      }))
    }
    if (onToken) return this.streamChat(body, signal, onToken)
    const resp = await this.fetchImpl(providerEndpoint(this.config.baseUrl, 'anthropic'), {
      method: 'POST',
      headers: {
        'x-api-key': cleanApiKey(this.config.apiKey),
        'anthropic-version': '2023-06-01',
        'Content-Type': 'application/json'
      },
      body: JSON.stringify(body),
      signal
    })
    const text = await resp.text()
    if (!resp.ok) throw new Error(`http ${resp.status}: ${text.slice(0, 500)}`)
    let data: any
    try {
      data = JSON.parse(text)
    } catch {
      throw new Error(`模型返回非 JSON：${text.slice(0, 200)}`)
    }
    const content = data.content ?? []
    let textOut: string | null = null
    const toolCalls: ToolCall[] = []
    for (const block of content) {
      if (block.type === 'text') textOut = (textOut ?? '') + block.text
      if (block.type === 'tool_use') {
        toolCalls.push({
          id: block.id,
          name: block.name,
          arguments: block.input ?? {}
        })
      }
    }
    const usage = data.usage ?? {}
    return {
      content: textOut,
      toolCalls,
      model: data.model ?? this.model,
      usage: {
        promptTokens: usage.input_tokens ?? 0,
        completionTokens: usage.output_tokens ?? 0
      }
    }
  }

  /**
   * Anthropic 流式分支：请求带 stream:true，逐块读取 SSE（event/data 行）；
   * 文本增量经 onToken 实时上抛，tool_use 以 content_block 表达，按
   * content_block_start / input_json_delta / content_block_stop 累积参数。
   */
  private async streamChat(
    body: Record<string, unknown>,
    signal: AbortSignal | undefined,
    onToken: (delta: string) => void
  ): Promise<ChatCompletion> {
    const resp = await this.streamFetchImpl(providerEndpoint(this.config.baseUrl, 'anthropic'), {
      method: 'POST',
      headers: {
        'x-api-key': cleanApiKey(this.config.apiKey),
        'anthropic-version': '2023-06-01',
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ ...body, stream: true }),
      signal
    })
    if (!resp.ok || !resp.body) {
      const text = await resp.text().catch(() => '')
      throw new Error(`stream http ${resp.status}: ${text}`)
    }
    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''
    let content = ''
    let model = this.model
    let promptTokens = 0
    let completionTokens = 0
    const toolAcc: { id?: string; name?: string; args: string }[] = []
    let current: { id?: string; name?: string; args: string } | null = null
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      const lines = buf.split('\n')
      buf = lines.pop() ?? ''
      for (const line of lines) {
        const t = line.trim()
        if (!t.startsWith('data:')) continue
        const data = t.slice(5).trim()
        if (data === '[DONE]') continue
        let json: any
        try {
          json = JSON.parse(data)
        } catch {
          continue
        }
        switch (json.type) {
          case 'message_start':
            if (json.message?.model) model = json.message.model
            if (json.message?.usage?.input_tokens) promptTokens = json.message.usage.input_tokens
            break
          case 'content_block_start':
            if (json.content_block?.type === 'tool_use') {
              current = { id: json.content_block.id, name: json.content_block.name, args: '' }
            } else {
              current = null
            }
            break
          case 'content_block_delta':
            if (json.delta?.type === 'text_delta' && json.delta.text) {
              content += json.delta.text
              onToken(json.delta.text)
            } else if (json.delta?.type === 'input_json_delta' && json.delta.partial_json) {
              if (current) current.args += json.delta.partial_json
            }
            break
          case 'content_block_stop':
            if (current) {
              toolAcc.push(current)
              current = null
            }
            break
          case 'message_delta':
            if (json.usage?.output_tokens) completionTokens = json.usage.output_tokens
            break
          case 'error':
            throw new Error(
              `anthropic stream error: ${json.error?.message ?? JSON.stringify(json.error)}`
            )
        }
      }
    }
    const toolCalls: ToolCall[] = toolAcc.map((acc, i) => ({
      id: acc.id ?? `toolu_${i}`,
      name: acc.name ?? '',
      arguments: safeParse(acc.args)
    }))
    return { content: content || null, toolCalls, model, usage: { promptTokens, completionTokens } }
  }

  private mapMessage(m: ChatMessage): Record<string, unknown> {
    if (m.role === 'tool') {
      return {
        role: 'user',
        content: [
          {
            type: 'tool_result',
            tool_use_id: m.toolCallId,
            content: m.content
          }
        ]
      }
    }
    if (m.role === 'assistant' && m.toolCalls?.length) {
      return {
        role: 'assistant',
        content: [
          ...(m.content ? [{ type: 'text', text: m.content }] : []),
          ...m.toolCalls.map((tc) => ({
            type: 'tool_use',
            id: tc.id,
            name: tc.name,
            input: tc.arguments
          }))
        ]
      }
    }
    return { role: m.role, content: m.content }
  }
}

// createProvider 已移到 ./providerRegistry：按 providerType 查注册表，
// 未知类型直接报错而不是默认当成 OpenAI 兼容端点。

function safeParse(s: string): Record<string, unknown> {
  try {
    return JSON.parse(s || '{}')
  } catch {
    return {}
  }
}
