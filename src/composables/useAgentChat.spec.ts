import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

// ---- hoisted 桩：每用例在 setup 内重置实现 ----
const core = vi.hoisted(() => ({
  AgentEngine: vi.fn(),
  ModelRouter: vi.fn(),
  buildSystemPrompt: vi.fn(() => 'sys-prompt'),
  clearGatewaySession: vi.fn(),
  run: vi.fn(),
}))
const runtime = vi.hoisted(() => ({
  mcpClient: { listTools: vi.fn(), callTool: vi.fn() },
  syncMcpMode: vi.fn(),
}))
const localAgent = vi.hoisted(() => ({
  LOCAL_AGENT_TOOLS: ['local.tool'],
  localAgentMcp: { listTools: vi.fn(), callTool: vi.fn() },
}))
const auth = vi.hoisted(() => ({ getToken: vi.fn() }))
const host = vi.hoisted(() => ({ ensureAgentHost: vi.fn() }))
const aiApi = vi.hoisted(() => ({ getAiChannels: vi.fn() }))
const user = vi.hoisted(() => ({ state: { isStandalone: false } }))
const agentModel = vi.hoisted(() => ({
  state: {
    hasByok: false,
    standaloneReady: false,
    configs: [{ id: 'gw' }],
    standaloneConfigs: [] as { id: string }[],
    preference: 'gateway',
  },
}))
const markdown = vi.hoisted(() => ({ renderMarkdown: vi.fn((s: string) => `md:${s}`) }))
const elMsg = vi.hoisted(() => ({ warning: vi.fn(), error: vi.fn(), success: vi.fn() }))

vi.mock('@kk/agent-core', () => ({
  AgentEngine: core.AgentEngine,
  ModelRouter: core.ModelRouter,
  buildSystemPrompt: core.buildSystemPrompt,
  clearGatewaySession: core.clearGatewaySession,
}))
vi.mock('@/agent/runtime', () => ({
  mcpClient: runtime.mcpClient,
  syncMcpMode: runtime.syncMcpMode,
}))
vi.mock('@/agent/localAgent', () => ({
  LOCAL_AGENT_TOOLS: localAgent.LOCAL_AGENT_TOOLS,
  localAgentMcp: localAgent.localAgentMcp,
}))
vi.mock('@/agent/auth-bridge', () => ({ getToken: auth.getToken }))
vi.mock('@/agent/host', () => ({ ensureAgentHost: host.ensureAgentHost }))
vi.mock('@/api/modules/ai', () => ({ getAiChannels: aiApi.getAiChannels }))
vi.mock('@/stores/user', () => ({ useUserStore: () => user.state }))
vi.mock('@/stores/agent', () => ({ useAgentModelStore: () => agentModel.state }))
vi.mock('@/composables/useMarkdown', () => ({ useMarkdown: () => markdown }))
vi.mock('element-plus', () => ({ ElMessage: elMsg }))

import { useAgentChat, agentQuickPrompts, standaloneQuickPrompts } from './useAgentChat'
import { useChatStore } from '@/stores/chat'

interface EngineCallbacks {
  onMessage: (msg: { role: string; content: string }) => void
  onToolCall: (call: { name: string }) => void
  onToolResult: (call: { name: string }, result: unknown) => void
  onUsage: (u: { promptTokens: number; completionTokens: number; model: string }) => void
}

interface HistoryItem {
  role: string
  content: string
  ts?: number
}

function resetState() {
  user.state.isStandalone = false
  agentModel.state.hasByok = false
  agentModel.state.standaloneReady = false
  agentModel.state.configs = [{ id: 'gw' }]
  agentModel.state.standaloneConfigs = []
  agentModel.state.preference = 'gateway'
}

function setup() {
  setActivePinia(createPinia())
  localStorage.clear()
  resetState()

  elMsg.warning.mockReset()
  elMsg.error.mockReset()
  core.clearGatewaySession.mockReset()
  core.run.mockReset()
  core.AgentEngine.mockReset()
  core.ModelRouter.mockReset()
  runtime.syncMcpMode.mockReset()
  host.ensureAgentHost.mockReset()
  aiApi.getAiChannels.mockReset()
  auth.getToken.mockReset()
  runtime.mcpClient.listTools.mockReset()

  core.AgentEngine.mockImplementation((opts: unknown) => ({ options: opts, run: core.run }))

  // 默认：在线、已登录、渠道健康、工具列表为空
  auth.getToken.mockReturnValue('tok')
  aiApi.getAiChannels.mockResolvedValue([
    { channelId: 'c1', scenes: ['dialog'], healthStatus: 'UP' },
  ])
  runtime.mcpClient.listTools.mockResolvedValue([])

  return useAgentChat()
}

