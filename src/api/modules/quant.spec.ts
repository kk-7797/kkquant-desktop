/**
 * quant.ts 交易链路 API 契约测试：锁定前端调用的后端路径、HTTP 方法、
 * query params 与请求体透传，防止前端调错后端路由或丢参。
 * base 请求实例整体 mock，不加载真实 axios/store/拦截器。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}))

vi.mock('@/api/base', () => ({
  default: {
    get: mocks.get,
    post: mocks.post,
    put: mocks.put,
    delete: mocks.delete,
  },
}))

import {
  getStrategyList,
  getStrategy,
  addStrategy,
  updateStrategy,
  deleteStrategy,
  publishStrategy,
  syncLocalOrderReceipts,
  getBacktestList,
  submitBacktest,
  startInstance,
  stopInstance,
  pauseInstance,
  deleteInstance,
  getEvalTask,
  compileStrategy,
  selfCheckStrategy,
} from './quant'

beforeEach(() => {
  mocks.get.mockReset()
  mocks.post.mockReset()
  mocks.put.mockReset()
  mocks.delete.mockReset()
})

describe('策略管理契约', () => {
  it('getStrategyList 走 GET list 并透传分页/筛选 params', () => {
    getStrategyList({ pageNum: 2, pageSize: 20, status: 'PUBLISHED', name: '动量' })
    expect(mocks.get).toHaveBeenCalledTimes(1)
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/strategy/list')
    expect(mocks.get.mock.calls[0][1].params).toEqual({
      pageNum: 2,
      pageSize: 20,
      status: 'PUBLISHED',
      name: '动量',
    })
  })

  it('getStrategy 路径带策略 id', () => {
    getStrategy(42)
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/strategy/42')
  })

  it('addStrategy 发 POST 并透传策略体', () => {
    const body = { strategyName: '双均线', status: 'DRAFT' }
    addStrategy(body)
    expect(mocks.post).toHaveBeenCalledTimes(1)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/strategy')
    expect(mocks.post.mock.calls[0][1]).toEqual(body)
  })

  it('updateStrategy 发 PUT 并透传策略体', () => {
    const body = { strategyId: 7, strategyName: '改名' }
    updateStrategy(body)
    expect(mocks.put).toHaveBeenCalledTimes(1)
    expect(mocks.put.mock.calls[0][0]).toBe('/quant/strategy')
    expect(mocks.put.mock.calls[0][1]).toEqual(body)
  })

  it('deleteStrategy 路径带 id 且方法为 DELETE', () => {
    deleteStrategy(9)
    expect(mocks.delete).toHaveBeenCalledTimes(1)
    expect(mocks.delete.mock.calls[0][0]).toBe('/quant/strategy/9')
  })

  it('publishStrategy 走 PUT publish/{id}', () => {
    publishStrategy(11)
    expect(mocks.put.mock.calls[0][0]).toBe('/quant/strategy/publish/11')
  })
})

describe('单机成交回执补传契约', () => {
  it('syncLocalOrderReceipts 把条目数组整体作为 POST body', () => {
    const items = [{ entryId: 'e1', clientOrderId: 'c1', symbol: '600000', side: 'BUY', quantity: 100 }]
    syncLocalOrderReceipts(items)
    expect(mocks.post).toHaveBeenCalledTimes(1)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/order-receipt/sync')
    expect(mocks.post.mock.calls[0][1]).toEqual(items)
  })
})

describe('回测任务契约', () => {
  it('getBacktestList 透传分页/筛选 params', () => {
    getBacktestList({ pageNum: 1, pageSize: 10, strategyId: 3, status: 'DONE' })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/backtest/list')
    expect(mocks.get.mock.calls[0][1].params).toEqual({
      pageNum: 1,
      pageSize: 10,
      strategyId: 3,
      status: 'DONE',
    })
  })

  it('submitBacktest 发 POST 并透传回测请求体', () => {
    const body = { strategyId: 3, startDate: '2024-01-01', endDate: '2024-06-30', initialCapital: 500000 }
    submitBacktest(body)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/backtest/submit')
    expect(mocks.post.mock.calls[0][1]).toEqual(body)
  })
})

describe('实盘实例契约', () => {
  it('startInstance 发 POST 并透传启动参数（含券商绑定四项）', () => {
    const body = {
      strategyId: 5,
      accountId: 'dev-1',
      initialCapital: 1000000,
      broker: 'ths',
      accountNo: '888888',
      slot: '0',
      accountBindingId: 'b1',
    }
    startInstance(body)
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/instance/start')
    expect(mocks.post.mock.calls[0][1]).toEqual(body)
  })

  it('stopInstance / pauseInstance 走各自动作子路径', () => {
    stopInstance('inst-a')
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/instance/inst-a/stop')

    pauseInstance('inst-a')
    expect(mocks.post.mock.calls[1][0]).toBe('/quant/instance/inst-a/pause')
  })

  it('deleteInstance 路径带实例 id 且方法为 DELETE', () => {
    deleteInstance('inst-a')
    expect(mocks.delete.mock.calls[0][0]).toBe('/quant/instance/inst-a')
  })
})

describe('考核评分分支契约', () => {
  it('带 taskId 时走详情路径，不带时走分页列表', () => {
    getEvalTask({ pageNum: 1, pageSize: 10, taskId: 88 })
    expect(mocks.get.mock.calls[0][0]).toBe('/quant/eval/task/88')

    getEvalTask({ pageNum: 1, pageSize: 10 })
    expect(mocks.get.mock.calls[1][0]).toBe('/quant/eval/tasks')
    expect(mocks.get.mock.calls[1][1].params).toEqual({ pageNum: 1, pageSize: 10 })
  })
})

describe('DevStudio 编译/自检契约', () => {
  it('selfCheckStrategy 把源码包进 { source } POST', () => {
    selfCheckStrategy('class S: ...')
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/devstudio/self-check')
    expect(mocks.post.mock.calls[0][1]).toEqual({ source: 'class S: ...' })
  })

  it('compileStrategy 透传 source 与可选 className', () => {
    compileStrategy('class MyStrategy: ...', 'MyStrategy')
    expect(mocks.post.mock.calls[0][0]).toBe('/quant/devstudio/compile')
    expect(mocks.post.mock.calls[0][1]).toEqual({ source: 'class MyStrategy: ...', className: 'MyStrategy' })
  })

  it('compileStrategy 缺省 className 为 undefined', () => {
    compileStrategy('class X: ...')
    expect(mocks.post.mock.calls[0][1]).toEqual({ source: 'class X: ...', className: undefined })
  })
})
