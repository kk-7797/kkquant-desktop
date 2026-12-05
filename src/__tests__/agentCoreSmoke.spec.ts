// W5-0 冒烟：kk-desktop 直接引用仓库内源码包 @kk/agent-core，跑通一次真实 ReAct 循环。
// 不连网关、不需要 API Key：测试内注入本地 Stub Provider 驱动
// strategy.create_version → backtest.run → 自然语言解读 三步。
import { describe, it, expect, afterEach } from 'vitest'
import {
  AgentEngine,
  MCPClient,
  MemoryStore,
  ModelRouter,
  TOOL_DEFS,
  buildSystemPrompt,
  classifyTask,
  configureAgentCore,
  resetAgentCoreHost,
} from '@kk/agent-core'
import type {
  Candidate,
  ChatMessage,
  ChatProvider,
  ChatCompletion,
  ModelConfig,
  RouteDecision,
} from '@kk/agent-core'

const stubConfig: ModelConfig = {
  id: 'cfg-stub-provider',
  vendor: 'custom',
  providerType: 'custom',
  label: '本地测试 Stub',
  apiKey: 'stub',
  baseUrl: 'https://example.test',
  models: [
    {
      id: 'stub-v1',
      label: 'Stub',
      capabilities: { toolUse: true, minContextK: 8 },
      price: { inputPerM: 0, outputPerM: 0 },
      tier: 3,
    },
  ],
  priority: 1,
  enabled: true,
}

const override: Candidate = { config: stubConfig, model: 'stub-v1' }

class ReActStubProvider implements ChatProvider {
  private calls = 0

  async chat(messages: ChatMessage[]): Promise<ChatCompletion> {
    this.calls += 1
    if (this.calls === 1) {
      return {
        content: null,
        toolCalls: [
          {
            id: 'tc-stub-1',
            name: 'strategy.create_version',
            arguments: {
              projectId: 'proj_stub',
              code: 'function generate_signal() { return 0 }',
              paramSchema: {},
              name: 'RSI 超卖策略',
            },
          },
        ],
      }
    }

    if (this.calls === 2) {
      const createMsg = messages.find((m) => m.role === 'tool')
      const versionId = createMsg ? JSON.parse(createMsg.content || '{}').versionId : ''
      return {
        content: null,
        toolCalls: [
          {
            id: 'tc-stub-2',
            name: 'backtest.run',
            arguments: { versionId, symbol: '600519.SH', days: 60, params: {} },
          },
        ],
      }
    }

    return { content: '已完成 RSI 策略回测，并给出风险与参数解读。', toolCalls: [] }
  }
}

describe('@kk/agent-core 在 kk-desktop 中跑通一次 ReAct', () => {
  afterEach(() => resetAgentCoreHost())

  it('create_version → backtest.run → 解读，工具结果回到模型后收敛', async () => {
    const store = new MemoryStore()
    const mcp = new MCPClient({ mode: 'local', store, userId: 'smoke-user' })
    const tools = await mcp.listTools()
    expect(tools.length).toBe(TOOL_DEFS.length)
    expect(tools.some((t) => t.name === 'backtest.run')).toBe(true)

    const engine = new AgentEngine({
      router: new ModelRouter([stubConfig]),
      mcp,
      systemPrompt: buildSystemPrompt('A股'),
      tools,
      maxIterations: 3,
      providerFactory: () => new ReActStubProvider(),
    })

    const events: string[] = []
    const toolNames: string[] = []
    const routes: RouteDecision[] = []
    const history: ChatMessage[] = []

    const appended = await engine.run(
      history,
      '帮我写一个 RSI 超卖买入、600519.SH 回测 60 天的策略',
      { modelOverride: override, taskHint: classifyTask('策略 回测') },
      {
        onRoute: (d) => routes.push(d),
        onToolCall: (call) => {
          toolNames.push(call.name)
          events.push(`tool:${call.name}`)
        },
        onToolResult: (call, result) => {
          events.push(`result:${call.name}:${result ? 'ok' : 'empty'}`)
        },
        onMessage: (msg) => {
          if (msg.role === 'assistant' && msg.content) events.push('assistant')
        },
      }
    )

    // 一次 ReAct 循环至少产生：assistant(tool_call) → tool 结果 → assistant(最终答复)
    expect(routes.length).toBe(1)
    expect(routes[0].model).toBe('stub-v1')
    expect(toolNames).toEqual(['strategy.create_version', 'backtest.run'])

    const toolMsgs = appended.filter((m) => m.role === 'tool')
    expect(toolMsgs.length).toBe(2)
    const finalMsg = appended.filter((m) => m.role === 'assistant').pop()
    expect(finalMsg?.content ?? '').toContain('回测')
    expect(appended.every((m) => m.ts && m.ts > 0)).toBe(true)
    // 三轮 ReAct：两次工具调用 + 一次最终解读，每轮都有一条 assistant 消息
    expect(appended.filter((m) => m.role === 'assistant').length).toBe(3)
    expect(events.filter((e) => e === 'assistant').length).toBe(1)
  })

  it('宿主依赖未注入时网关型工具直接抛错，不静默降级', async () => {
    configureAgentCore({})
    const mcp = new MCPClient({ mode: 'backend' })
    await expect(mcp.callTool({ tool: 'market.list', arguments: {} })).rejects.toThrow(
      /AGENT_CORE_NOT_CONFIGURED/
    )
  })
})
