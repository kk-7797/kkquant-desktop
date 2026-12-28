import { describe, it, expect, afterEach } from 'vitest'
import { AgentEngine, buildSystemPrompt } from '../agent/AgentEngine'
import { ModelRouter } from '../llm/ModelRouter'
import { MemoryStore } from '../mcp/store'
import { MCPClient } from '../mcp/MCPClient'
import { dispatchTool, TOOL_DEFS } from '../mcp/localTools'
import { classifyTask } from '../llm/ModelRouter'
import { runStrategySignal } from '../sandbox/SandboxRunner'
import { OpenAICompatibleProvider, AnthropicProvider, type ChatProvider } from '../llm/providers'
import { createProvider } from '../llm/providerRegistry'
import type { ChatCompletion, ChatMessage, ModelConfig } from '../types'

// 假 Provider：第一轮返回一个工具调用，第二轮返回最终文本。
class FakeProvider implements ChatProvider {
  private calls = 0
  constructor(private toolName: string, private toolArgs: Record<string, unknown>) {}
  async chat(): Promise<ChatCompletion> {
    this.calls++
    if (this.calls === 1) {
      return {
        content: null,
        toolCalls: [{ id: 'c1', name: this.toolName, arguments: this.toolArgs }]
      }
    }
    return { content: '已为你完成回测并解读。', toolCalls: [] }
  }
}

const cfg: ModelConfig = {
  id: 'c1',
  vendor: 'deepseek',
  providerType: 'openai',
  label: 'DeepSeek',
  apiKey: 'x',
  baseUrl: 'https://api.deepseek.com',
  models: [{ id: 'deepseek-chat', label: 'V3', capabilities: { toolUse: true, minContextK: 64 }, price: { inputPerM: 0.27, outputPerM: 1.1 }, tier: 7 }],
  priority: 5,
  enabled: true
}

describe('ModelRouter', () => {
  it('分类 CODE_GEN 任务', () => {
    expect(classifyTask('生成一个 RSI 策略代码')).toBe('CODE_GEN')
  })
  it('cost 优先把低价模型排前面', () => {
    const router = new ModelRouter([cfg])
    const picks = router.select('CODE_GEN', 'cost')
    expect(picks[0].model).toBe('deepseek-chat')
  })
})

describe('backtest.run', () => {
  // 一段可被沙箱执行的 RSI 策略（返回 generate_signal 函数，使用正向下标）。
  const RSI_CODE = `return function generate_signal(prices, params){
    const period = parseInt(params.period ?? 14);
    const oversold = parseFloat(params.oversold ?? 30);
    const overbought = parseFloat(params.overbought ?? 70);
    if (prices.length < period + 1) return 0;
    let g=0,l=0;
    const start = prices.length - period;
    for(let i=start;i<prices.length;i++){const d=prices[i]-prices[i-1]; if(d>0)g+=d; else l-=d;}
    const rs=(g/period)/(l/period+1e-9);
    const rsi=100-100/(1+rs);
    if(rsi<oversold)return 1; if(rsi>overbought)return -1; return 0;
  }`

  it('执行用户策略代码，产出可复现绩效且样本外占比 >= 30%', async () => {
    const store = new MemoryStore()
    const cv = (await dispatchTool(
      'strategy.create_version',
      { projectId: 'pBT', code: RSI_CODE, paramSchema: {} },
      { store, userId: 'u' }
    )) as any
    const r1 = (await dispatchTool('backtest.run', { versionId: cv.versionId, days: 365 }, { store, userId: 'u' })) as any
    const r2 = (await dispatchTool('backtest.run', { versionId: cv.versionId, days: 365 }, { store, userId: 'u' })) as any
    expect(r1.metrics).toEqual(r2.metrics)
    const outRatio = r1.metrics.sampleOut / (r1.metrics.sampleIn + r1.metrics.sampleOut)
    expect(outRatio).toBeGreaterThanOrEqual(0.3)
    expect(r1.equityCurve.length).toBe(365)
    expect(typeof r1.metrics.sharpe).toBe('number')
    expect(r1.metrics.trades).toBeGreaterThan(0)
  })

  it('未知版本号抛 VERSION_NOT_FOUND', async () => {
    const store = new MemoryStore()
    await expect(
      dispatchTool('backtest.run', { versionId: 'nope', days: 30 }, { store, userId: 'u' })
    ).rejects.toThrow(/VERSION_NOT_FOUND/)
  })

  it('strategy.create_version 存储不可变版本', async () => {
    const store = new MemoryStore()
    const res = (await dispatchTool('strategy.create_version', { projectId: 'p1', code: RSI_CODE, paramSchema: {} }, { store, userId: 'u' })) as any
    expect(res.versionNo).toBe(1)
    const hist = (await dispatchTool('strategy.get_history', { projectId: 'p1' }, { store, userId: 'u' })) as any
    expect(hist.length).toBe(1)
  })
})

