import { beforeEach, describe, expect, it, vi } from 'vitest'

const mocks = vi.hoisted(() => ({
  getStrategyList: vi.fn(),
  getInstanceList: vi.fn(),
  getBacktestList: vi.fn(),
  listReports: vi.fn()
}))

vi.mock('@/api/modules/quant', () => ({
  getStrategyList: mocks.getStrategyList,
  getInstanceList: mocks.getInstanceList,
  getBacktestList: mocks.getBacktestList
}))
vi.mock('@/api/modules/quant-report', () => ({
  listReports: mocks.listReports
}))

import { entitiesToCommands, loadEntityCommands } from './useEntityCommands'

const page = (records: unknown[]) => ({ data: { records } })

beforeEach(() => {
  vi.clearAllMocks()
})

describe('loadEntityCommands 实体源归一化', () => {
  it('四类实体归一化为命令项并带实体深链路径', async () => {
    mocks.getStrategyList.mockResolvedValue(page([
      { strategyId: 11, strategyName: '动量60', strategyCode: 'MB60', status: 'ENABLED' }
    ]))
    mocks.getInstanceList.mockResolvedValue(page([
      { instanceId: 22, strategyName: '动量60', status: 'RUNNING', strategyId: 11 }
    ]))
    mocks.getBacktestList.mockResolvedValue(page([
      { taskId: 33, strategyVersion: 'v2', status: 'DONE', strategyId: 11 }
    ]))
    mocks.listReports.mockResolvedValue(page([
      { reportId: 44, title: '晨会纪要', status: 'PUBLISHED', relatedTickers: '600000' }
    ]))

    const cmds = await loadEntityCommands()
    const byCategory = Object.fromEntries(cmds.map((c) => [c.category, c]))
    expect(byCategory['策略']?.path).toBe('/quant/strategy?strategyId=11')
    expect(byCategory['策略']?.title).toBe('动量60')
    expect(byCategory['策略']?.keywords).toBe('MB60')
    expect(byCategory['实例']?.path).toBe('/quant/instance?instanceId=22')
    expect(byCategory['实例']?.title).toBe('动量60')
    expect(byCategory['回测']?.path).toBe('/quant/backtest?taskId=33')
    expect(byCategory['回测']?.title).toContain('回测 #33')
    expect(byCategory['回测']?.title).toContain('v2')
    expect(byCategory['研报']?.path).toBe('/quant/report/detail/44')
    expect(byCategory['研报']?.title).toBe('晨会纪要')
    expect(byCategory['研报']?.keywords).toBe('600000')
  })

  it('单个源失败被隔离，其余源命令照常返回', async () => {
    mocks.getStrategyList.mockRejectedValue(new Error('offline'))
    mocks.getInstanceList.mockResolvedValue(page([
      { instanceId: 22, strategyName: '动量60', status: 'RUNNING' }
    ]))
    mocks.getBacktestList.mockResolvedValue(page([]))
    mocks.listReports.mockResolvedValue(page([]))

    const cmds = await loadEntityCommands()
    expect(cmds).toHaveLength(1)
    expect(cmds[0].category).toBe('实例')
  })

  it('全部源失败时返回空数组，不抛错', async () => {
    mocks.getStrategyList.mockRejectedValue(new Error('x'))
    mocks.getInstanceList.mockRejectedValue(new Error('x'))
    mocks.getBacktestList.mockRejectedValue(new Error('x'))
    mocks.listReports.mockRejectedValue(new Error('x'))

    await expect(loadEntityCommands()).resolves.toEqual([])
  })

  it('非法响应结构（null / 非对象）不产出命令', async () => {
    mocks.getStrategyList.mockResolvedValue(null)
    mocks.getInstanceList.mockResolvedValue({ data: null })
    mocks.getBacktestList.mockResolvedValue({ data: { data: null } })
    mocks.listReports.mockResolvedValue({ data: { total: 0 } })

    await expect(loadEntityCommands()).resolves.toEqual([])
  })

  it('实体 id 重复时按命令 id 去重', () => {
    const cmds = entitiesToCommands([
      { id: '11', title: '动量60', category: '策略', path: '/quant/strategy' },
      { id: '11', title: '动量60', category: '策略', path: '/quant/strategy' }
    ])
    expect(cmds).toHaveLength(1)
  })

  it('字段缺失时回退占位文案，不补 0', async () => {
    mocks.getStrategyList.mockResolvedValue(page([{ strategyId: 11 }]))
    mocks.getInstanceList.mockResolvedValue(page([{ instanceId: 22 }]))
    mocks.getBacktestList.mockResolvedValue(page([{ taskId: 33 }]))
    mocks.listReports.mockResolvedValue(page([{ reportId: 44 }]))

    const cmds = await loadEntityCommands()
    const titles = cmds.map((c) => c.title)
    expect(titles).toContain('未命名策略')
    expect(titles).toContain('22')
    expect(titles).toContain('未命名研报')
    expect(cmds.some((c) => c.title.startsWith('回测 #'))).toBe(true)
  })
})
