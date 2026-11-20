// W5-1 内核适配层：工具注册表 / 供应商注册表 / 密钥保险库。
import { describe, it, expect, afterEach } from 'vitest'
import { toolRegistry, registerTool, ToolRegistry } from '../tools/registry'
import { TOOL_DEFS } from '../mcp/localTools'
import { dispatchBackendTool } from '../mcp/backendTools'
import {
  createProvider,
  registerProvider,
  unregisterProvider,
  listProviderTypes,
} from '../llm/providerRegistry'
import { OpenAICompatibleProvider } from '../llm/providers'
import {
  KeyVault,
  MemorySecretBackend,
  maskSecret,
  redactSecrets,
  sanitizeModelConfigs,
  validateModelConfig,
} from '../secure/keyVault'
import type { ModelConfig } from '../types'
import type { ChatProvider } from '../llm/providers'

const cfg = (over: Partial<ModelConfig> = {}): ModelConfig => ({
  id: 'cfg-1',
  vendor: 'custom',
  providerType: 'openai',
  label: '自建端点',
  apiKey: 'sk-test',
  baseUrl: 'https://example.com/v1',
  models: [
    {
      id: 'm1',
      label: 'm1',
      capabilities: { toolUse: true, minContextK: 8 },
      price: { inputPerM: 1, outputPerM: 1 },
      tier: 1,
    },
  ],
  priority: 5,
  enabled: true,
  ...over,
})

describe('工具注册表', () => {
  it('本地与网关共用同一份 schema，且每个工具都有执行器', () => {
    const issues = toolRegistry.validate()
    expect(issues).toEqual([])
    expect(toolRegistry.names().sort()).toEqual(TOOL_DEFS.map((d) => d.name).sort())
    // 同一工具的两种执行器都登记上了
    expect(toolRegistry.get('backtest.run')?.local).toBeTypeOf('function')
    expect(toolRegistry.get('backtest.run')?.backend).toBeTypeOf('function')
  })

  it('宿主可以运行时补一个工具，不改内核代码', async () => {
    const reg = new ToolRegistry()
    reg.register({
      def: { name: 'custom.echo', description: '回显', inputSchema: { type: 'object' } },
      local: async (args) => ({ echo: args.text }),
    })
    expect(reg.list().map((d) => d.name)).toEqual(['custom.echo'])
    await expect(reg.callLocal('custom.echo', { text: 'hi' }, { store: {}, userId: 'u' })).resolves.toEqual({
      echo: 'hi',
    })
    // 只有本地执行器时，网关通道必须明确报"不可用"，而不是静默返回 undefined
    await expect(reg.callBackend('custom.echo', {})).rejects.toThrow(/TOOL_NOT_AVAILABLE_BACKEND/)
  })

  it('schema 与执行器不一致时 validate 能报出来', () => {
    const reg = new ToolRegistry()
    reg.register({ def: { name: 'x.noexec', description: '', inputSchema: {} } })
    expect(reg.validate()).toEqual([{ tool: 'x.noexec', problem: 'missing-executor' }])
    expect(registerTool).toBeTypeOf('function')
  })

  it('网关工具未注入宿主依赖时抛 AGENT_CORE_NOT_CONFIGURED', async () => {
    await expect(dispatchBackendTool('market.list', {})).rejects.toThrow(/AGENT_CORE_NOT_CONFIGURED/)
  })
})

describe('供应商注册表（BYOK）', () => {
  afterEach(() => unregisterProvider('my-vendor'))

  it('换模型只改配置：同一段代码按 config 造出不同供应商', () => {
    const a = createProvider(cfg({ providerType: 'openai', baseUrl: 'https://a/v1' }), 'm1')
    const b = createProvider(cfg({ id: 'cfg-2', providerType: 'anthropic' }), 'm1')
    expect(a).toBeInstanceOf(OpenAICompatibleProvider)
    expect(b).not.toBeInstanceOf(OpenAICompatibleProvider)
  })

  it('未知 providerType 直接报错，不静默落回 OpenAI 兼容端点', () => {
    expect(() => createProvider(cfg({ providerType: 'unknown-vendor' as never }), 'm1')).toThrow(
      /UNKNOWN_PROVIDER_TYPE:unknown-vendor/
    )
  })

  it('新协议可由宿主注册工厂，内核不改', () => {
    const fake: ChatProvider = { chat: async () => ({ content: 'ok', toolCalls: [] }) }
    registerProvider('my-vendor', () => fake)
    expect(listProviderTypes()).toContain('my-vendor')
    expect(createProvider(cfg({ providerType: 'my-vendor' as never }), 'm1')).toBe(fake)
  })
})

describe('密钥保险库', () => {
  it('密钥单独存放；持久化配置里不出现 key', async () => {
    const backend = new MemorySecretBackend()
    const vault = new KeyVault(backend)
    await vault.setApiKey('cfg-1', 'sk-live-abcdef123456')
    const configs = sanitizeModelConfigs([cfg({ apiKey: 'sk-live-abcdef123456' })])
    expect(JSON.stringify(configs)).not.toContain('sk-live-abcdef123456')
    expect(configs[0].apiKey).toBe('')

    // 读回时再装回去，只发生在内存
    const hydrated = await vault.withApiKeys(configs)
    expect(hydrated[0].apiKey).toBe('sk-live-abcdef123456')
    expect(vault.backendName).toBe('memory')
    expect(vault.isPersistent()).toBe(false)
  })

  it('打码只露首尾，抹除能把密钥从日志里去掉', async () => {
    const vault = new KeyVault(new MemorySecretBackend())
    await vault.setApiKey('cfg-1', 'sk-live-abcdef123456')
    const masked = (await vault.maskedApiKeys(['cfg-1']))['cfg-1']
    expect(masked).toBe('sk-l****3456')
    expect(masked).not.toContain('abcdef')

    const log = 'request failed, key=sk-live-abcdef123456, url=/v1/chat'
    const safe = redactSecrets(log, ['sk-live-abcdef123456'])
    expect(safe).not.toContain('sk-live-abcdef123456')
    expect(safe).toContain('****')
  })

  it('空 key 拒绝写入；短 key 打码不泄露大半', async () => {
    const vault = new KeyVault(new MemorySecretBackend())
    await expect(vault.setApiKey('cfg-1', '   ')).rejects.toThrow('API_KEY_EMPTY')
    expect(maskSecret('abc')).toBe('****')
    expect(maskSecret('abcdefgh')).toBe('****')
    expect(maskSecret('sk-short12')).toBe('****rt12')
  })

  it('配置自检挡住"看着能跑"的 BYOK 配置', () => {
    expect(validateModelConfig(cfg())).toEqual([])
    const bad = validateModelConfig(cfg({ baseUrl: '', apiKey: '' }))
    expect(bad.map((b) => b.field).sort()).toEqual(['apiKey', 'baseUrl'])
    // 网关配置不要求 baseUrl / apiKey
    expect(validateModelConfig(cfg({ providerType: 'gateway', baseUrl: '', apiKey: '' }))).toEqual([])
  })
})