describe('SandboxRunner', () => {
  it('正常策略代码返回信号', async () => {
    const code = 'return function generate_signal(prices, p){ return prices.length>3 ? 1 : 0 }'
    const r = await runStrategySignal(code, { prices: [1, 2, 3, 4], params: {} })
    expect(r.ok).toBe(true)
    expect(r.signal).toBe(1)
  })
  it('静态扫描拦截禁用符号', async () => {
    const r = await runStrategySignal('require("fs")', { prices: [], params: {} })
    expect(r.ok).toBe(false)
    expect(r.blocked).toContain('require')
  })
})

describe('AgentEngine ReAct 循环', () => {
  it('执行工具调用后回填并给出最终回复', async () => {
    const store = new MemoryStore()
    const mcp = new MCPClient({ mode: 'local', store, userId: 'u' })
    const engine = new AgentEngine({
      router: new ModelRouter([cfg]),
      mcp,
      systemPrompt: 'sys',
      tools: TOOL_DEFS,
      providerFactory: () => new FakeProvider('backtest.run', { versionId: 'v1', days: 30 })
    })
    const messages: ChatMessage[] = []
    let toolRun = false
    const appended = await engine.run([], '帮我跑回测', { modelOverride: { config: cfg, model: 'deepseek-chat' } }, {
      onMessage: (m) => messages.push(m),
      onToolResult: () => (toolRun = true)
    })
    expect(toolRun).toBe(true)
    const final = messages[messages.length - 1]
    expect(final.content).toContain('回测')
    // 工具结果作为 tool 消息并入返回的历史（供下一轮上下文完整）
    expect(appended.some((m) => m.role === 'tool')).toBe(true)
  })
})

