/**
 * 单机模式零出网（2026-11-16 用户口径：单机模式不连接任何服务端、策略智能体用不了）。
 *
 * 四条硬约束，各配一条断言：
 * 1. 策略库：单机不请求云端共享库（`strategy.get_history` 走 MCP → 网关），只读本机库；
 * 2. 策略库：在线模式仍取共享库，且不带 sharedLocked；
 * 3. 请求层：单机下任何走云网关的 axios 请求在拦截器里被拒，适配器不会被调用；
 * 4. 策略智能体：单机 sendMessage 早退，不做 preflight、不建会话、不调模型。
 *
 * 为什么不用源码扫描断言：扫描只能证明"写了 if"，证明不了"真的没发请求"。这里断言到调用次数。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const mcpCall = vi.fn(async () => ({ result: [] }))
const ensureAgentHost = vi.fn(async () => undefined)
const syncMcpMode = vi.fn(async () => undefined)

vi.mock('@/agent/runtime', () => ({
  mcpClient: { callTool: (...a: any[]) => (mcpCall as any)(...a) },
  ensureAgentHost: (...a: any[]) => (ensureAgentHost as any)(...a),
  syncMcpMode: (...a: any[]) => (syncMcpMode as any)(...a),
}))

vi.mock('@/agent/host', () => ({
  ensureAgentHost: (...a: any[]) => (ensureAgentHost as any)(...a),
}))

vi.mock('@/api/modules/local', () => ({
  listLocalStrategies: vi.fn(async () => ({ items: [{ id: 'sma_local', name: '本机 SMA' }] })),
  localChat: vi.fn(),
}))

vi.mock('@/api/modules/ai', () => ({
  getAiChannels: vi.fn(async () => ({ data: { data: [] } })),
}))

const engineDeps: any[] = []

vi.mock('@kk/agent-core', () => ({
  AgentEngine: class {
    deps: any
    constructor(d: any) {
      this.deps = d
      engineDeps.push(d)
    }
    async run() {
      return []
    }
  },
  ModelRouter: class {
    configs: any
    constructor(c: any) {
      this.configs = c
    }
  },
  buildSystemPrompt: vi.fn(() => 'sp'),
  clearGatewaySession: vi.fn(),
}))

vi.mock('@/composables/useMarkdown', () => ({
  useMarkdown: () => ({ renderMarkdown: (s: string) => s }),
}))

vi.mock('@/utils/api-response', () => ({
  unwrapApi: (r: unknown) => r,
}))

vi.mock('@/agent/auth-bridge', () => ({
  getToken: () => (userState.isStandalone ? '' : 'tk'),
}))

vi.mock('element-plus', () => ({
  ElMessage: { warning: vi.fn(), info: vi.fn(), success: vi.fn(), error: vi.fn() },
}))

const chatStore = {
  messages: [] as Array<{ role: string; content: string; timestamp: number; error?: boolean }>,
  loading: false,
  sessionId: '',
  resetSession: vi.fn(),
  addMessage: vi.fn((m: { role: string; content: string; timestamp: number; error?: boolean }) => {
    chatStore.messages.push(m)
  }),
  appendToLast: vi.fn(),
  finishLastAssistant: vi.fn(),
}

vi.mock('@/stores/chat', () => ({
  useChatStore: () => chatStore,
}))

const agentState = { ready: false }

vi.mock('@/stores/agent', () => ({
  useAgentModelStore: () => ({
    configs: [],
    standaloneConfigs: agentState.ready ? [{ id: 'byok-1', providerType: 'openai', apiKey: 'k' }] : [],
    standaloneReady: agentState.ready,
  }),
}))

const userState = { isStandalone: true }

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({
    get isStandalone() {
      return userState.isStandalone
    },
    get token() {
      return userState.isStandalone ? '' : 'tk'
    },
    hasRealLogin: () => !userState.isStandalone,
  }),
}))

beforeEach(() => {
  userState.isStandalone = true
  agentState.ready = false
  engineDeps.length = 0
  chatStore.messages.length = 0
  chatStore.loading = false
  mcpCall.mockClear()
  ensureAgentHost.mockClear()
  syncMcpMode.mockClear()
})

describe('单机模式零出网', () => {
  it('策略库：单机不请求云端共享库，并标记 sharedLocked', async () => {
    const { listLibraryStrategies } = await import('@/api/modules/strategy-library')

    const lib = await listLibraryStrategies()

    expect(mcpCall).not.toHaveBeenCalled()
    expect(lib.sharedLocked).toBe(true)
    expect(lib.items.every((i) => i.origin === 'local')).toBe(true)
    expect(lib.localCount).toBe(1)
    expect(lib.sharedCount).toBe(0)
    expect(lib.errors).toEqual([])
  })

  it('策略库：在线模式仍然取共享库，且不带 sharedLocked', async () => {
    userState.isStandalone = false
    const { listLibraryStrategies } = await import('@/api/modules/strategy-library')

    const lib = await listLibraryStrategies()

    expect(mcpCall).toHaveBeenCalledTimes(1)
    expect(lib.sharedLocked).toBeUndefined()
  })

  it('请求层：单机下走网关的请求被拦截器拒绝，且文案不被"网络连接失败"覆盖', async () => {
    const { default: http } = await import('@/api/base')

    // 这条文案只可能由请求拦截器产生（网络层的错误会被响应拦截器改写成"网络连接失败"），
    // 所以断言这句话就等于断言"没到网络层"
    await expect(http.get('/api/notice/list')).rejects.toThrow('单机模式不连接服务端')
  })

  it('策略智能体：单机且未配模型时停在提示，不建会话、不调云端', async () => {
    const { useAgentChat } = await import('@/composables/useAgentChat')
    const chat = useAgentChat()

    chat.input.value = '帮我看看今天的持仓'
    await chat.sendMessage()

    expect(ensureAgentHost).not.toHaveBeenCalled()
    expect(syncMcpMode).not.toHaveBeenCalled()
    expect(mcpCall).not.toHaveBeenCalled()
    expect(chatStore.messages.length).toBe(0)
    expect(chatStore.loading).toBe(false)
    expect(engineDeps.length).toBe(0)
  })

  it('策略智能体：单机 + 已配自有模型 → 走本机工具，不建云端会话', async () => {
    agentState.ready = true
    const { useAgentChat } = await import('@/composables/useAgentChat')
    const chat = useAgentChat()

    chat.input.value = '先做一次本机诊断'
    await chat.sendMessage()

    // 云端那三步一步都不能走
    expect(ensureAgentHost).not.toHaveBeenCalled()
    expect(syncMcpMode).not.toHaveBeenCalled()
    expect(mcpCall).not.toHaveBeenCalled()

    expect(engineDeps.length).toBe(1)
    const deps = engineDeps[0]
    // 工具是"本机四个"，不是云端工具目录
    const names = (await deps.mcp.listTools()).map((t: { name: string }) => t.name)
    expect(names).toEqual(
      expect.arrayContaining(['local.diagnose', 'strategy.list_local', 'strategy.draft_local', 'backtest.run_local']),
    )
    expect(names).not.toContain('strategy.get_history')
    // 模型配置只来自 BYOK（网关配置已被 store 过滤，这里再次确认传进来的就是 BYOK）
    expect(deps.router.configs.map((c: { id: string }) => c.id)).toEqual(['byok-1'])
    // 系统提示要带单机约束
    expect(String(deps.systemPrompt)).toContain('单机模式')
  })
})