beforeEach(() => {
  markdown.renderMarkdown.mockClear()
})

describe('useAgentChat 派生状态', () => {
  it('canSend：空输入不可发，有输入可发，loading 中不可发', () => {
    const ca = setup()
    expect(ca.canSend.value).toBe(false)
    ca.input.value = '你好'
    expect(ca.canSend.value).toBe(true)
    const store = useChatStore()
    store.loading = true
    expect(ca.canSend.value).toBe(false)
  })

  it('quickPrompts：在线用网关话术', () => {
    const ca = setup()
    expect(ca.quickPrompts.value).toBe(agentQuickPrompts)
    expect(agentQuickPrompts).toHaveLength(4)
  })

  it('quickPrompts：单机用本机话术', () => {
    const ca = setup()
    user.state.isStandalone = true
    expect(ca.quickPrompts.value).toBe(standaloneQuickPrompts)
    expect(standaloneQuickPrompts).toHaveLength(4)
  })

  it('renderMessage 委托 markdown 渲染', () => {
    const ca = setup()
    expect(ca.renderMessage('**粗体**')).toBe('md:**粗体**')
    expect(markdown.renderMarkdown).toHaveBeenCalledWith('**粗体**')
  })
})

describe('useAgentChat 发送守卫', () => {
  it('空输入或 loading 中不构造引擎', async () => {
    const ca = setup()
    await ca.sendMessage()
    expect(core.AgentEngine).not.toHaveBeenCalled()

    ca.input.value = '在吗'
    useChatStore().loading = true
    await ca.sendMessage()
    expect(core.AgentEngine).not.toHaveBeenCalled()
  })

  it('单机且未就绪：提示需要自有模型，不构造引擎', async () => {
    const ca = setup()
    user.state.isStandalone = true
    agentModel.state.standaloneReady = false
    ca.input.value = '帮我写策略'
    await ca.sendMessage()

    expect(elMsg.warning).toHaveBeenCalled()
    expect(core.AgentEngine).not.toHaveBeenCalled()
    expect(useChatStore().messages).toHaveLength(0)
  })

  it('在线但无登录态：提示先登录，不构造引擎', async () => {
    const ca = setup()
    auth.getToken.mockReturnValue('')
    ca.input.value = '帮我写策略'
    await ca.sendMessage()

    expect(elMsg.warning).toHaveBeenCalledWith(
      '请先登录：策略智能体需要登录态才能调用策略、回测与交易接口'
    )
    expect(core.AgentEngine).not.toHaveBeenCalled()
    expect(useChatStore().messages).toHaveLength(0)
  })
})

describe('useAgentChat 网关预检 preflightGateway', () => {
  it('无 BYOK 且渠道全部非 UP：落错误助手消息，不构造引擎', async () => {
    const ca = setup()
    aiApi.getAiChannels.mockResolvedValue([
      { channelId: 'c1', scenes: ['dialog'], healthStatus: 'DOWN', hasApiKey: false },
    ])
    ca.input.value = '你好'
    await ca.sendMessage()

    const store = useChatStore()
    const last = store.messages[store.messages.length - 1]
    expect(last.role).toBe('assistant')
    expect(last.error).toBe(true)
    expect(last.content).toContain('后端 AI 渠道不可用')
    expect(elMsg.warning).toHaveBeenCalledWith('后端 AI 渠道当前不可用')
    expect(core.AgentEngine).not.toHaveBeenCalled()
    expect(store.loading).toBe(false)
  })

  it('无 BYOK 但无 dialog 渠道：预检放行，继续构造引擎', async () => {
    const ca = setup()
    aiApi.getAiChannels.mockResolvedValue([
      { channelId: 'c1', scenes: ['report'], healthStatus: 'DOWN' },
    ])
    core.run.mockResolvedValue(undefined)
    ca.input.value = '你好'
    await ca.sendMessage()
    expect(core.AgentEngine).toHaveBeenCalledTimes(1)
  })

  it('有 BYOK：不探渠道，直接构造引擎', async () => {
    const ca = setup()
    agentModel.state.hasByok = true
    core.run.mockResolvedValue(undefined)
    ca.input.value = '你好'
    await ca.sendMessage()
    expect(aiApi.getAiChannels).not.toHaveBeenCalled()
    expect(core.AgentEngine).toHaveBeenCalledTimes(1)
  })

  it('渠道探测抛错：预检放行，继续构造引擎', async () => {
    const ca = setup()
    aiApi.getAiChannels.mockRejectedValue(new Error('network'))
    core.run.mockResolvedValue(undefined)
    ca.input.value = '你好'
    await ca.sendMessage()
    expect(core.AgentEngine).toHaveBeenCalledTimes(1)
  })
})