describe('ScriptedProvider 演示模式', () => {
  const demoCfg: ModelConfig = {
    id: 'demo',
    vendor: 'custom',
    providerType: 'scripted',
    label: 'demo',
    apiKey: '',
    baseUrl: '',
    models: [
      {
        id: 'demo-scripted',
        label: 'S',
        capabilities: { toolUse: true, minContextK: 8 },
        price: { inputPerM: 0, outputPerM: 0 },
        tier: 5
      }
    ],
    priority: 1,
    enabled: true
  }
  const RSI_CODE = `return function generate_signal(prices, p){
    const period = parseInt(p.period ?? 14);
    const oversold = parseFloat(p.oversold ?? 30);
    const overbought = parseFloat(p.overbought ?? 70);
    if (prices.length < period + 1) return 0;
    let g=0,l=0; const start = prices.length - period;
    for(let i=start;i<prices.length;i++){const d=prices[i]-prices[i-1]; if(d>0)g+=d; else l-=d;}
    const rs=(g/period)/(l/period+1e-9); const rsi=100-100/(1+rs);
    if(rsi<oversold)return 1; if(rsi>overbought)return -1; return 0;
  }`

  it('完整跑通 生成策略 -> 回测 -> 解读，无需密钥', async () => {
    const store = new MemoryStore()
    const mcp = new MCPClient({ mode: 'local', store, userId: 'u' })
    const engine = new AgentEngine({
      router: new ModelRouter([]),
      mcp,
      systemPrompt: 'sys',
      tools: TOOL_DEFS,
      providerFactory: (c, m) => createProvider(c, m)
    })
    const appended = await engine.run([], '做一个 RSI 超买卖的 BTC 策略，止损 5%', {
      modelOverride: { config: demoCfg, model: 'demo-scripted' }
    }, {})

    const createMsg = appended.find((m) => m.role === 'tool' && m.content.includes('versionId'))
    const btMsg = appended.find((m) => m.role === 'tool' && m.content.includes('metrics'))
    expect(createMsg).toBeTruthy()
    expect(btMsg).toBeTruthy()

    const assistants = appended.filter((m) => m.role === 'assistant')
    const summary = assistants[assistants.length - 1]
    expect(summary.content).toMatch(/夏普|回撤|胜率/)
  })

  it('"重跑"指令基于已有版本触发新的回测', async () => {
    const store = new MemoryStore()
    const mcp = new MCPClient({ mode: 'local', store, userId: 'u' })
    const cv = (await dispatchTool(
      'strategy.create_version',
      { projectId: 'p', code: RSI_CODE, paramSchema: {} },
      { store, userId: 'u' }
    )) as any
    const seedBt = (await dispatchTool('backtest.run', { versionId: cv.versionId, days: 365 }, { store, userId: 'u' })) as any

    const history: ChatMessage[] = [
      { role: 'user', content: '做一个 RSI 策略' },
      { role: 'assistant', content: '已创建', toolCalls: [{ id: 't1', name: 'strategy.create_version', arguments: {} }] },
      { role: 'tool', toolCallId: 't1', content: JSON.stringify(cv) },
      { role: 'assistant', content: '已回测', toolCalls: [{ id: 't2', name: 'backtest.run', arguments: {} }] },
      { role: 'tool', toolCallId: 't2', content: JSON.stringify(seedBt) },
      { role: 'assistant', content: '解读' }
    ]
    const engine = new AgentEngine({
      router: new ModelRouter([]),
      mcp,
      systemPrompt: 's',
      tools: TOOL_DEFS,
      providerFactory: (c, m) => createProvider(c, m)
    })
    const appended = await engine.run(history, '超卖改 25、止损 3% 重跑', {
      modelOverride: { config: demoCfg, model: 'demo-scripted' }
    }, {})
    const newBt = appended.find((m) => m.role === 'tool' && m.content.includes('metrics'))
    expect(newBt).toBeTruthy()
  })
})

describe('ModelRouter.select 排序与过滤', () => {
  const cheap = {
    ...cfg,
    id: 'cheap',
    models: [{ ...cfg.models[0], id: 'cheap-m', price: { inputPerM: 0.1, outputPerM: 0.1 }, tier: 1 }]
  }
  const premium = {
    ...cfg,
    id: 'premium',
    models: [
      {
        ...cfg.models[0],
        id: 'prem',
        price: { inputPerM: 10, outputPerM: 40 },
        tier: 10,
        capabilities: { toolUse: true, minContextK: 200 }
      }
    ]
  }

  it('cost 优先把低价模型排前', () => {
    const picks = new ModelRouter([premium, cheap]).select('CODE_GEN', 'cost')
    expect(picks[0].model).toBe('cheap-m')
  })
  it('quality 优先把高档位模型排前', () => {
    const picks = new ModelRouter([premium, cheap]).select('CODE_GEN', 'quality')
    expect(picks[0].model).toBe('prem')
  })
  it('LONG_CTX 过滤掉上下文下限不足的模型', () => {
    const lowCtx = {
      ...cfg,
      id: 'low',
      models: [{ ...cfg.models[0], id: 'low-m', capabilities: { toolUse: true, minContextK: 8 } }]
    }
    const picks = new ModelRouter([lowCtx, premium]).select('LONG_CTX', 'balanced')
    expect(picks.find((c) => c.model === 'low-m')).toBeUndefined()
    expect(picks.find((c) => c.model === 'prem')).toBeDefined()
  })
})

describe('dispatchTool 未知工具', () => {
  it('抛出 UNKNOWN_TOOL', async () => {
    const store = new MemoryStore()
    await expect(dispatchTool('nope', {}, { store, userId: 'u' })).rejects.toThrow(/UNKNOWN_TOOL/)
  })
})

