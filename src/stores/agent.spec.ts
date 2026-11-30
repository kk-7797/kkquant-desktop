import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAgentModelStore, GATEWAY_CONFIG } from './agent'
import type { ModelConfig } from '@kk/agent-core'

function byok(over: Partial<ModelConfig> = {}): ModelConfig {
  return {
    id: 'byok-calc-1',
    vendor: 'custom',
    providerType: 'custom',
    label: '兼容模型',
    apiKey: 'sk-calc-key-0001',
    baseUrl: 'https://api.example.com/v1',
    models: [
      {
        id: 'm1', label: 'm1',
        capabilities: { toolUse: true, minContextK: 64 },
        price: { inputPerM: 0, outputPerM: 0 }, tier: 3,
      },
    ],
    priority: 8, enabled: true, ...over,
  }
}

describe('agent-model store 计算属性', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('默认含网关与演示脚本；BYOK 列表排除网关，初始无带密钥 BYOK', () => {
    const store = useAgentModelStore()
    expect(store.configs.some((c) => c.id === GATEWAY_CONFIG.id)).toBe(true)
    expect(store.byokConfigs.some((c) => c.id === GATEWAY_CONFIG.id)).toBe(false)
    expect(store.enabledCount).toBe(2)
    expect(store.hasByok).toBe(false)
  })

  it('单机可用列表不含网关；演示脚本免密钥计入，standaloneReady 为 true', () => {
    const store = useAgentModelStore()
    expect(store.standaloneConfigs.some((c) => c.id === GATEWAY_CONFIG.id)).toBe(false)
    expect(store.standaloneReady).toBe(true)
  })

  it('保存带密钥 BYOK 后 hasByok 为 true', async () => {
    const store = useAgentModelStore()
    const problems = await store.upsertConfig(byok())
    expect(problems).toEqual([])
    expect(store.hasByok).toBe(true)
    expect(store.byokConfigs.some((c) => c.id === 'byok-calc-1')).toBe(true)
  })

  it('网关配置受删除守卫保护', async () => {
    const store = useAgentModelStore()
    await store.removeConfig(GATEWAY_CONFIG.id)
    expect(store.configs.some((c) => c.id === GATEWAY_CONFIG.id)).toBe(true)
  })
})

describe('agent-model store 路由偏好', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('默认偏好 balanced，setPreference 持久化', () => {
    const store = useAgentModelStore()
    expect(store.preference).toBe('balanced')
    store.setPreference('quality')
    expect(store.preference).toBe('quality')
  })

  it('重新实例化后从持久化恢复偏好', () => {
    const first = useAgentModelStore()
    first.setPreference('cost')
    setActivePinia(createPinia())
    const second = useAgentModelStore()
    expect(second.preference).toBe('cost')
  })
})
