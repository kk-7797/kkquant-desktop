import { describe, it, expect } from 'vitest'
import { dispatchTool, TOOL_DEFS } from '../mcp/localTools'
import { MemoryStore } from '../mcp/store'

function ctx() {
  return { store: new MemoryStore(), userId: 'u' }
}

describe('localTools 已注册工具', () => {
  it('TOOL_DEFS 覆盖行情与交易工具', () => {
    const names = TOOL_DEFS.map((t) => t.name)
    expect(names).toContain('market.a_share_quote')
    expect(names).toContain('trade.place_order')
    expect(names).toContain('trade.get_orders')
    expect(names).toContain('trade.cancel_order')
  })

  it('indicator.list 返回指标清单', async () => {
    const r = (await dispatchTool('indicator.list', {}, ctx())) as any[]
    expect(Array.isArray(r)).toBe(true)
    expect(r.length).toBe(5)
  })

  it('risk.list_events 返回风控事件', async () => {
    const r = (await dispatchTool('risk.list_events', {}, ctx())) as any[]
    expect(r.length).toBe(2)
    expect(r[0].level).toBeDefined()
  })

  it('deploy.get_positions 返回持仓快照', async () => {
    const r = (await dispatchTool('deploy.get_positions', {}, ctx())) as any[]
    expect(r.length).toBe(1)
    expect(r[0].symbol).toBe('BTC/USDT')
  })

  it('market.list 返回在架策略', async () => {
    const r = (await dispatchTool('market.list', { sort: 'sharpe' }, ctx())) as any[]
    expect(r.length).toBe(3)
  })

  it('market.a_share_quote 按代码返回行情', async () => {
    const r = (await dispatchTool('market.a_share_quote', { thscodes: '600000.SH,000001.SZ' }, ctx())) as any[]
    expect(r.length).toBe(2)
    expect(r[0].price).toBeTypeOf('number')
    expect(r[0].changePct).toBeTypeOf('number')
  })
})

describe('localTools 交易生命周期', () => {
  it('下单 -> 查询 -> 撤单 状态正确流转', async () => {
    const c = ctx()
    const placed = (await dispatchTool(
      'trade.place_order',
      { symbol: '600000.SH', side: 'BUY', qty: 100 },
      c
    )) as any
    expect(placed.id).toBeTruthy()
    expect(placed.status).toBe('NEW')

    const list = (await dispatchTool('trade.get_orders', {}, c)) as any[]
    expect(list.find((o) => o.id === placed.id)).toBeTruthy()

    const canceled = (await dispatchTool('trade.cancel_order', { id: placed.id }, c)) as any
    expect(canceled.status).toBe('CANCELED')

    const after = (await dispatchTool('trade.get_orders', { status: 'NEW' }, c)) as any[]
    expect(after.find((o) => o.id === placed.id)).toBeFalsy()
  })

  it('撤单不存在的订单抛出 ORDER_NOT_FOUND', async () => {
    await expect(dispatchTool('trade.cancel_order', { id: 'nope' }, ctx())).rejects.toThrow(
      /ORDER_NOT_FOUND/
    )
  })
})

describe('localTools 未知工具', () => {
  it('抛出 UNKNOWN_TOOL', async () => {
    await expect(dispatchTool('nope', {}, ctx())).rejects.toThrow(/UNKNOWN_TOOL/)
  })
})
