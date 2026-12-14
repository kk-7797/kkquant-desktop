// 策略智能体对话运行时：用本地 Agent 内核（ReAct 循环 + 工具调用）驱动右侧面板。
// 与旧版直连 /ai/generate/strategy/dialog 的差别：模型可以自己决定调用策略/回测/风控/交易工具，
// 工具结果回填后继续推理；LLM 推理默认走后端网关（KK 网关配置），也支持用户自带密钥。

import { ref, computed, nextTick, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useChatStore } from '@/stores/chat'
import { useAgentModelStore } from '@/stores/agent'
import { AgentEngine, buildSystemPrompt, createProvider, OpenAICompatibleProvider, AnthropicProvider } from '@kk/agent-core'
import { ModelRouter } from '@kk/agent-core'
import { mcpClient, syncMcpMode } from '@/agent/runtime'
import { LOCAL_AGENT_TOOLS, localAgentMcp, localToolHint } from '@/agent/localAgent'
import { clearGatewaySession } from '@kk/agent-core'
import { getToken } from '@/agent/auth-bridge'
import { ensureAgentHost } from '@/agent/host'
import { platformFetch, platformStreamFetch, ensureOutboundHost } from '@/config/server'
import { getAiChannels } from '@/api/modules/ai'
import { useUserStore } from '@/stores/user'
import { unwrapApi } from '@/utils/api-response'
import { useMarkdown } from '@/composables/useMarkdown'
import { annotateText, buildPool, isNumberFidelityEnabled } from '@/utils/numberFidelity'
import type {
  ChatMessage as CoreMessage,
  ToolCall,
  MCPClient,
  ModelConfig,
  ChatProvider,
} from '@kk/agent-core'

/**
 * 单机模式追加的系统提示：把"你只能用本机四个工具、不要假装有云端能力"写进 system，
 * 比事后在代码里拦更省一轮——模型不会先试一个云端工具名再被拒。
 */
const STANDALONE_AGENT_RULES = `

【当前是单机模式（不连接任何服务端）】
1. 你只能使用上面列出的本机工具（strategy.list_local / strategy.templates_local / strategy.draft_local / backtest.run_local / local.diagnose / market.health / position.local / risk.overview / paper.summary_local 等）。云端工具（共享策略库、下单、研报、企业通知）在本机不存在，提到它们时必须说明"需要切到在线模式"。
2. 策略只存本机文件数据库；不要承诺"存到云端"或"云端回测"。
3. 只能跑本机已有策略的回测；共享策略要先复现成本机策略，做不到就如实说做不到。
4. 涉及金额一律保留两位小数。`


interface ServerChannelLite {
  channelId: string
  displayName?: string
  scenes?: string[]
  hasApiKey?: boolean
  healthStatus?: string
}

/**
 * 走网关前的快速体检：没有任何可用的 dialog 渠道时立刻给出原因，不等 10+ 秒的 400。
 * 只有"完全没有 BYOK"时才探（用户自带密钥就走自己的模型，不必看后端渠道脸色）。
 * 探测本身失败时返回 null，让真实调用去暴露问题，不阻断正常流程。
 */
async function preflightGateway(): Promise<string | null> {
  const models = useAgentModelStore()
  if (models.hasByok) return null
  try {
    const raw = unwrapApi<ServerChannelLite[]>(await getAiChannels())
    const list = Array.isArray(raw) ? raw : []
    const dialogChannels = list.filter((c) => (c.scenes || []).includes('dialog'))
    if (!dialogChannels.length) return null
    const usable = dialogChannels.filter((c) => c.healthStatus === 'UP')
    if (usable.length) return null
    const detail = dialogChannels
      .map((c) => `${c.channelId}(${c.healthStatus || 'UNKNOWN'}${c.hasApiKey ? '' : '，缺 API Key'})`)
      .join('、')
    return `后端 AI 渠道不可用：${detail}。可点右上角「模型设置」填入自有模型密钥（BYOK）后再试。`
  } catch {
    return null
  }
}

