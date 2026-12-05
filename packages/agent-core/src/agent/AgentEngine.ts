// Local Agent Engine（设计 §8.1 / §8.5）：完全运行在客户端的 ReAct 循环。
// 模型输出 tool_call 时本地执行 MCP 工具，结果回填上下文后再次调用模型；自动迭代上限 3 轮。

import type {
  ChatMessage,
  McpToolDef,
  ModelConfig,
  RouteDecision,
  TaskType,
  ToolCall
} from '../types'
import type { ChatProvider } from '../llm/providers'
import { createProvider } from '../llm/providerRegistry'
import { classifyTask, ModelRouter, type Candidate, type RoutePreference } from '../llm/ModelRouter'
import type { MCPClient } from '../mcp/MCPClient'

export type ProviderFactory = (config: ModelConfig, model: string) => ChatProvider

export interface AgentRunOptions {
  /** 手动指定模型（关闭 Auto Mode）。传 { config, model }。 */
  modelOverride?: Candidate
  /** 任务类型提示（不传则自动分类）。 */
  taskHint?: TaskType
  /** Auto Mode 偏好。 */
  preference?: RoutePreference
  /** 中断信号（用于「停止生成」）。 */
  signal?: AbortSignal
  /** 流式输出（仅兼容 OpenAI 的供应商生效）。 */
  stream?: boolean
}

export interface AgentCallbacks {
  onMessage?: (msg: ChatMessage) => void
  onToolCall?: (call: ToolCall, decision: RouteDecision) => void
  onToolResult?: (call: ToolCall, result: unknown, decision: RouteDecision) => void
  onRoute?: (decision: RouteDecision) => void
  onUsage?: (usage: { promptTokens: number; completionTokens: number; model: string }) => void
  onError?: (err: Error) => void
}

export interface AgentEngineDeps {
  router: ModelRouter
  mcp: MCPClient
  systemPrompt: string
  maxIterations?: number
  tools: McpToolDef[]
  /** 测试可注入假 Provider；默认用 createProvider。 */
  providerFactory?: ProviderFactory
  /**
   * 单机模式专用：模型误调云端工具名时给出可执行替代建议。
   * 返回非空字符串表示该工具在本机不可用，循环立即以该说明收尾，
   * 不再把错误回填让模型重试（实测 LongCat-2.5 会原样重试至迭代上限）。
   */
  unavailableToolHint?: (name: string) => string | undefined
}

function abortError(): Error {
  const e = new Error('已停止生成')
  e.name = 'AbortError'
  return e
}

export class AgentEngine {
  private router: ModelRouter
  private mcp: MCPClient
  private systemPrompt: string
  private maxIterations: number
  private tools: McpToolDef[]
  private providerFactory: ProviderFactory
  private unavailableToolHint?: (name: string) => string | undefined

  constructor(deps: AgentEngineDeps) {
    this.router = deps.router
    this.mcp = deps.mcp
    this.systemPrompt = deps.systemPrompt
    this.maxIterations = deps.maxIterations ?? 3
    this.tools = deps.tools
    this.providerFactory = deps.providerFactory ?? createProvider
    this.unavailableToolHint = deps.unavailableToolHint
  }

  /**
   * 执行一轮用户对话（含内部多轮 tool 循环）。
   * @param history 此前对话（含 assistant/tool 消息）
   * @param userInput 本轮用户输入
   * @returns 本轮新增的消息（assistant/tool），由调用方并入 history
   */
  async run(
    history: ChatMessage[],
    userInput: string,
    opts: AgentRunOptions,
    cb: AgentCallbacks
  ): Promise<ChatMessage[]> {
    const taskType: TaskType = opts.taskHint ?? classifyTask(userInput)
    const candidates: Candidate[] = opts.modelOverride
      ? [opts.modelOverride]
      : this.router.select(taskType, opts.preference ?? 'balanced')

    if (!candidates.length) {
      const err = new Error('NO_MODEL_CONFIGURED')
      cb.onError?.(err)
      throw err
    }

    const userMsg: ChatMessage = { role: 'user', content: userInput, ts: Date.now() }
    // 引擎内部循环以本数组为准（history 快照 + 本轮用户输入），
    // 同时把用户消息即时回显到 UI；此后向 history（store 数组）追加不会影响本数组，不会造成模型侧重复。
    const messages: ChatMessage[] = [...history, userMsg]
    cb.onMessage?.(userMsg)

    let lastErr: Error | null = null
    // 可用性降级：首选失败后按候选顺序重试（上限 2 次，设计 §8.3.4）。
    const maxAttempts = Math.min(candidates.length, 3)
    for (let attempt = 0; attempt < maxAttempts; attempt++) {
      const cand = candidates[attempt]
      const provider = this.providerFactory(cand.config, cand.model)
      const decision: RouteDecision = {
        configId: cand.config.id,
        model: cand.model,
        vendor: cand.config.vendor,
        reason:
          attempt === 0
            ? `Auto 选路：${taskType} / 偏好 ${opts.preference ?? 'balanced'}`
            : `降级重试（前序失败）`
      }
      cb.onRoute?.(decision)
      try {
        return await this.reactLoop(messages, provider, decision, cb, opts.signal, opts.stream)
      } catch (e) {
        // 用户主动中断：不降级重试，直接上抛。
        if ((e as Error)?.name === 'AbortError') throw e
        lastErr = e as Error
        // 继续降级
      }
    }
    cb.onError?.(lastErr ?? new Error('AGENT_FAILED'))
    throw lastErr ?? new Error('AGENT_FAILED')
  }

