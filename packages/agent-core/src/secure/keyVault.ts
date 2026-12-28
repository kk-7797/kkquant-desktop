/**
 * API Key 保险库（W5-1）。
 *
 * 规则（计划 DoD「密钥不落明文、不进日志」）：
 * 1. **内核不自己决定写哪**：`SecretBackend` 由宿主注入（桌面端是 Stronghold 加密快照；
 *    浏览器调试是内存，进程退出即失）。内核不提供 localStorage 兜底——一兜底就等于明文落盘。
 * 2. **持久化的配置里不出现 apiKey**：`sanitizeModelConfigs()` 负责剥掉，
 *    密钥单独走 `KeyVault`，两条通道分开。
 * 3. **不进日志**：`maskSecret()` 只给首尾各 4 位；`redactSecrets()` 把已知密钥
 *    在任意文本里替换成 `****`，写日志/上报错误前过一道。
 */
import type { ModelConfig } from '../types'

export interface SecretBackend {
  /** 后端名称，用于设置页自检展示（stronghold / memory / ...）。 */
  name: string
  /** 是否真正持久化。false 表示只在本进程内存中。 */
  persistent: boolean
  get(key: string): Promise<string | null>
  set(key: string, value: string): Promise<void>
  remove(key: string): Promise<void>
}

/** 非持久化后端：浏览器 / 测试环境默认用它，宁可每次重填也不明文落盘。 */
export class MemorySecretBackend implements SecretBackend {
  name = 'memory'
  persistent = false
  private map = new Map<string, string>()
  async get(key: string): Promise<string | null> {
    return this.map.get(key) ?? null
  }
  async set(key: string, value: string): Promise<void> {
    this.map.set(key, value)
  }
  async remove(key: string): Promise<void> {
    this.map.delete(key)
  }
}

const API_KEY_NS = 'agent:apiKey:'

export class KeyVault {
  private backend: SecretBackend

  constructor(backend: SecretBackend) {
    this.backend = backend
  }

  get backendName(): string {
    return this.backend.name
  }

  isPersistent(): boolean {
    return this.backend.persistent
  }

  async setApiKey(configId: string, apiKey: string): Promise<void> {
    const key = apiKey.trim()
    if (!key) throw new Error('API_KEY_EMPTY')
    await this.backend.set(API_KEY_NS + configId, key)
  }

  async getApiKey(configId: string): Promise<string | null> {
    return this.backend.get(API_KEY_NS + configId)
  }

  async hasApiKey(configId: string): Promise<boolean> {
    return (await this.getApiKey(configId)) != null
  }

  async removeApiKey(configId: string): Promise<void> {
    await this.backend.remove(API_KEY_NS + configId)
  }

  /** 给设置页用：只暴露打码后的形态，永远拿不到完整密钥。 */
  async maskedApiKeys(configIds: string[]): Promise<Record<string, string | null>> {
    const out: Record<string, string | null> = {}
    for (const id of configIds) {
      const v = await this.getApiKey(id)
      out[id] = v ? maskSecret(v) : null
    }
    return out
  }

  /** 把密钥装回配置对象（仅内存态使用，不要拿去持久化）。 */
  async withApiKeys(configs: ModelConfig[]): Promise<ModelConfig[]> {
    const out: ModelConfig[] = []
    for (const c of configs) {
      const key = c.providerType === 'gateway' ? null : await this.getApiKey(c.id)
      out.push({ ...c, apiKey: key ?? '' })
    }
    return out
  }
}

/** 首尾各留 4 位；长度不足 12 时只留尾 4 位，避免"打码"反而泄露大半。 */
export function maskSecret(secret: string): string {
  const s = secret.trim()
  if (!s) return ''
  if (s.length <= 8) return '****'
  if (s.length < 12) return `****${s.slice(-4)}`
  return `${s.slice(0, 4)}****${s.slice(-4)}`
}

/** 从任意文本中抹掉密钥（日志、错误信息、上报前调用）。 */
export function redactSecrets(text: string, secrets: (string | null | undefined)[]): string {
  let out = text
  for (const s of secrets) {
    if (!s || s.length < 8) continue
    out = out.split(s).join('****')
  }
  return out
}

/**
 * 持久化前的清洗：剥掉 apiKey。
 * 保留 `apiKey: ''` 字段而不是删键，避免下游 `config.apiKey` 读到 undefined。
 */
export function sanitizeModelConfigs(configs: ModelConfig[]): ModelConfig[] {
  return configs.map((c) => ({
    ...c,
    apiKey: '',
    models: c.models.map((m) => ({ ...m })),
  }))
}

export interface ModelConfigProblem {
  configId: string
  field: string
  problem: string
}

/**
 * 配置自检：把"看起来能跑、请求时才炸"的配置提前挡在保存入口。
 * 只校验结构，不打网络。
 */
export function validateModelConfig(config: ModelConfig): ModelConfigProblem[] {
  const issues: ModelConfigProblem[] = []
  const push = (field: string, problem: string) =>
    issues.push({ configId: config.id, field, problem })
  if (!config.id) push('id', 'empty')
  if (!config.label) push('label', 'empty')
  if (!config.models.length) push('models', 'empty')
  if (config.providerType !== 'gateway' && config.providerType !== 'scripted') {
    if (!config.baseUrl) push('baseUrl', 'required for BYOK provider')
    if (!config.apiKey) push('apiKey', 'required for BYOK provider')
  }
  for (const m of config.models) {
    if (!m.id) push('models[].id', 'empty')
    if (!m.capabilities) push('models[].capabilities', 'missing')
  }
  return issues
}
