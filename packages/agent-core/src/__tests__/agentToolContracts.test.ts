// generated 契约的类型/别名解析回归（计划 P1-5）。
// 真源是 config/agent-tools/*.json，本测试只校验「生成器跑出来的东西自洽」，
// 不做第二次契约校验（结构校验在 scripts/agent-tools/validate.py）。
import { describe, it, expect } from 'vitest'
import {
  AGENT_TOOL_CONTRACTS,
  AGENT_TOOL_NAMES,
  isWriteTool,
  resolveAgentToolName,
  toMcpToolDefs
} from '../mcp/generated/agentToolContracts.generated'

describe('generated agent tool contracts', () => {
  it('覆盖工具面全部 12 条，且无重名', () => {
    expect(AGENT_TOOL_CONTRACTS).toHaveLength(12)
    const names = AGENT_TOOL_CONTRACTS.map((c) => c.name)
    expect([...new Set(names)]).toHaveLength(names.length)
    expect(AGENT_TOOL_NAMES).toEqual(names)
  })

  it('每条都有非空 inputSchema.properties（空 schema 会让模型只能瞎猜参数）', () => {
    for (const c of AGENT_TOOL_CONTRACTS) {
      const props = (c.inputSchema as { properties?: Record<string, unknown> }).properties
      expect(props, `${c.name} 缺少 inputSchema.properties`).toBeTruthy()
      expect(Object.keys(props ?? {}).length, `${c.name} properties 为空`).toBeGreaterThan(0)
    }
  })

  it('别名都能解析回正式名，解析不到的名字返回 undefined', () => {
    expect(resolveAgentToolName('strategy.create_draft')).toBe('strategy.create')
    expect(resolveAgentToolName('quant_market_quote')).toBe('market.quote')
    expect(resolveAgentToolName('strategy.create')).toBe('strategy.create')
    expect(resolveAgentToolName('risk.check')).toBe('risk.precheck')
    expect(resolveAgentToolName('trade.place')).toBeUndefined()
  })

  it('写工具必须 idempotency=required，只读工具不该被当成写工具', () => {
    expect(isWriteTool('strategy.create')).toBe(true)
    expect(isWriteTool('backtest.submit')).toBe(true)
    expect(isWriteTool('market.quote')).toBe(false)
    expect(isWriteTool('trade.orderStatus')).toBe(false)
  })

  it('INPROC 只出现在 kk-quant-strategy（进程内直调不能跨服务）', () => {
    for (const c of AGENT_TOOL_CONTRACTS) {
      if (c.backend.method === 'INPROC') {
        expect(c.backend.service, `${c.name} 声明了 INPROC 但服务不是 strategy`).toBe('kk-quant-strategy')
      }
    }
  })

  it('toMcpToolDefs 输出的形状与 MCPClient 的 tools/list 兼容', () => {
    const defs = toMcpToolDefs()
    expect(defs).toHaveLength(12)
    for (const d of defs) {
      expect(typeof d.name).toBe('string')
      expect(typeof d.description).toBe('string')
      expect(typeof d.inputSchema).toBe('object')
    }
  })
})