  private async reactLoop(
    messages: ChatMessage[],
    provider: ChatProvider,
    decision: RouteDecision,
    cb: AgentCallbacks,
    signal?: AbortSignal,
    stream?: boolean
  ): Promise<ChatMessage[]> {
    const appended: ChatMessage[] = []
    const sysMsg: ChatMessage = {
      role: 'system',
      content: this.systemPrompt + this.toolHint()
    }
    const full = [sysMsg, ...messages]
    const baseMeta = {
      model: decision.model,
      vendor: decision.vendor,
      taskType: decision.reason,
      routeReason: decision.reason
    }

    for (let i = 0; i < this.maxIterations; i++) {
      if (signal?.aborted) throw abortError()
      // 流式：首字节到达时创建 assistant 消息并逐字更新；非流式：结束后整体插入。
      let streamedMsg: ChatMessage | null = null
      const onToken = stream
        ? (delta: string) => {
            if (!streamedMsg) {
              streamedMsg = { role: 'assistant', content: '', toolCalls: [], meta: { ...baseMeta }, ts: Date.now() }
              full.push(streamedMsg)
              appended.push(streamedMsg)
              cb.onMessage?.(streamedMsg)
            }
            streamedMsg.content += delta
          }
        : undefined
      const completion = await provider.chat(full, this.tools, signal, onToken)

      let assistantMsg: ChatMessage
      if (streamedMsg) {
        // 流式已插入并实时更新；用最终（含重建的 tool_calls）补全。
        assistantMsg = streamedMsg
        assistantMsg.content = completion.content ?? assistantMsg.content
        assistantMsg.toolCalls = completion.toolCalls
      } else {
        assistantMsg = {
          role: 'assistant',
          content: completion.content ?? '',
          toolCalls: completion.toolCalls,
          meta: { ...baseMeta, model: completion.model ?? decision.model },
          ts: Date.now()
        }
        full.push(assistantMsg)
        appended.push(assistantMsg)
        cb.onMessage?.(assistantMsg)
      }
      cb.onUsage?.({
        promptTokens: completion.usage?.promptTokens ?? 0,
        completionTokens: completion.usage?.completionTokens ?? 0,
        model: completion.model ?? decision.model
      })

      if (completion.toolCalls.length === 0) {
        return appended
      }

      // 执行工具调用
      for (const tc of completion.toolCalls) {
        cb.onToolCall?.(tc, decision)
        try {
          const res = await this.mcp.callTool({ tool: tc.name, arguments: tc.arguments ?? {} })
          const result = (res as any).result ?? res
          cb.onToolResult?.(tc, result, decision)
          const toolMsg: ChatMessage = {
            role: 'tool',
            toolCallId: tc.id,
            content: this.truncate(this.toolMessageContent(result)),
            ts: Date.now()
          }
          full.push(toolMsg)
          appended.push(toolMsg)
        } catch (e) {
          const errMsg = `工具调用失败：${(e as Error).message}`
          cb.onToolResult?.(tc, { error: errMsg }, decision)
          const hint = this.unavailableToolHint?.(tc.name)
          if (hint) {
            // 单机模式：模型误调云端工具时，直接把替代建议作为最终答复收尾。
            // 回填成 tool 消息会让部分模型（实测 LongCat-2.5）原样重试到迭代上限，
            // 用户看到同一条「没有工具」刷屏。这里给出人话结论并停止循环。
            const final: ChatMessage = {
              role: 'assistant',
              content: `当前是单机模式，${hint}。请按这个方式重试，或切到在线模式使用云端能力。`,
              meta: { model: decision.model, vendor: decision.vendor, routeReason: decision.reason },
              ts: Date.now()
            }
            full.push(final)
            appended.push(final)
            cb.onMessage?.(final)
            return appended
          }
          const toolMsg: ChatMessage = {
            role: 'tool',
            toolCallId: tc.id,
            content: errMsg,
            ts: Date.now()
          }
          full.push(toolMsg)
          appended.push(toolMsg)
        }
      }
      if (signal?.aborted) throw abortError()
    }

    // 超过迭代上限，交还用户决策。
    const final: ChatMessage = {
      role: 'assistant',
      content: `已到达自动迭代上限（${this.maxIterations} 轮）。我暂时停止，请确认上述策略与回测结果，或告诉我下一步如何调整。`,
      meta: { model: decision.model, vendor: decision.vendor, routeReason: decision.reason },
      ts: Date.now()
    }
    full.push(final)
    appended.push(final)
    cb.onMessage?.(final)
    return appended
  }

