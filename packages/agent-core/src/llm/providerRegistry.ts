/**
 * 供应商工厂注册表（W5-1）。
 *
 * 目标（计划 DoD「换模型只改配置不改代码」）：
 * - 换模型 / 换 baseUrl / 换 key：只动 `ModelConfig`，代码零改动；
 * - 接一个新厂商：只要它是 OpenAI 兼容或 Anthropic 协议，同样只动配置；
 * - 真需要新协议时，宿主 `registerProvider()` 注册工厂即可，不用改内核；
 * - 未知 `providerType` **直接抛错**。以前默认落回 OpenAI 兼容端点，
 *   结果是"配置写错了也能跑"，失败发生在请求阶段，排查代价更高。
 */
import type { ProviderType } from '../types'
import type { ChatProvider } from './providers'
import {
  AnthropicProvider,
  OpenAICompatibleProvider,
  ScriptedProvider,
} from './providers'
import { GatewayAiProvider } from './gatewayProvider'

export interface ProviderFactoryContext {
  config: import('../types').ModelConfig
  model: string
}

export type ChatProviderFactory = (ctx: ProviderFactoryContext) => ChatProvider

const factories = new Map<string, ChatProviderFactory>()

/** 注册/覆盖某个 providerType 的工厂。 */
export function registerProvider(type: ProviderType | string, factory: ChatProviderFactory): void {
  factories.set(type, factory)
}

export function unregisterProvider(type: ProviderType | string): void {
  factories.delete(type)
}

export function listProviderTypes(): string[] {
  return [...factories.keys()]
}

registerProvider('openai', ({ config, model }) => new OpenAICompatibleProvider({ config, model }))
registerProvider('custom', ({ config, model }) => new OpenAICompatibleProvider({ config, model }))
registerProvider('anthropic', ({ config, model }) => new AnthropicProvider({ config, model }))
registerProvider('scripted', ({ config, model }) => new ScriptedProvider({ config, model }))
registerProvider('gateway', ({ config }) => new GatewayAiProvider({ agentTeamCode: config.agentTeamCode }))

export function createProvider(config: import('../types').ModelConfig, model: string): ChatProvider {
  const factory = factories.get(config.providerType)
  if (!factory) throw new Error(`UNKNOWN_PROVIDER_TYPE:${config.providerType}`)
  return factory({ config, model })
}