describe('AgentEngine 中断', () => {
  it('signal 已 abort 时抛出 AbortError 且不降级重试', async () => {
    let calls = 0
    const engine = new AgentEngine({
      router: new ModelRouter([cfg]),
      mcp: new MCPClient({ mode: 'local', store: new MemoryStore(), userId: 'u' }),
      systemPrompt: 'x',
      maxIterations: 3,
      tools: [],
      providerFactory: () => ({
        chat: async (_m: any, _t: any, signal?: AbortSignal) => {
          calls++
          if (signal?.aborted) throw Object.assign(new Error('aborted'), { name: 'AbortError' })
          return { content: 'hi', toolCalls: [] }
        }
      })
    })
    const ac = new AbortController()
    ac.abort()
    await expect(
      engine.run([{ role: 'user', content: 'hi', ts: 0 }], 'hi', { signal: ac.signal }, {})
    ).rejects.toMatchObject({ name: 'AbortError' })
    // 中断在循环起始即被检查，未发起任何 Provider / 网络调用，且不触发降级重试。
    expect(calls).toBe(0)
  })
})

describe('OpenAICompatibleProvider 流式 SSE', () => {
  const cfg: ModelConfig = {
    id: 'c',
    vendor: 'openai',
    providerType: 'openai',
    label: 'c',
    apiKey: 'x',
    baseUrl: 'https://api.openai.com',
    models: [{ id: 'gpt', label: 'g', capabilities: { toolUse: true, minContextK: 8 }, price: { inputPerM: 0, outputPerM: 0 }, tier: 5 }],
    priority: 1,
    enabled: true
  }
  const originalFetch = (globalThis as any).fetch
  function mockSSE(chunks: string[]) {
    const enc = new TextEncoder()
    const stream = new ReadableStream({
      start(ctrl) {
        for (const c of chunks) ctrl.enqueue(enc.encode(c))
        ctrl.close()
      }
    })
    ;(globalThis as any).fetch = async () => new Response(stream)
  }
  afterEach(() => {
    ;(globalThis as any).fetch = originalFetch
  })

  it('逐字流式累积 content 并回调 onToken', async () => {
    mockSSE([
      'data: {"model":"gpt","choices":[{"delta":{"content":"你好"}}]}\n\n',
      'data: {"choices":[{"delta":{"content":"世界"}}]}\n\n',
      'data: [DONE]\n\n'
    ])
    const p = new OpenAICompatibleProvider({ config: cfg, model: 'gpt' })
    const deltas: string[] = []
    const r = await p.chat([{ role: 'user', content: 'hi', ts: 0 }], [], undefined, (d) => deltas.push(d))
    expect(deltas).toEqual(['你好', '世界'])
    expect(r.content).toBe('你好世界')
    expect(r.toolCalls.length).toBe(0)
  })

  it('重建流式 tool_calls（按 index 累加 arguments）', async () => {
    mockSSE([
      'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"backtest.run","arguments":""}}]}}]}\n\n',
      'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"{\\"a\\":1}"}}]}}]}\n\n',
      'data: [DONE]\n\n'
    ])
    const p = new OpenAICompatibleProvider({ config: cfg, model: 'gpt' })
    const r = await p.chat([{ role: 'user', content: 'hi', ts: 0 }], [], undefined, () => {})
    expect(r.toolCalls.length).toBe(1)
    expect(r.toolCalls[0].name).toBe('backtest.run')
    expect(r.toolCalls[0].arguments).toEqual({ a: 1 })
  })
})

