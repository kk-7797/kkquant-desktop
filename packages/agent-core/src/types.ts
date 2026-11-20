// 全局领域类型：LLM / MCP / Agent / 策略 / 回测
// 这些类型在浏览器端（Agent Engine / MCP Client）与 Node 端（quant-tool-server）共享。

/** 模型供应商类型。openai 兼容端点覆盖 OpenAI / DeepSeek / 智谱 GLM / 自定义；gateway 走 kk-ai 网关对话。 */
export type ProviderType = 'openai' | 'anthropic' | 'custom' | 'scripted' | 'gateway'

/** 供应商模板标识，用于 UI 预设与定价查表。 */
export type VendorKind = 'openai' | 'anthropic' | 'deepseek' | 'glm' | 'custom' | 'gateway'

/** 任务分类（Auto Mode 路由依据，见设计文档 §8.3）。 */
export type TaskType = 'CODE_GEN' | 'CHAT' | 'ANALYSIS' | 'LONG_CTX'

/** 单次模型配置（BYOK）。 */
export interface ModelConfig {
  id: string
  vendor: VendorKind
  providerType: ProviderType
  /** 网关模式下可选：指定 Agent Team Code，走服务端多角色 Agent 编排（工具在后端真实执行）。 */
  agentTeamCode?: string
  label: string
  apiKey: string
  baseUrl: string
  models: ModelEntry[]
  priority: number // 1-10，Auto Mode 参考
  enabled: boolean
}

export interface ModelEntry {
  /** 供应商下的实际模型名，如 gpt-4o、deepseek-v3、glm-4.5-air。 */
  id: string
  label: string
  /** 能力标记 */
  capabilities: {
    toolUse: boolean
    minContextK: number
  }
  /** 每百万 token 单价（输入/输出），单位：美元。用于成本优先排序。 */
  price: { inputPerM: number; outputPerM: number }
  /** 模型档位（质量优先排序用，越高越优）。 */
  tier: number
}

/** 一次实际选路结果（透明可查，显示在消息气泡元信息）。 */
export interface RouteDecision {
  configId: string
  model: string
  vendor: VendorKind
  reason: string
}

/** MCP 工具 JSON Schema 描述（tools/list 下发）。 */
export interface McpToolDef {
  name: string
  description: string
  inputSchema: Record<string, unknown>
}

/** MCP tools/call 请求体（对齐设计文档 §6.2 I-05）。 */
export interface McpToolCall {
  tool: string
  arguments: Record<string, unknown>
  sessionId?: string
}

export interface McpToolResult {
  result: unknown
}

/** Agent 对话消息。 */
export type ChatRole = 'system' | 'user' | 'assistant' | 'tool'

export interface ChatMessage {
  role: ChatRole
  content: string
  /** tool_call 列表（assistant）。 */
  toolCalls?: ToolCall[]
  /** tool 角色消息绑定的调用 id。 */
  toolCallId?: string
  /** 元信息：模型选路、任务类型等。 */
  meta?: Record<string, unknown>
  /** 时间戳。 */
  ts?: number
}

export interface ToolCall {
  id: string
  name: string
  arguments: Record<string, unknown>
}

/** LLM 供应商归一化后的对话返回。 */
export interface ChatCompletion {
  content: string | null
  toolCalls: ToolCall[]
  /** 用量（token）。 */
  usage?: { promptTokens: number; completionTokens: number }
  /** 实际模型名（部分供应商会回显）。 */
  model?: string
}

/** 策略项目 / 版本 / 回测 等领域实体（与 design §7 对齐）。 */
export interface StrategyProject {
  id: string
  userId: string
  name: string
  market: string
  createdAt: string
}

export interface StrategyVersion {
  id: string
  projectId: string
  versionNo: number
  code: string
  codeOssKey: string
  paramSchema: Record<string, unknown>
  status: 'DRAFT' | 'APPROVED'
  createdAt: string
}

export interface BacktestMetrics {
  totalReturn: number
  annualReturn: number
  sharpe: number
  maxDrawdown: number
  winRate: number
  trades: number
  sampleIn: number
  sampleOut: number
}

export interface EquityPoint {
  date: string
  equity: number
  benchmark: number
}

export interface BacktestResult {
  backtestId: string
  versionId: string
  status: 'RUNNING' | 'DONE' | 'FAILED'
  metrics: BacktestMetrics
  equityCurve: EquityPoint[]
  summary: string
}

export interface RiskEvent {
  id: string
  symbol: string
  action: string
  level: 'INFO' | 'WARN' | 'DANGER'
  message: string
  ts: string
}

export interface Position {
  symbol: string
  side: 'LONG' | 'SHORT'
  qty: number
  avgPrice: number
  marketPrice: number
  pnl: number
}

export interface MarketListing {
  id: string
  title: string
  author: string
  strategy: string
  priceMonthly: number
  sharpe: number
  maxDrawdown: number
  rating: number
  subscribers: number
}
