// 内置模型单价表与供应商预设（设计 §8.3：成本优先排序依赖单价）。
// 价格需定期维护（设计文档待确认项 7），此处为默认值（美元 / 每百万 token）。

import type { ModelConfig, ProviderType, VendorKind } from '../types'

export const VENDOR_PRESETS: Record<
  VendorKind,
  { label: string; providerType: ProviderType; defaultBaseUrl: string }
> = {
  openai: {
    label: 'OpenAI',
    providerType: 'openai',
    defaultBaseUrl: 'https://api.openai.com/v1'
  },
  anthropic: {
    label: 'Anthropic',
    providerType: 'anthropic',
    defaultBaseUrl: 'https://api.anthropic.com'
  },
  deepseek: {
    label: 'DeepSeek',
    providerType: 'openai',
    defaultBaseUrl: 'https://api.deepseek.com'
  },
  glm: {
    label: '智谱 GLM',
    providerType: 'openai',
    defaultBaseUrl: 'https://open.bigmodel.cn/api/paas/v4'
  },
  custom: {
    label: '自定义 OpenAI 兼容',
    providerType: 'custom',
    defaultBaseUrl: ''
  },
  gateway: {
    label: '网关 LLM（/ai）',
    providerType: 'gateway',
    defaultBaseUrl: ''
  }
}

/** 供应商 -> 默认模型清单（含单价/档位/能力）。 */
export const DEFAULT_MODELS: Record<VendorKind, ModelConfig['models']> = {
  openai: [
    {
      id: 'gpt-4o',
      label: 'GPT-4o',
      capabilities: { toolUse: true, minContextK: 128 },
      price: { inputPerM: 2.5, outputPerM: 10 },
      tier: 9
    },
    {
      id: 'gpt-4o-mini',
      label: 'GPT-4o mini',
      capabilities: { toolUse: true, minContextK: 128 },
      price: { inputPerM: 0.15, outputPerM: 0.6 },
      tier: 6
    }
  ],
  anthropic: [
    {
      id: 'claude-sonnet-4-5',
      label: 'Claude Sonnet 4.5',
      capabilities: { toolUse: true, minContextK: 200 },
      price: { inputPerM: 3, outputPerM: 15 },
      tier: 9
    }
  ],
  deepseek: [
    {
      id: 'deepseek-chat',
      label: 'DeepSeek-V3',
      capabilities: { toolUse: true, minContextK: 64 },
      price: { inputPerM: 0.27, outputPerM: 1.1 },
      tier: 7
    },
    {
      id: 'deepseek-reasoner',
      label: 'DeepSeek-R1',
      capabilities: { toolUse: true, minContextK: 64 },
      price: { inputPerM: 0.55, outputPerM: 2.19 },
      tier: 8
    }
  ],
  glm: [
    {
      id: 'glm-4.5-air',
      label: 'GLM-4.5-Air',
      capabilities: { toolUse: true, minContextK: 128 },
      price: { inputPerM: 0.5, outputPerM: 0.5 },
      tier: 6
    }
  ],
  gateway: [
    {
      id: 'gateway-ai',
      label: '网关 AI 对话',
      // 网关对话由服务端（kk-ai）编排工具，前端不产出 tool_calls；
      // 但仍需标记为可路由（toolUse: true），否则会被 ModelRouter 过滤导致无可用候选。
      capabilities: { toolUse: true, minContextK: 32 },
      price: { inputPerM: 0, outputPerM: 0 },
      tier: 5
    }
  ],
  custom: []
}