describe('AnthropicProvider 流式 SSE', () => {
  const cfg: ModelConfig = {
    id: 'a',
    vendor: 'anthropic',
    providerType: 'anthropic',
    label: 'a',
    apiKey: 'x',
    baseUrl: 'https://api.anthropic.com',
    models: [
      { id: 'claude', label: 'c', capabilities: { toolUse: true, minContextK: 8 }, price: { inputPerM: 0, outputPerM: 0 }, tier: 5 }
    ],
    priority: 1,
    enabled: true
  }
  const originalFetch = (globalThis as any).fetch
  function mockSSE(chunks: string[]) {
    const enc = new TextEncoder()
    const stream = new ReadableStream({
      start(ctrl) {
        for (const c of chunks) ctrl.enqueue(enc.encode(c))
        ctrl.close()
      }
    })
    ;(globalThis as any).fetch = async () => new Response(stream)
  }
  afterEach(() => {
    ;(globalThis as any).fetch = originalFetch
  })

  it('文本增量与 tool_use content block 累积', async () => {
    mockSSE([
      'event: message_start\ndata: {"type":"message_start","message":{"model":"claude-x","usage":{"input_tokens":5}}}\n\n',
      'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text"}}\n\n',
      'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"你好"}}\n\n',
      'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"世界"}}\n\n',
      'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
      'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_1","name":"backtest.run"}}\n\n',
      'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"a\\":1}"}}\n\n',
      'event: content_block_stop\ndata: {"type":"content_block_stop","index":1}\n\n',
      'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":7}}\n\n',
      'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    ])
    const p = new AnthropicProvider({ config: cfg, model: 'claude' })
    const deltas: string[] = []
    const r = await p.chat([{ role: 'user', content: 'hi', ts: 0 }], [], undefined, (d) => deltas.push(d))
    expect(deltas).toEqual(['你好', '世界'])
    expect(r.content).toBe('你好世界')
    expect(r.model).toBe('claude-x')
    expect(r.toolCalls.length).toBe(1)
    expect(r.toolCalls[0].name).toBe('backtest.run')
    expect(r.toolCalls[0].arguments).toEqual({ a: 1 })
    expect(r.usage).toEqual({ promptTokens: 5, completionTokens: 7 })
  })
})

describe('OpenAICompatibleProvider 非流式', () => {
  const cfg: ModelConfig = {
    id: 'c',
    vendor: 'openai',
    providerType: 'openai',
    label: 'c',
    apiKey: 'x',
    baseUrl: 'https://api.openai.com',
    models: [{ id: 'gpt', label: 'g', capabilities: { toolUse: true, minContextK: 8 }, price: { inputPerM: 0, outputPerM: 0 }, tier: 5 }],
    priority: 1,
    enabled: true
  }

  it('使用注入的 fetchImpl，而不是浏览器裸 fetch', async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = []
    const fetchImpl = async (url: string, init?: RequestInit) => {
      calls.push({ url, init })
      return new Response(
        JSON.stringify({
          model: 'gpt-x',
          choices: [{ message: { content: 'hi', tool_calls: [] } }],
          usage: { prompt_tokens: 3, completion_tokens: 2 }
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } }
      )
    }
    const p = new OpenAICompatibleProvider({ config: cfg, model: 'gpt', fetchImpl })
    const r = await p.chat([{ role: 'user', content: 'hi', ts: 0 }], [])
    expect(calls).toHaveLength(1)
    expect(calls[0].url).toBe('https://api.openai.com/v1/chat/completions')
    expect((calls[0].init?.headers as Record<string, string>).Authorization).toBe('Bearer x')
    expect(r.content).toBe('hi')
    expect(r.model).toBe('gpt-x')
    expect(r.usage).toEqual({ promptTokens: 3, completionTokens: 2 })
  })
})

describe('OpenAICompatibleProvider 流式 SSE', () => {
  const cfg: ModelConfig = {
    id: 'c',
    vendor: 'openai',
    providerType: 'openai',
    label: 'c',
    apiKey: 'x',
    baseUrl: 'https://api.openai.com',
    models: [{ id: 'gpt', label: 'g', capabilities: { toolUse: true, minContextK: 8 }, price: { inputPerM: 0, outputPerM: 0 }, tier: 5 }],
    priority: 1,
    enabled: true
  }
  const originalFetch = (globalThis as any).fetch
  function mockSSE(chunks: string[]) {
    const enc = new TextEncoder()
    const stream = new ReadableStream({
      start(ctrl) {
        for (const c of chunks) ctrl.enqueue(enc.encode(c))
        ctrl.close()
      }
    })
    ;(globalThis as any).fetch = async () => new Response(stream)
  }
  afterEach(() => {
    ;(globalThis as any).fetch = originalFetch
  })

  it('逐字流式累积 content 并回调 onToken', async () => {
    mockSSE([
      'data: {"model":"gpt","choices":[{"delta":{"content":"你好"}}]}\n\n',
      'data: {"choices":[{"delta":{"content":"世界"}}]}\n\n',
      'data: [DONE]\n\n'
    ])
    const p = new OpenAICompatibleProvider({ config: cfg, model: 'gpt' })
    const deltas: string[] = []
    const r = await p.chat([{ role: 'user', content: 'hi', ts: 0 }], [], undefined, (d) => deltas.push(d))
    expect(deltas).toEqual(['你好', '世界'])
    expect(r.content).toBe('你好世界')
    expect(r.toolCalls.length).toBe(0)
  })

  it('重建流式 tool_calls（按 index 累加 arguments）', async () => {
    mockSSE([
      'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","function":{"name":"backtest.run","arguments":""}}]}}]}\n\n',
      'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"{\\"a\\":1}"}}]}}]}\n\n',
      'data: [DONE]\n\n'
    ])
    const p = new OpenAICompatibleProvider({ config: cfg, model: 'gpt' })
    const r = await p.chat([{ role: 'user', content: 'hi', ts: 0 }], [], undefined, () => {})
    expect(r.toolCalls.length).toBe(1)
    expect(r.toolCalls[0].name).toBe('backtest.run')
    expect(r.toolCalls[0].arguments).toEqual({ a: 1 })
  })
})

describe('AnthropicProvider 流式 SSE', () => {
  const cfg: ModelConfig = {
    id: 'a',
    vendor: 'anthropic',
    providerType: 'anthropic',
    label: 'a',
    apiKey: 'x',
    baseUrl: 'https://api.anthropic.com',
    models: [
      { id: 'claude', label: 'c', capabilities: { toolUse: true, minContextK: 8 }, price: { inputPerM: 0, outputPerM: 0 }, tier: 5 }
    ],
    priority: 1,
    enabled: true
  }
  const originalFetch = (globalThis as any).fetch
  function mockSSE(chunks: string[]) {
    const enc = new TextEncoder()
    const stream = new ReadableStream({
      start(ctrl) {
        for (const c of chunks) ctrl.enqueue(enc.encode(c))
        ctrl.close()
      }
    })
    ;(globalThis as any).fetch = async () => new Response(stream)
  }
  afterEach(() => {
    ;(globalThis as any).fetch = originalFetch
  })

  it('文本增量与 tool_use content block 累积', async () => {
    mockSSE([
      'event: message_start\ndata: {"type":"message_start","message":{"model":"claude-x","usage":{"input_tokens":5}}}\n\n',
      'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text"}}\n\n',
      'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"你好"}}\n\n',
      'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"世界"}}\n\n',
      'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}\n\n',
      'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_1","name":"backtest.run"}}\n\n',
      'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"a\\":1}"}}\n\n',
      'event: content_block_stop\ndata: {"type":"content_block_stop","index":1}\n\n',
      'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":7}}\n\n',
      'event: message_stop\ndata: {"type":"message_stop"}\n\n'
    ])
    const p = new AnthropicProvider({ config: cfg, model: 'claude' })
    const deltas: string[] = []
    const r = await p.chat([{ role: 'user', content: 'hi', ts: 0 }], [], undefined, (d) => deltas.push(d))
    expect(deltas).toEqual(['你好', '世界'])
    expect(r.content).toBe('你好世界')
    expect(r.model).toBe('claude-x')
    expect(r.toolCalls.length).toBe(1)
    expect(r.toolCalls[0].name).toBe('backtest.run')
    expect(r.toolCalls[0].arguments).toEqual({ a: 1 })
    expect(r.usage).toEqual({ promptTokens: 5, completionTokens: 7 })
  })
})

describe('buildSystemPrompt', () => {
  it('单机模式只点名本机工具，不出现云端工具名', () => {
    // 实测：提示里点名 strategy.create_version / backtest.run 时，模型会照着调，
    // 本机 Agent 只能一轮轮报「单机模式没有工具 X」直到迭代上限。
    const prompt = buildSystemPrompt('A股', { local: true })
    expect(prompt).toContain('strategy.draft_local')
    expect(prompt).toContain('backtest.run_local')
    expect(prompt).not.toContain('strategy.create_version')
    expect(prompt).not.toContain('trade.place_order')
  })

  it('在线模式保持原有云端工具提示', () => {
    const prompt = buildSystemPrompt('A股')
    expect(prompt).toContain('strategy.create_version')
    expect(prompt).toContain('trade.place_order')
  })
})