describe('useAgentChat 在线成功链路', () => {
  it('回调回填助手/工具消息、累计用量并收尾', async () => {
    const ca = setup()
    core.run.mockImplementation((_history: unknown, _text: string, _opts: unknown, cb: EngineCallbacks) => {
      cb.onMessage({ role: 'assistant', content: '第一轮思考' })
      cb.onToolCall({ name: 'strategy.list' })
      cb.onToolResult({ name: 'strategy.list' }, { count: 3 })
      cb.onUsage({ promptTokens: 10, completionTokens: 20, model: 'gpt-x' })
      cb.onMessage({ role: 'assistant', content: '最终结论' })
      return Promise.resolve()
    })

    ca.input.value = '列出策略'
    await ca.sendMessage()

    const store = useChatStore()
    expect(store.messages[0].role).toBe('user')
    expect(store.messages[0].content).toBe('列出策略')

    const tool = store.messages.find((m) => m.role === 'tool')
    expect(tool?.toolName).toBe('strategy.list')
    // 2026-12-04：气泡里只放人话结论 + 条数，原始 JSON 进 toolDetail，不再写进 content
    expect(tool?.content).toContain('3 条')
    expect(tool?.content).not.toContain('{"count":3}')
    expect(tool?.toolDetail).toContain('"count": 3')

    const assistant = store.messages.filter((m) => m.role === 'assistant').pop()
    expect(assistant?.content).toBe('最终结论')
    expect(assistant?.streaming).toBe(false)

    expect(store.usage.promptTokens).toBe(10)
    expect(store.usage.completionTokens).toBe(20)
    expect(host.ensureAgentHost).toHaveBeenCalledTimes(1)
    expect(runtime.syncMcpMode).toHaveBeenCalledTimes(1)
    expect(store.loading).toBe(false)
  })

  it('历史上下文过滤：tool/error/空内容消息不入模型历史', async () => {
    const ca = setup()
    const store = useChatStore()
    store.addMessage({ role: 'user', content: '历史问题', timestamp: 1 })
    store.addMessage({ role: 'assistant', content: '历史回答', timestamp: 2 })
    store.addMessage({ role: 'tool', toolName: 't', content: '工具过程', timestamp: 3 })
    store.addMessage({ role: 'assistant', content: '出错了', error: true, timestamp: 4 })
    store.addMessage({ role: 'assistant', content: '   ', timestamp: 5 })

    let capturedHistory: HistoryItem[] = []
    core.run.mockImplementation((history: HistoryItem[]) => {
      capturedHistory = history
      return Promise.resolve()
    })

    ca.input.value = '新问题'
    await ca.sendMessage()

    expect(capturedHistory).toHaveLength(2)
    expect(capturedHistory[0]).toMatchObject({ role: 'user', content: '历史问题' })
    expect(capturedHistory[1]).toMatchObject({ role: 'assistant', content: '历史回答' })
  })
})