export const agentQuickPrompts = [
  { label: '写一个策略', prompt: '写一个 5/20 均线突破策略，5 日上穿 20 日买入，回撤 3% 止损' },
  { label: '检查持仓风险', prompt: '帮我检查当前持仓的风险，列出超过阈值的标的' },
  { label: '解释今日信号', prompt: '解释今天触发的买卖信号，说明触发原因' },
  { label: '优化回测参数', prompt: '把刚才的回测参数调优：提高夏普、压低最大回撤' },
]

/** 单机模式的快捷话术：只引导本机四个工具，不引导用户去点云端才有能力 */
export const standaloneQuickPrompts = [
  { label: '引擎正常吗', prompt: '先做一次本机诊断，告诉我引擎、数据目录和策略模板是不是都就绪' },
  { label: '看策略库', prompt: '列出本机策略库里现有的策略，标出哪些能直接回测' },
  { label: '建个均线策略', prompt: '用 sma_cross 模板建一个 5 日上穿 20 日买入的策略草稿，先不跑回测' },
  { label: '跑一次回测', prompt: '挑一个本机策略，在 600519.SH 上跑 500 根日线回测，然后解读夏普和最大回撤' },
]

/** 工具名 → 人话动作，气泡里只说"正在读取本机策略库…"，不甩内部工具名。 */
const TOOL_LABELS: Record<string, string> = {
  'local.diagnose': '检查本机引擎',
  'market.health': '读取引擎健康状态',
  'strategy.list_local': '读取本机策略库',
  'strategy.draft_local': '生成策略草稿',
  'strategy.templates_local': '读取策略模板',
  'backtest.run_local': '跑本机回测',
  'position.local': '读取本机持仓',
  'risk.overview': '读取风险总览',
  'paper.summary_local': '读取模拟盘摘要',
  'ai.predict_local': '跑模型预测',
  'advice.list_local': '读取建议台账',
  'trust.status_local': '读取信任等级',
}

const FIELD_LABELS: Record<string, string> = {
  total_return: '收益',
  annual_return: '年化',
  sharpe: '夏普',
  max_drawdown: '回撤',
  total_asset: '总资产',
  cash: '可用',
  positions: '持仓',
  status: '状态',
  ready: '就绪',
}

function toolLabel(name: string): string {
  return TOOL_LABELS[name] ?? name
}

/** 压成单行短句：去换行、去多余空白，超长截断。 */
function compactText(text: string, limit = 60): string {
  const oneLine = text.replace(/\s+/g, ' ').trim()
  return oneLine.length > limit ? `${oneLine.slice(0, limit)}…` : oneLine
}

function isPrimitive(v: unknown): boolean {
  return typeof v === 'number' || typeof v === 'boolean'
}

function formatPrimitive(v: unknown): string {
  if (typeof v === 'number') {
    // 收益/回撤这类常见是小数比例，超过 10 的大概率已经是绝对值，不再做倍数换算
    return Number.isInteger(v) ? String(v) : v.toFixed(2)
  }
  return v ? '是' : '否'
}

/**
 * 工具结果摘要。
 *
 * 2026-12-04 反馈：气泡里出现 `strategy.list_local 已返回：{"count":14,"items":[{"id":...`
 * —— 原实现把原始 JSON 截前 200 字直接当消息内容，用户看到的就是一坨调试数据。
 * 这里改成"动作 + 可读结论"，原始返回只放进 toolDetail，由气泡的「详情」按需展开。
 */
