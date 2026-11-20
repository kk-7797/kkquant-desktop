// W5-1 宿主侧验收：模型配置持久化不落明文 key，密钥只走 KeyVault。
// 这里跑在 jsdom 下（非 Tauri），KeyVault 后端是内存实现——正好验证"不持久化也不写 localStorage"。

import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useAgentModelStore } from '@/stores/agent'
import { getKeyVault, secretBackendLabel } from '@/agent/host'
import { secureStorage } from '@/utils/storage'
import type { ModelConfig } from '@kk/agent-core'

const CFG_KEY = 'agent_model_configs'

function byok(over: Partial<ModelConfig> = {}): ModelConfig {
  return {
    id: 'byok-test-1',
    vendor: 'custom',
    providerType: 'custom',
    label: '我的 OpenAI 兼容',
    apiKey: 'sk-test-abcdefghijkl',
    baseUrl: 'https://api.example.com/v1',
    models: [
      {
        id: 'gpt-test',
        label: 'gpt-test',
        capabilities: { toolUse: true, minContextK: 64 },
        price: { inputPerM: 0, outputPerM: 0 },
        tier: 3,
      },
    ],
    priority: 8,
    enabled: true,
    ...over,
  }
}

describe('Agent 模型配置密钥分流（W5-1）', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
    const vault = getKeyVault()
    void vault.removeApiKey('byok-test-1')
    void vault.removeApiKey('byok-bad-1')
  })

  it('保存 BYOK 后：密钥进 vault，localStorage 里的配置不含明文 key', async () => {
    const models = useAgentModelStore()
    const problems = await models.upsertConfig(byok())
    expect(problems).toEqual([])

    expect(models.hasByok).toBe(true)
    expect(await getKeyVault().getApiKey('byok-test-1')).toBe('sk-test-abcdefghijkl')

    const raw = localStorage.getItem('kk_' + CFG_KEY) ?? ''
    expect(raw).toContain('byok-test-1')
    expect(raw).not.toContain('sk-test-abcdefghijkl')
    expect(raw).not.toContain('sk-test')
  })

  it('结构不合格的配置不保存、也不写 vault', async () => {
    const models = useAgentModelStore()
    const problems = await models.upsertConfig(byok({ id: 'byok-bad-1', baseUrl: '', apiKey: '' }))
    expect(problems.map((p) => p.field).sort()).toEqual(['apiKey', 'baseUrl'])
    expect(models.configs.some((c) => c.id === 'byok-bad-1')).toBe(false)
    expect(await getKeyVault().hasApiKey('byok-bad-1')).toBe(false)
  })

  it('冷启动补水：配置内存里能拿回 key，但落盘仍是干净的', async () => {
    const models = useAgentModelStore()
    await models.upsertConfig(byok())
    // 模拟重启：清掉内存里的 key，再从 vault 补水
    models.configs = models.configs.map((c) => ({ ...c, apiKey: '' }))
    expect(models.hasByok).toBe(false)

    await models.hydrateApiKeys()
    const restored = models.configs.find((c) => c.id === 'byok-test-1')
    expect(restored?.apiKey).toBe('sk-test-abcdefghijkl')
    expect(models.hasByok).toBe(true)
    expect(localStorage.getItem('kk_' + CFG_KEY) ?? '').not.toContain('sk-test-abcdefghijkl')
  })

  it('删除配置同时清掉 vault 里的 key', async () => {
    const models = useAgentModelStore()
    await models.upsertConfig(byok())
    await models.removeConfig('byok-test-1')
    expect(await getKeyVault().hasApiKey('byok-test-1')).toBe(false)
    expect(models.configs.some((c) => c.id === 'byok-test-1')).toBe(false)
  })

  it('打码展示不返回完整密钥', async () => {
    const models = useAgentModelStore()
    await models.upsertConfig(byok())
    const masked = await models.maskedKeys()
    expect(masked['byok-test-1']).toBe('sk-t****ijkl')
    expect(masked['kk-gateway']).toBeNull()
  })

  it('非 Tauri 环境的密钥后端明确标成不持久化', () => {
    expect(secretBackendLabel()).toContain('memory')
    expect(secureStorage.getJSON(CFG_KEY)).toBeNull()
  })
})