describe('useAgentChat 数字出处校验', () => {
  it('工具结果能覆盖的数字不标注，找不到的补「未核实」', async () => {
    const ca = setup()
    core.run.mockImplementation(
      (_h: unknown, _t: string, _o: unknown, cb: EngineCallbacks) => {
        cb.onMessage({ role: 'assistant', content: '查一下风险' })
        cb.onToolCall({ name: 'risk.overview' })
        cb.onToolResult({ name: 'risk.overview' }, { sharpe: 1.82, max_drawdown: -0.099 })
        cb.onMessage({ role: 'assistant', content: '夏普 1.82，最大回撤 -9.9%，胜率 63%' })
        return Promise.resolve()
      },
    )

    ca.input.value = '看下风险'
    await ca.sendMessage()

    const store = useChatStore()
    const answer = store.messages[store.messages.length - 1]
    expect(answer.role).toBe('assistant')
    expect(answer.fidelity?.total).toBe(3)
    expect(answer.fidelity?.unmatched).toBe(1)
    // 库里有出处的保持原文；只在「胜率 63%」后面插标注
    expect(answer.displayContent).toContain('夏普 1.82，最大回撤 -9.9%')
    expect(answer.displayContent).toContain('胜率 63%（未核实）')
    // 原 content 不被改写，模型上下文不受影响
    expect(answer.content).toBe('夏普 1.82，最大回撤 -9.9%，胜率 63%')
  })

  it('本地关掉开关时不标注、不挂统计', async () => {
    const ca = setup()
    // setup 会 localStorage.clear()，开关要在拿到实例之后再关
    localStorage.setItem('kk_number_fidelity', '0')
    core.run.mockImplementation(
      (_h: unknown, _t: string, _o: unknown, cb: EngineCallbacks) => {
        cb.onMessage({ role: 'assistant', content: '胜率 63%' })
        return Promise.resolve()
      },
    )

    ca.input.value = '随便问问'
    await ca.sendMessage()

    const store = useChatStore()
    const answer = store.messages[store.messages.length - 1]
    expect(answer.fidelity).toBeUndefined()
    expect(answer.displayContent).toBeUndefined()
  })
})

describe('useAgentChat 单机链路', () => {
  it('单机就绪：用本机 MCP 与本机工具，不碰网关侧三步', async () => {
    const ca = setup()
    user.state.isStandalone = true
    agentModel.state.standaloneReady = true
    agentModel.state.standaloneConfigs = [{ id: 'local-byok' }]
    core.run.mockResolvedValue(undefined)

    ca.input.value = '本机诊断'
    await ca.sendMessage()

    expect(auth.getToken).not.toHaveBeenCalled()
    expect(aiApi.getAiChannels).not.toHaveBeenCalled()
    expect(host.ensureAgentHost).not.toHaveBeenCalled()
    expect(runtime.syncMcpMode).not.toHaveBeenCalled()

    const engineOpts = core.AgentEngine.mock.calls[0][0] as Record<string, unknown>
    expect(engineOpts.mcp).toBe(localAgent.localAgentMcp)
    expect(engineOpts.tools).toBe(localAgent.LOCAL_AGENT_TOOLS)
    expect(engineOpts.maxIterations).toBe(6)
    expect(engineOpts.systemPrompt).toContain('单机模式')
  })
})

describe('useAgentChat 异常与停止', () => {
  it('引擎抛普通错误：助手消息标注错误并弹错误提示', async () => {
    const ca = setup()
    core.run.mockRejectedValue(new Error('渠道未配置'))
    ca.input.value = '你好'
    await ca.sendMessage()

    const store = useChatStore()
    const last = store.messages[store.messages.length - 1]
    expect(last.role).toBe('assistant')
    expect(last.error).toBe(true)
    expect(last.content).toContain('渠道未配置')
    expect(elMsg.error).toHaveBeenCalled()
    expect(store.loading).toBe(false)
  })

  it('引擎抛 AbortError：工具消息标记已停止，不弹错误', async () => {
    const ca = setup()
    const store = useChatStore()
    store.addMessage({ role: 'tool', toolName: 't', content: '正在调用…', timestamp: 1 })
    const abortErr = Object.assign(new Error('aborted'), { name: 'AbortError' })
    core.run.mockRejectedValue(abortErr)

    ca.input.value = '你好'
    await ca.sendMessage()

    const tool = store.messages.find((m) => m.role === 'tool')
    expect(tool?.content).toBe('已停止')
    expect(elMsg.error).not.toHaveBeenCalled()
    expect(store.loading).toBe(false)
  })

  it('resetSession：清网关会话、原地清空消息并解除 loading', () => {
    const ca = setup()
    const store = useChatStore()
    store.addMessage({ role: 'user', content: '旧消息', timestamp: 1 })
    store.loading = true

    ca.resetSession()
    expect(core.clearGatewaySession).toHaveBeenCalledTimes(1)
    expect(store.messages).toHaveLength(0)
    expect(store.loading).toBe(false)
  })

  it('stopGenerating：收尾进行中的助手消息并解除 loading', () => {
    const ca = setup()
    const store = useChatStore()
    store.addMessage({ role: 'assistant', content: '进行中', streaming: true, timestamp: 1 })
    store.loading = true

    ca.stopGenerating()
    expect(store.messages[0].streaming).toBe(false)
    expect(store.loading).toBe(false)
  })
})