function summarizeToolResult(name: string, result: unknown): string {
  const label = toolLabel(name)
  if (result == null) return `${label} · 无返回`
  if (typeof result === 'string') return `${label} · ${compactText(result)}`
  if (Array.isArray(result)) return `${label} · ${result.length} 条`

  if (typeof result === 'object') {
    const obj = result as Record<string, unknown>
    const errText = typeof obj.error === 'string' && obj.error
      ? obj.error
      : obj.ok === false && typeof obj.message === 'string'
        ? obj.message
        : ''
    if (errText) return `${label} · 失败：${compactText(errText)}`

    for (const key of ['items', 'records', 'list'] as const) {
      const arr = obj[key]
      if (Array.isArray(arr)) {
        const n = typeof obj.count === 'number' ? obj.count : arr.length
        return `${label} · ${n} 条`
      }
    }
    if (typeof obj.count === 'number') return `${label} · ${obj.count} 条`

    const parts: string[] = []
    for (const key of ['total_return', 'annual_return', 'sharpe', 'max_drawdown',
      'total_asset', 'cash', 'positions', 'status', 'ready']) {
      const v = obj[key]
      if (!isPrimitive(v)) continue
      parts.push(`${FIELD_LABELS[key] ?? key} ${formatPrimitive(v)}`)
      if (parts.length >= 3) break
    }
    if (parts.length) return `${label} · ${parts.join('，')}`
    return `${label} · 完成`
  }
  return `${label} · 完成`
}

/** 原始返回存进气泡详情：截断到 6000 字，避免一条消息把内存和滚动都拖住。 */
function toolDetailText(result: unknown): string {
  if (result == null) return ''
  if (typeof result === 'string') return result.slice(0, 6000)
  try {
    const text = JSON.stringify(result, null, 2)
    return text.length > 6000 ? `${text.slice(0, 6000)}\n…（已截断）` : text
  } catch {
    return ''
  }
}

/**
 * BYOK 必须走宿主 HTTP：Tauri webview 的 origin 不在模型服务商的 CORS 白名单内，
 * 裸 axios / fetch 会被浏览器拦成 "Failed to fetch"；桌面端要走 Rust 受控代理。
 * 网关等其余类型仍交给内核默认工厂。
 */
function createDesktopProvider(config: ModelConfig, model: string): ChatProvider {
  if (config.providerType === 'custom' || config.providerType === 'openai') {
    return new OpenAICompatibleProvider({
      config,
      model,
      fetchImpl: platformFetch,
      streamFetchImpl: platformStreamFetch,
    })
  }
  if (config.providerType === 'anthropic') {
    return new AnthropicProvider({
      config,
      model,
      fetchImpl: platformFetch,
      streamFetchImpl: platformStreamFetch,
    })
  }
  return createProvider(config, model)
}