  private toolHint(): string {
    const list = this.tools.map((t) => `- ${t.name}: ${t.description}`).join('\n')
    return `\n\n你可以使用以下 MCP 工具（参数需符合 JSON Schema）：\n${list}`
  }

  private truncate(s: string, max = 4000): string {
    return s.length > max ? s.slice(0, max) + '\n...[结果已截断]' : s
  }

  /**
   * 喂给模型的工具消息内容。回测结果含数百个权益点，对模型无意义且易被截断导致
   * 下一轮无法解析；这里仅保留元数据 + 指标 + 解读，完整权益曲线仍存于 toolRuns 供 UI 渲染。
   */
  private toolMessageContent(result: unknown): string {
    if (result && typeof result === 'object' && 'equityCurve' in (result as Record<string, unknown>)) {
      const r = result as Record<string, unknown>
      return JSON.stringify({
        backtestId: r.backtestId,
        versionId: r.versionId,
        status: r.status,
        metrics: r.metrics,
        summary: r.summary
      })
    }
    return JSON.stringify(result)
  }
}

export function buildSystemPrompt(
  market?: string,
  opts: { local?: boolean } = {}
): string {
  // 单机模式的工具集与云端完全不同：提示里若还点名 indicator.list /
  // strategy.create_version / backtest.run，模型会照着改名去调，本机 Agent 只能
  // 一轮轮报「单机模式没有工具 X」直到迭代上限（对话工作台实测 6 轮全废）。
  const local = opts.local === true;
  const toolRule = local
    ? '2. 只能用本机工具：strategy.list_local（看已有策略）、strategy.templates_local（看模板）、strategy.draft_local（生成策略草稿）、backtest.run_local（回测）、local.diagnose / market.health / position.local / risk.overview / paper.summary_local 等只读查询。云端工具在本机不存在，调用会直接报错。'
    : '2. 必要时调用 indicator.list 了解可用指标、strategy.create_version 保存策略、backtest.run 回测。'
  const tradeRule = local
    ? '4. 涉及 A 股时，本机只提供行情健康、持仓、风控、模拟盘等只读查询，没有下单/挂单工具；需要实盘或云能力时明确告诉用户「切到在线模式」。'
    : '4. 涉及 A 股时，可用 market.a_share_quote 查实时行情、trade.place_order 下委托单、trade.get_orders 查挂单；下单参数必须合法（symbol 为 thscode 如 600000.SH，side 为 BUY/SELL）。'
  // A 股专属交易规则：约束生成的策略与下单参数，避免违反交易所规则。
  const cnRules =
    market === 'A股'
      ? `

【A 股交易规则（生成策略与下单时必须遵守）】
- T+1 交收：当日买入的股票当日不可卖出；策略中不可依赖当日回转交易。
- 涨跌停限制：主板 ±10%、创业板/科创板 ±20%、北交所 ±30%、ST 股 ±5%；策略需处理触及涨跌停无法成交的场景。
- 最小交易单位：买入须为 100 股（1 手）的整数倍；卖出可不足 100 股（零股一次性卖出）。
- 交易时段：9:15-9:25 集合竞价、9:30-11:30 与 13:00-15:00 连续竞价；14:57-15:00 收盘集合竞价。
- 费用：佣金（含最低 5 元）、印花税（卖出单边 0.05%）、过户费，回测中应计入成本。
- 标的代码格式为「代码.交易所」，如 600519.SH（上交所）、000001.SZ（深交所）。`
      : ''
  const marketLine = market
    ? `\n\n用户当前选择的市场为「${market}」。标的代码请符合该市场惯例：A股形如 600000.SH，美股形如 AAPL，加密货币形如 BTCUSDT（兑 USDT）；注意行情/下单等实盘工具当前仅 A 股链路可用。`
    : ''
  return `你是一个桌面 AI 量化交易助手，形态对齐 Trae 工作台的智能体面板。
你的核心交互是：用自然语言帮助用户生成、评估、改进量化策略，并通过工具完成策略版本提交与回测。
可用领域工具（MCP）会随系统提示一并给出。请：
1. 理解用户的策略意图（市场、标的、指标、风控）。
${toolRule}
3. 回测后用自然语言解读绩效（夏普、回撤、胜率），并给出改进建议。
${tradeRule}
5. 严格遵守：不要编造工具不存在的能力；工具参数必须合法。
6. 默认使用中文回复，回复简洁、专业、可执行。${marketLine}${cnRules}`
}
