/**
 * @kk/agent-core —— 从 `apps/Agent/src/core` 抽出的本地 Agent 内核（W5-0）。
 *
 * 设计约束：
 * 1. 内核**不认宿主**：HTTP 客户端、token、网关地址都由宿主通过
 *    `configureAgentCore()` 注入（见 `runtime/deps.ts`）；
 * 2. 只要 `modelOverride` + `providerFactory` 就能脱离网关跑 ReAct——
 *    这是游客态（W5-5）与本地 AI 三技能的基础；
 * 3. 对外只导出稳定入口，内部目录可重构。
 */
export { AgentEngine, buildSystemPrompt } from './agent/AgentEngine'
export type {
  AgentCallbacks,
  AgentEngineDeps,
  AgentRunOptions,
  ProviderFactory,
} from './agent/AgentEngine'
export { ModelRouter, classifyTask } from './llm/ModelRouter'
export type { Candidate, RoutePreference } from './llm/ModelRouter'
export { createProvider, registerProvider, unregisterProvider, listProviderTypes } from './llm/providerRegistry'
export { clearGatewaySession } from './llm/gatewayProvider'
export type { ChatProviderFactory, ProviderFactoryContext } from './llm/providerRegistry'
export { OpenAICompatibleProvider, AnthropicProvider, ScriptedProvider } from './llm/providers'
export type { ChatProvider, ChatProviderOptions, FetchLike } from './llm/providers'
export { MCPClient } from './mcp/MCPClient'
export type { MCPClientOptions } from './mcp/MCPClient'
export { dispatchTool, TOOL_DEFS } from './mcp/localTools'
export { dispatchBackendTool } from './mcp/backendTools'
export { MemoryStore, LocalStorageStore } from './mcp/store'
export type { StoreBackend } from './mcp/store'
export { toolRegistry, registerTool, ToolRegistry } from './tools/registry'
export type { ToolRegistration, ToolRegistryIssue } from './tools/registry'
export { KeyVault, MemorySecretBackend, maskSecret, redactSecrets, sanitizeModelConfigs, validateModelConfig } from './secure/keyVault'
export type { SecretBackend, ModelConfigProblem } from './secure/keyVault'
export { runStrategySignal } from './sandbox/SandboxRunner'
export { secureGet, secureGetCached, secureRemove, secureSet } from './secure/SecureStorage'
export { DEFAULT_MODELS, VENDOR_PRESETS } from './llm/pricing'
export { configureAgentCore, resetAgentCoreHost, getBackendApi, getToken, resolveApiBase, API_BASE_LS_KEY } from './runtime/deps'
export type { AgentCoreHost, AgentBackendApi } from './runtime/deps'
export type {
  BacktestResult,
  ChatCompletion,
  ChatMessage,
  EquityPoint,
  MarketListing,
  McpToolCall,
  McpToolDef,
  McpToolResult,
  ModelConfig,
  ModelEntry,
  Position,
  ProviderType,
  RiskEvent,
  RouteDecision,
  StrategyVersion,
  TaskType,
  ToolCall,
  VendorKind,
} from './types'