describe('useAgentChat 工具结果摘要', () => {
  it('null / 字符串 / 对象分别摘要，长文本截断', async () => {
    const ca = setup()
    const results: unknown[] = [null, '短文本', { a: 1, b: 2 }]
    core.run.mockImplementation((_h: unknown, _t: string, _o: unknown, cb: EngineCallbacks) => {
      results.forEach((r, i) => {
        cb.onToolCall({ name: `tool.${i}` })
        cb.onToolResult({ name: `tool.${i}` }, r)
      })
      return Promise.resolve()
    })

    ca.input.value = '跑工具'
    await ca.sendMessage()

    const store = useChatStore()
    const tools = store.messages.filter((m) => m.role === 'tool')
    expect(tools[0].content).toContain('无返回')
    expect(tools[1].content).toContain('短文本')
    // 2026-12-04：对象结果不再把 JSON 拼进正文，只给一句「完成」，原样 JSON 收进 toolDetail
    expect(tools[2].content).toBe('tool.2 · 完成')
    expect(tools[2].content).not.toContain('{')
    expect(tools[2].toolDetail).toContain('"a": 1')
  })

  it('列表型结果按条数摘要，长 JSON 不进正文（用户截图那个场景）', async () => {
    const ca = setup()
    const payload = {
      count: 14,
      items: [
        { id: 'strat-367594df81be', name: '打包验证-均线金叉-1201', code: 'def _target_size(cash, price, ratio):' },
      ],
    }
    core.run.mockImplementation((_h: unknown, _t: string, _o: unknown, cb: EngineCallbacks) => {
      cb.onToolCall({ name: 'strategy.list_local' })
      cb.onToolResult({ name: 'strategy.list_local' }, payload)
      return Promise.resolve()
    })

    ca.input.value = '看策略库'
    await ca.sendMessage()

    const tool = useChatStore().messages.find((m) => m.role === 'tool')
    expect(tool?.content).toBe('读取本机策略库 · 14 条')
    expect(tool?.content).not.toContain('def _target_size')
    expect(tool?.toolDetail).toContain('strat-367594df81be')
  })

  it('工具报错按「失败：原因」呈现，且不泄露原始字段', async () => {
    const ca = setup()
    core.run.mockImplementation((_h: unknown, _t: string, _o: unknown, cb: EngineCallbacks) => {
      cb.onToolCall({ name: 'backtest.run_local' })
      cb.onToolResult({ name: 'backtest.run_local' }, { ok: false, message: '数据目录没有该标的日线' })
      return Promise.resolve()
    })

    ca.input.value = '跑回测'
    await ca.sendMessage()

    const tool = useChatStore().messages.find((m) => m.role === 'tool')
    expect(tool?.content).toBe('跑本机回测 · 失败：数据目录没有该标的日线')
  })

  it('不可序列化结果回退为兜底文案', async () => {
    const ca = setup()
    const cyclic: { self: unknown } = { self: null }
    cyclic.self = cyclic
    core.run.mockImplementation((_h: unknown, _t: string, _o: unknown, cb: EngineCallbacks) => {
      cb.onToolCall({ name: 'tool.cyclic' })
      cb.onToolResult({ name: 'tool.cyclic' }, cyclic)
      return Promise.resolve()
    })

    ca.input.value = '跑工具'
    await ca.sendMessage()
    const tool = useChatStore().messages.find((m) => m.role === 'tool')
    expect(tool?.content).toBe('tool.cyclic · 完成')
    // 循环引用序列化失败：宁可不给详情，也不把 "[object Object]" 之类丢进气泡
    expect(tool?.toolDetail || '').toBe('')
  })
})

describe('useAgentChat 快捷话术发送', () => {
  it('sendQuickPrompt：写入话术并走完整发送流程', async () => {
    const ca = setup()
    core.run.mockResolvedValue(undefined)
    ca.sendQuickPrompt('写一个均线策略')

    const store = useChatStore()
    expect(store.messages[0].role).toBe('user')
    expect(store.messages[0].content).toBe('写一个均线策略')
    await vi.waitFor(() => expect(core.run).toHaveBeenCalledTimes(1))
    expect(ca.input.value).toBe('')
  })
})
