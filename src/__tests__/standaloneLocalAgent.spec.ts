/**
 * 单机模式「本机智能体」（A 路线 + BYOK，2026-11-16 拍板；P3 扩展只读工具集）。
 *
 * 要钉住的三件事：
 * 1. 工具只在本地（原 4 个 + P3 扩展的 8 个只读工具，共 12 个），云端工具名一律"不存在"（不是悄悄打网关）；
 * 2. 每个工具都真的落到 `@/api/modules/local`（本机引擎），参数缺省值固定；
 * 3. 模型选择：单机只认 BYOK，网关配置必须被排除——否则"零出网"就破了。
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'

const diagnoseLocalRuntime = vi.fn(async () => '引擎 OK')
const listLocalStrategies = vi.fn(async () => ({ count: 2, items: [{ id: 'a' }, { id: 'b' }] }))
const generateLocalStrategy = vi.fn(async () => ({ ok: true, strategy: 'draft-1' }))
const runLocalBacktest = vi.fn(async () => ({ metrics: { sharpe: 1.23 } }))
const getLocalHealth = vi.fn(async () => ({ healthy: true }))
const getLocalTraderPosition = vi.fn(async () => ({ cash: 10000 }))
const getLocalRiskOverview = vi.fn(async () => ({ level: 'LOW' }))
const getLocalPaperSummaryTyped = vi.fn(async () => ({ equity: 10000 }))
const aiPredict = vi.fn(async () => ({ signal: 'BUY', prob: 0.7 }))
const listLocalAdvice = vi.fn(async () => ({ items: [] }))
const listLocalStrategyTemplates = vi.fn(async () => ({ templates: [] }))
const getLocalTrust = vi.fn(async () => ({ level: 2 }))

vi.mock('@/api/modules/local', () => ({
  diagnoseLocalRuntime: (...a: unknown[]) => (diagnoseLocalRuntime as any)(...a),
  listLocalStrategies: (...a: unknown[]) => (listLocalStrategies as any)(...a),
  generateLocalStrategy: (...a: unknown[]) => (generateLocalStrategy as any)(...a),
  runLocalBacktest: (...a: unknown[]) => (runLocalBacktest as any)(...a),
  getLocalHealth: (...a: unknown[]) => (getLocalHealth as any)(...a),
  getLocalTraderPosition: (...a: unknown[]) => (getLocalTraderPosition as any)(...a),
  getLocalRiskOverview: (...a: unknown[]) => (getLocalRiskOverview as any)(...a),
  getLocalPaperSummaryTyped: (...a: unknown[]) => (getLocalPaperSummaryTyped as any)(...a),
  aiPredict: (...a: unknown[]) => (aiPredict as any)(...a),
  listLocalAdvice: (...a: unknown[]) => (listLocalAdvice as any)(...a),
  listLocalStrategyTemplates: (...a: unknown[]) => (listLocalStrategyTemplates as any)(...a),
  getLocalTrust: (...a: unknown[]) => (getLocalTrust as any)(...a),
}))

beforeEach(() => {
  ;[
    diagnoseLocalRuntime, listLocalStrategies, generateLocalStrategy, runLocalBacktest,
    getLocalHealth, getLocalTraderPosition, getLocalRiskOverview, getLocalPaperSummaryTyped,
    aiPredict, listLocalAdvice, listLocalStrategyTemplates, getLocalTrust,
  ].forEach((f) => f.mockClear())
})

describe('单机本机智能体的工具集', () => {
  it('只有 12 个本机只读工具，名字都带 local./本机语义', async () => {
    const { LOCAL_AGENT_TOOLS, localAgentMcp } = await import('@/agent/localAgent')
    const tools = await localAgentMcp.listTools()
    expect(tools.map((t) => t.name).sort()).toEqual(
      [
        'advice.list_local', 'ai.predict_local', 'backtest.run_local', 'local.diagnose',
        'market.health', 'paper.summary_local', 'position.local', 'risk.overview',
        'strategy.draft_local', 'strategy.list_local', 'strategy.templates_local', 'trust.status_local',
      ].sort(),
    )
    expect(LOCAL_AGENT_TOOLS.every((t) => t.inputSchema && typeof t.description === 'string')).toBe(true)
  })

  it('云端工具名被拒，且报错里列出本机可用工具', async () => {
    const { localAgentMcp } = await import('@/agent/localAgent')
    await expect(
      localAgentMcp.callTool({ tool: 'strategy.get_history', arguments: {} }),
    ).rejects.toThrow('单机模式没有工具 strategy.get_history')
    expect(runLocalBacktest).not.toHaveBeenCalled()
    expect(listLocalStrategies).not.toHaveBeenCalled()
  })

  it('误调 strategy.create_version 时，报错给出可执行替代工具', async () => {
    // 实测模型会凭记忆调云端 create_version 并连试 6 轮；错误里必须直接告诉它改用谁。
    const { localAgentMcp } = await import('@/agent/localAgent')
    await expect(
      localAgentMcp.callTool({ tool: 'strategy.create_version', arguments: { code: '...' } }),
    ).rejects.toThrow(/改用 strategy\.draft_local/)
    await expect(
      localAgentMcp.callTool({ tool: 'backtest.run', arguments: {} }),
    ).rejects.toThrow(/改用 backtest\.run_local/)
  })

  it('local.diagnose 打本机诊断', async () => {
    const { localAgentMcp } = await import('@/agent/localAgent')
    const r = await localAgentMcp.callTool({ tool: 'local.diagnose', arguments: {} })
    expect(diagnoseLocalRuntime).toHaveBeenCalledTimes(1)
    expect(r).toEqual({ result: { summary: '引擎 OK' } })
  })

  it('strategy.list_local 透传 status 过滤', async () => {
    const { localAgentMcp } = await import('@/agent/localAgent')
    await localAgentMcp.callTool({ tool: 'strategy.list_local', arguments: { status: 'draft' } })
    expect(listLocalStrategies).toHaveBeenCalledWith({ status: 'draft' })
  })

  it('backtest.run_local 补默认 500 根', async () => {
    const { localAgentMcp } = await import('@/agent/localAgent')
    await localAgentMcp.callTool({
      tool: 'backtest.run_local',
      arguments: { code: '600519.SH', strategy: 'sma_cross' },
    })
    expect(runLocalBacktest).toHaveBeenCalledWith(
      expect.objectContaining({ code: '600519.SH', strategy: 'sma_cross', count: 500 }),
    )
  })

  it('strategy.draft_local 把参数交给本机生成', async () => {
    const { localAgentMcp } = await import('@/agent/localAgent')
    await localAgentMcp.callTool({
      tool: 'strategy.draft_local',
      arguments: { name: '均线金叉', template: 'sma_cross', params: { fast: 5, slow: 20 } },
    })
    expect(generateLocalStrategy).toHaveBeenCalledWith(
      expect.objectContaining({ name: '均线金叉', template: 'sma_cross', params: { fast: 5, slow: 20 } }),
    )
  })

  it('P3 扩展的只读工具都落到本机接口，且不下单/不联网', async () => {
    const { localAgentMcp } = await import('@/agent/localAgent')
    await localAgentMcp.callTool({ tool: 'market.health', arguments: {} })
    await localAgentMcp.callTool({ tool: 'position.local', arguments: {} })
    await localAgentMcp.callTool({ tool: 'risk.overview', arguments: {} })
    await localAgentMcp.callTool({ tool: 'paper.summary_local', arguments: {} })
    await localAgentMcp.callTool({ tool: 'ai.predict_local', arguments: { symbol: '600519' } })
    await localAgentMcp.callTool({ tool: 'strategy.templates_local', arguments: {} })
    await localAgentMcp.callTool({ tool: 'trust.status_local', arguments: {} })
    expect(getLocalHealth).toHaveBeenCalledTimes(1)
    expect(getLocalTraderPosition).toHaveBeenCalledTimes(1)
    expect(getLocalRiskOverview).toHaveBeenCalledTimes(1)
    expect(getLocalPaperSummaryTyped).toHaveBeenCalledTimes(1)
    // aiPredict 需要 code 而非 symbol
    expect(aiPredict).toHaveBeenCalledWith({ code: '600519' })
    expect(listLocalStrategyTemplates).toHaveBeenCalledTimes(1)
    expect(getLocalTrust).toHaveBeenCalledTimes(1)
  })

  it('工具名下划线别名（LongCat 规范化）也能命中本机工具', async () => {
    const { localAgentMcp } = await import('@/agent/localAgent')
    await localAgentMcp.callTool({ tool: 'local_diagnose', arguments: {} })
    expect(diagnoseLocalRuntime).toHaveBeenCalledTimes(1)
  })
})
