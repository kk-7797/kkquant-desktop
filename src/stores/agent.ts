// Agent 模型配置（Auto Mode 选路的配置源）。
// 默认内置一条「KK 网关」配置：模型推理走后端 kk-ai，无需用户填密钥即可用；
// 用户也可在此追加 BYOK 配置（OpenAI 兼容 / Anthropic），Auto Mode 会按质量/成本偏好排序。
//
// W5-1：apiKey 不再跟着配置一起进 localStorage/JSON。
// 配置（id/label/baseUrl/models…）落普通存储，密钥单独进 KeyVault（桌面端 Stronghold 加密），
// 启动时异步补水；没补水成功就视为"没有密钥"，让用户看见"要重填"，而不是用一个空 key 去请求。

import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import type { ModelConfig, ModelConfigProblem, RoutePreference } from '@kk/agent-core'
import {
  ModelRouter,
  sanitizeModelConfigs,
  validateModelConfig,
  maskSecret,
} from '@kk/agent-core'
import { secureStorage } from '@/utils/storage'
import { ensureAgentHost, getKeyVault, secretBackendLabel } from '@/agent/host'

const CFG_KEY = 'agent_model_configs'
const PREF_KEY = 'agent_route_preference'

export const GATEWAY_CONFIG: ModelConfig = {
  id: 'kk-gateway',
  vendor: 'gateway',
  providerType: 'gateway',
  label: 'KK 网关（服务端模型）',
  apiKey: '',
  baseUrl: '',
  models: [
    {
      id: 'gateway-ai',
      label: 'kk-ai 通用对话',
      capabilities: { toolUse: true, minContextK: 64 },
      price: { inputPerM: 0, outputPerM: 0 },
      tier: 2,
    },
  ],
  priority: 6,
  enabled: true,
}

function loadConfigs(): ModelConfig[] {
  const stored = secureStorage.getJSON<ModelConfig[]>(CFG_KEY)
  const list = Array.isArray(stored) ? stored : []
  // 网关配置始终存在且始终可用（它不依赖用户密钥）
  const gateway = list.find((c) => c.id === GATEWAY_CONFIG.id) ?? { ...GATEWAY_CONFIG }
  // 落盘配置里不会有 key；即使历史数据里残留，也在这里剥掉，避免继续扩散。
  // 旧版本内置的演示模型（providerType=scripted）不属于客户端能力，历史配置一律丢弃。
  const configs = sanitizeModelConfigs([
    { ...gateway, enabled: true },
    ...list.filter((c) => c.id !== GATEWAY_CONFIG.id),
  ]).filter((c) => (c.providerType as string) !== 'scripted')
  return configs
}

function loadPreference(): RoutePreference {
  const v = secureStorage.get(PREF_KEY)
  return v === 'quality' || v === 'cost' ? v : 'balanced'
}

// 路由实例非响应式：配置变化时用 setConfigs 同步。
const router = new ModelRouter([])

export const useAgentModelStore = defineStore('agent-model', () => {
  const configs = ref<ModelConfig[]>(loadConfigs())
  const preference = ref<RoutePreference>(loadPreference())

  router.setConfigs(configs.value)

  const byokConfigs = computed(() => configs.value.filter((c) => c.providerType !== 'gateway'))
  const hasByok = computed(() => byokConfigs.value.some((c) => c.enabled && c.apiKey))
  const enabledCount = computed(() => configs.value.filter((c) => c.enabled).length)
  /**
   * 单机模式（零出网）里能用的模型：只认 BYOK，且必须有密钥、有支持 toolUse 的模型。
   * 网关配置（`kk-gateway`）在单机下被**排除**——它自己就要打网关取模型，等于偷偷出网。
   */
  const standaloneConfigs = computed(() =>
    byokConfigs.value.filter(
      (c) =>
        c.enabled &&
        Boolean(c.apiKey) &&
        c.models.some((m) => m.capabilities.toolUse),
    ),
  )
  const standaloneReady = computed(() => standaloneConfigs.value.length > 0)
  /** 密钥存哪：stronghold（加密快照）/ memory（不持久化，浏览器调试用）。 */
  const keyStorageLabel = computed(() => {
    ensureAgentHost()
    return secretBackendLabel()
  })

  /** 只持久化非密钥字段；router 始终吃内存里的完整配置。 */
  function persist() {
    secureStorage.setJSON(CFG_KEY, sanitizeModelConfigs(configs.value))
    router.setConfigs(configs.value)
  }

  /** 从密钥库把 apiKey 补回内存（冷启动 / 切换账号后调用）。 */
  async function hydrateApiKeys(): Promise<void> {
    ensureAgentHost()
    const vault = getKeyVault()
    const hydrated = await vault.withApiKeys(configs.value)
    configs.value = hydrated.map((c, i) => {
      // 网关配置没有密钥；其余保持补水结果
      if (c.providerType === 'gateway') return { ...c, apiKey: '' }
      return { ...c, apiKey: hydrated[i].apiKey }
    })
    router.setConfigs(configs.value)
  }

  function setPreference(p: RoutePreference) {
    preference.value = p
    secureStorage.set(PREF_KEY, p)
  }

  /**
   * 保存一条配置。密钥写入 vault，配置主体写普通存储。
   * 返回结构问题清单（空数组表示已保存）：调用方应把问题展示给用户，而不是当成功。
   */
  async function upsertConfig(cfg: ModelConfig): Promise<ModelConfigProblem[]> {
    ensureAgentHost()
    const problems = validateModelConfig(cfg)
    if (problems.length) return problems

    if (cfg.providerType !== 'gateway' && cfg.apiKey) {
      await getKeyVault().setApiKey(cfg.id, cfg.apiKey)
    }
    const idx = configs.value.findIndex((c) => c.id === cfg.id)
    if (idx >= 0) configs.value[idx] = cfg
    else configs.value.push(cfg)
    persist()
    return []
  }

  async function removeConfig(id: string): Promise<void> {
    if (id === GATEWAY_CONFIG.id) return
    ensureAgentHost()
    await getKeyVault().removeApiKey(id)
    configs.value = configs.value.filter((c) => c.id !== id)
    persist()
  }

  /** 设置页展示：只给打码值。 */
  async function maskedKeys(): Promise<Record<string, string | null>> {
    ensureAgentHost()
    return getKeyVault().maskedApiKeys(configs.value.map((c) => c.id))
  }

  // 冷启动补水（异步，不阻塞首屏）
  void hydrateApiKeys().catch(() => {
    // 补水失败不抛给界面：此时等同"没有密钥"，保存时会重新要求填写
  })

  return {
    configs,
    preference,
    byokConfigs,
    hasByok,
    enabledCount,
    standaloneConfigs,
    standaloneReady,
    keyStorageLabel,
    router,
    setPreference,
    upsertConfig,
    removeConfig,
    hydrateApiKeys,
    maskedKeys,
    maskSecret,
  }
})