export function useAgentChat() {
  const store = useChatStore()
  const models = useAgentModelStore()
  const { renderMarkdown } = useMarkdown()

  const input = ref('')
  const msgListRef = ref<HTMLElement | null>(null)
  let abortController: AbortController | null = null
  let syncTimer: number | null = null

  const canSend = computed(() => input.value.trim().length > 0 && !store.loading)

  function scrollToBottom() {
    nextTick(() => {
      if (msgListRef.value) {
        msgListRef.value.scrollTop = msgListRef.value.scrollHeight
      }
    })
  }

  /** 只把 user/assistant 的可见文本当作模型上下文；工具过程消息与错误条不入上下文。 */
  function toCoreHistory(): CoreMessage[] {
    return store.messages
      .filter((m) => (m.role === 'user' || m.role === 'assistant') && !m.error && m.content.trim())
      .map((m) => ({ role: m.role, content: m.content, ts: m.timestamp }))
  }

  function stopSync() {
    if (syncTimer !== null) {
      window.clearInterval(syncTimer)
      syncTimer = null
    }
  }

  function resetSession() {
    stopGenerating()
    clearGatewaySession()
    store.resetSession()
    store.loading = false
  }

  function sendQuickPrompt(prompt: string) {
    input.value = prompt
    sendMessage()
  }

  async function sendMessage() {
    const text = input.value.trim()
    if (!text || store.loading) return

    // 单机模式：不连服务端，但**可以**用本机智能体——前提是用户自己填了一条模型服务（BYOK）。
    // 这里不过 preflightGateway、不 ensureAgentHost、不 syncMcpMode：那三步都是网关侧的事。
    const standalone = useUserStore().isStandalone
    if (standalone && !models.standaloneReady) {
      ElMessage.warning(
        '单机模式的本机智能体需要一个你自己的模型：设置 → 模型设置 → 添加 OpenAI 兼容 / Anthropic 配置（填你自己的接口地址与密钥即可，不需要在本机安装模型；token 费用由你付给该服务方）'
      )
      return
    }

    if (!standalone && !getToken()) {
      ElMessage.warning('请先登录：策略智能体需要登录态才能调用策略、回测与交易接口')
      return
    }

    input.value = ''
    store.addMessage({ role: 'user', content: text, timestamp: Date.now() })
    // 本轮「数字出处」的证据池：用户原话 + 每个工具的真实返回。
    // 回答阶段拿它核一遍数字，见 utils/numberFidelity。
    const turnEvidence: unknown[] = [text]
    store.loading = true
    scrollToBottom()

    // 走网关且没有自有密钥时先体检一次，避免用户干等十几秒才看到 400
    if (!standalone) {
      const preflightError = await preflightGateway()
      if (preflightError) {
        store.addMessage({
          role: 'assistant',
          content: `调用失败: ${preflightError}`,
          error: true,
          timestamp: Date.now(),
        })
        store.loading = false
        scrollToBottom()
        ElMessage.warning('后端 AI 渠道当前不可用')
        return
      }
    }

    abortController = new AbortController()
    const history = toCoreHistory().slice(0, -1) // 去掉刚加入的本轮用户消息，避免重复

    // 旧版本保存的 BYOK 配置可能还没进过白名单；发请求前按配置补一次。
    // 这里不阻断：写失败时真实请求会给出更具体的网络错误。
    const byokConfigs = (standalone ? models.standaloneConfigs : models.configs).filter(
      (c) => c.providerType !== 'gateway',
    )
    await Promise.all(byokConfigs.map((c) => ensureOutboundHost(c.baseUrl)))

    // 用对象持有"当前正在流式的消息"：它在回调里赋值，TS 对 try 块内的 let 变量
    // 会按控制流收窄成 null，导致结束后读 content 报 never。
    const liveRef: { current: CoreMessage | null } = { current: null }

    try {
      // 两条链路只差"模型从哪来、工具打到哪"：
      // - 在线：网关模型 + 云端 MCP 工具（需要登录态）
      // - 单机：用户自己的模型（BYOK，接口自己填，不装模型）+ 本机引擎四个工具，只有一条指向该接口的出网
      const engine = standalone
        ? new AgentEngine({
            router: new ModelRouter(models.standaloneConfigs),
            // localAgentMcp 与 MCPClient 同形状（listTools/callTool），这里按结构断言
            mcp: localAgentMcp as unknown as MCPClient,
            systemPrompt: buildSystemPrompt('A股', { local: true }) + STANDALONE_AGENT_RULES,
            tools: LOCAL_AGENT_TOOLS,
            providerFactory: createDesktopProvider,
            // 推理模型一次工具往返常跨多轮（思考 + 调用 + 汇总），3 轮会在一半就掐断，
            // 用户拿不到最终结论；单机工具都是本机只读操作，放宽到 6 轮更实用。
            maxIterations: 6,
            // 模型凭记忆调云端工具名（create_version/backtest.run 等）时，直接给替代
            // 建议并收尾，不再回填错误让它原样重试 6 轮（对话台实测同一条错误刷屏）。
            unavailableToolHint: (name) => localToolHint(name) || undefined,
          })
        : new AgentEngine({
            router: new ModelRouter(models.configs),
            mcp: mcpClient,
            systemPrompt: buildSystemPrompt('A股'),
            tools: await mcpClient.listTools(),
            providerFactory: createDesktopProvider,
          })
      if (!standalone) {
        ensureAgentHost()
        syncMcpMode()
      }

      // 引擎在流式场景下就地累加同一个消息对象，UI 侧定时同步即可得到打字机效果。
      syncTimer = window.setInterval(() => {
        if (liveRef.current) store.setLastAssistantContent(liveRef.current.content)
      }, 120)

      await engine.run(
        history,
        text,
        { stream: true, signal: abortController.signal, preference: models.preference },
        {
          onMessage(msg: CoreMessage) {
            if (msg.role !== 'assistant') return
            if (liveRef.current === msg) return
            liveRef.current = msg
            store.addMessage({
              role: 'assistant',
              content: msg.content || '',
              streaming: true,
              timestamp: Date.now(),
            })
            scrollToBottom()
          },
          onToolCall(call: ToolCall) {
            store.addMessage({
              role: 'tool',
              toolName: call.name,
              content: `正在${toolLabel(call.name)}…`,
              streaming: true,
              timestamp: Date.now(),
            })
            scrollToBottom()
          },
          onToolResult(call: ToolCall, result: unknown) {
            // 原始结果（未截断）进证据池：toolDetailText 只留 6000 字，
            // 尾部被截掉的数字也要能核上。
            turnEvidence.push(result)
            store.updateLastTool(
              summarizeToolResult(call.name, result),
              true,
              toolDetailText(result),
            )
          },
          onUsage(u: { promptTokens: number; completionTokens: number; model: string }) {
            store.addUsage(u)
          },
        },
      )
      // 结束时补最后一次同步：本地模型 / 本地桩常常在 100ms 内就把整个流发完，
      // 120ms 的同步定时器可能一次都没触发，界面会留下一个内容为空的气泡（看起来像"不出字"）。
      if (liveRef.current?.content) store.setLastAssistantContent(liveRef.current.content)
      store.finishLastAssistant()
      // 数字出处校验：默认跟着回答一起出，可在本地关掉（kk_number_fidelity=0）。
      // 放在 finishLastAssistant 之后，避免流式同步把标注后的正文又覆盖回原文。
      if (liveRef.current?.content && isNumberFidelityEnabled()) {
        const report = annotateText(liveRef.current.content, buildPool(turnEvidence))
        if (report.total > 0) store.attachFidelity(report)
      }
    } catch (e: unknown) {
      const isAbort = e instanceof Error && e.name === 'AbortError'
      if (isAbort) {
        store.updateLastTool('已停止', true)
        store.finishLastAssistant()
      } else {
        const raw = e instanceof Error ? e.message : String(e)
        // 后端未配置 AI 渠道时给出可执行的下一步，而不是把网关原话直接甩给用户。
        const errMsg = raw.includes('渠道未配置')
          ? `${raw}（可点右上角「模型设置」填入自有模型密钥，或让管理员在后台配置渠道路由）`
          : raw
        const last = store.messages[store.messages.length - 1]
        if (last && last.role === 'assistant') {
          last.content = last.content || `调用失败: ${errMsg}`
          last.streaming = false
          last.error = true
        } else {
          store.addMessage({
            role: 'assistant',
            content: `调用失败: ${errMsg}`,
            error: true,
            timestamp: Date.now(),
          })
        }
        ElMessage.error(errMsg)
      }
    } finally {
      stopSync()
      liveRef.current = null
      store.loading = false
      abortController = null
      scrollToBottom()
    }
  }

  function stopGenerating() {
    if (abortController) {
      abortController.abort()
      abortController = null
    }
    stopSync()
    store.finishLastAssistant()
    store.loading = false
  }

  function renderMessage(content: string): string {
    return renderMarkdown(content)
  }

  onUnmounted(stopSync)

  return {
    input,
    msgListRef,
    canSend,
    messages: store.messages,
    // store.loading / store.sessionId 是 Pinia 解包后的裸值，直接往外抛的话
    // 组件拿到的是 setup 那一刻的快照（流式时按钮永远不转、重置后标签不消失）。
    // 这里用 computed 包成只读 ref，模板里取值即可保持实时。
    loading: computed(() => store.loading),
    sessionId: computed(() => store.sessionId),
    quickPrompts: computed(() =>
      useUserStore().isStandalone ? standaloneQuickPrompts : agentQuickPrompts,
    ),
    sendMessage,
    sendQuickPrompt,
    resetSession,
    stopGenerating,
    renderMessage,
    scrollToBottom,
  }
}
