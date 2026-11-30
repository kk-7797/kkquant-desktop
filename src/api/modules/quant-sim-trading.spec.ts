/**
 * quant-sim-trading.ts 模拟交易 API 契约测试：锁定路径、方法、params/body 透传，
 * 重点守护 queryPositions 不传 instanceId 时不带 params 的分支。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: { get: mocks.get, post: mocks.post },
}))

import {
  createInstance,
  startInstance,
  pauseInstance,
  resumeInstance,
  stopInstance,
  listInstances,
  getInstanceDetail,
  queryTradeRecords,
  queryPositions,
  queryPerformance,
  queryPerformanceSummary,
  querySignalLogs,
  queryRuntimeLogs,
  diagnoseChannel,
} from './quant-sim-trading'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
})

describe('模拟实例生命周期', () => {
  it('createInstance 发 POST 并透传创建参数（含滑点模式）', () => {
    const body = { strategyId: 3, initialCapital: 1000000, slippageMode: 'fixed', slippageValue: 0.001 }
    createInstance(body)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/sim-trading/instance')
    expect(mocks.post.mock.calls[0][1]).toEqual(body)
  })

  it('start/pause/resume/stop 各自动作子路径', () => {
    startInstance('sim-1')
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/sim-trading/instance/sim-1/start')
    pauseInstance('sim-1')
    expect(mocks.post.mock.calls[1][0]).toBe('/quant/sim-trading/instance/sim-1/pause')
    resumeInstance('sim-1')
    expect(mocks.post.mock.calls[2][0]).toBe('/quant/sim-trading/instance/sim-1/resume')
    stopInstance('sim-1')
    expect(mocks.post.mock.calls[3][0]).toBe('/quant/sim-trading/instance/sim-1/stop')
  })

  it('listInstances 透传分页/筛选 params，getInstanceDetail 路径带 id', () => {
    listInstances({ strategyId: 3, status: 'RUNNING', pageNum: 1, pageSize: 10 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/sim-trading/instance')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ strategyId: 3, status: 'RUNNING', pageNum: 1, pageSize: 10 })

    getInstanceDetail('sim-1')
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/sim-trading/instance/sim-1')
  })
})

describe('成交/持仓/绩效查询', () => {
  it('queryTradeRecords 透传全部筛选 params', () => {
    queryTradeRecords({ instanceId: 'sim-1', symbol: '600000', startTime: '2024-01-01', endTime: '2024-06-30', pageNum: 1, pageSize: 20 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/sim-trading/trade-record')
    expect(mocks.get.mock.calls[0][1].params).toMatchObject({ instanceId: 'sim-1', symbol: '600000' })
  })

  it('queryPositions 传 instanceId 时带 params，不传时 params 为 undefined', () => {
    queryPositions('sim-1')
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/sim-trading/position')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ instanceId: 'sim-1' })

    queryPositions()
    expect(mocks.get.mock.calls[1][1].params).toBeUndefined()
  })

  it('queryPerformance 路径带 strategyId 并透传时间区间，summary 走子路径', () => {
    queryPerformance(3, { startTime: '2024-01-01', endTime: '2024-06-30' })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/sim-trading/performance/3')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ startTime: '2024-01-01', endTime: '2024-06-30' })

    queryPerformanceSummary(3)
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/sim-trading/performance/3/summary')
  })
})

describe('日志与诊断', () => {
  it('querySignalLogs 路径带 instanceId 并透传方向/标的/分页', () => {
    querySignalLogs('sim-1', { direction: 'BUY', symbol: '600000', pageNum: 1, pageSize: 20 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/sim-trading/signal-log/sim-1')
    expect(mocks.get.mock.calls[0][1].params).toMatchObject({ direction: 'BUY', symbol: '600000' })
  })

  it('queryRuntimeLogs 合并持久化与内存日志路径，diagnoseChannel 走诊断子路径', () => {
    queryRuntimeLogs('sim-1', { level: 'ERROR', limit: 50 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/sim-trading/instance/sim-1/runtime-logs')
    expect(mocks.get.mock.calls[0][1].params).toEqual({ level: 'ERROR', limit: 50 })

    diagnoseChannel('sim-1')
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/sim-trading/instance/sim-1/diagnose')
  })
})
