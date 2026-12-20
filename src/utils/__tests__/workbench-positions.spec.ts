import { describe, expect, it } from 'vitest'
import { runningRunsOf, paperPositionsOf, livePositionsOf } from '../workbench-positions'
import type { LocalRun } from '@/api/modules/local'

function run(overrides: Partial<LocalRun>): LocalRun {
  return {
    id: 'r',
    strategyId: 's',
    strategyName: 'M-Board60',
    mode: 'sim',
    channel: '',
    symbols: [],
    capital: 0,
    tickInterval: 60,
    status: 'running',
    phase: 'trading',
    nextOpenAt: '',
    lastError: '',
    tickCount: 0,
    lastTickAt: '',
    createdAt: '',
    stoppedAt: '',
    positions: {},
    ...overrides,
  } as LocalRun
}

describe('runningRunsOf 运行中记录过滤', () => {
  it('实盘只保留 live 在跑，模拟在跑的不混入', () => {
    const rows = [
      run({ id: 'l1', mode: 'live', status: 'running' }),
      run({ id: 'l2', mode: 'live', phase: 'waiting_open' }),
      run({ id: 's1', mode: 'sim', status: 'running' }),
      run({ id: 'x1', mode: 'live', status: 'stopped' }),
    ]
    expect(runningRunsOf(rows, true).map((r) => r.id)).toEqual(['l1', 'l2'])
  })

  it('模拟只保留 sim 在跑，live 不混入', () => {
    const rows = [
      run({ id: 's1', mode: 'sim', status: 'running' }),
      run({ id: 's2', mode: 'sim', phase: 'waiting_open' }),
      run({ id: 'l1', mode: 'live', status: 'running' }),
      run({ id: 'x1', mode: 'sim', status: 'error' }),
    ]
    expect(runningRunsOf(rows, false).map((r) => r.id)).toEqual(['s1', 's2'])
  })
})

describe('paperPositionsOf 模拟台账持仓映射', () => {
  it('映射数量与成本，非有限成本回退 null', () => {
    const rows = paperPositionsOf({
      '600519': { qty: 100, avg_cost: 1700 },
      '600000': { qty: 50, avg_cost: '—' },
    })
    // 纯数字字符串键按数值序遍历：600000 先于 600519（与原 Object.entries 口径一致）
    expect(rows).toEqual([
      { symbol: '600000', qty: 50, avgCost: null },
      { symbol: '600519', qty: 100, avgCost: 1700 },
    ])
  })

  it('空或空对象返回空数组', () => {
    expect(paperPositionsOf(null)).toEqual([])
    expect(paperPositionsOf(undefined)).toEqual([])
    expect(paperPositionsOf({})).toEqual([])
  })
})

describe('livePositionsOf 券商持仓多键名兼容', () => {
  it('按候选键取标的/数量/成本，缺成本回退 null', () => {
    const rows = livePositionsOf([
      { code: '600519', quantity: 40, avg_cost: 1742 },
      { secCode: '600000', volume: 20, costPrice: 9.5 },
    ])
    expect(rows).toEqual([
      { symbol: '600519', qty: 40, avgCost: 1742 },
      { symbol: '600000', qty: 20, avgCost: 9.5 },
    ])
  })

  it('过滤缺数量且无标的代码的空行', () => {
    const rows = livePositionsOf([{ qty: 0 }, { symbol: '', qty: 0 }])
    expect(rows).toEqual([])
  })

  it('空入参返回空数组', () => {
    expect(livePositionsOf([])).toEqual([])
  })
})
