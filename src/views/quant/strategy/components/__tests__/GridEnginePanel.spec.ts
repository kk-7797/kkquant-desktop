/**
 * 策略详情「网格引擎」页签：保存配置 → 生成/查询单元格 → 写入 GRID_START 命令。
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus, { ElMessageBox } from 'element-plus'

const api = vi.hoisted(() => ({
  saveGridConfig: vi.fn(),
  listGridConfigs: vi.fn(),
  generateGridCells: vi.fn(),
  listGridCells: vi.fn(),
  startGrid: vi.fn(),
}))
vi.mock('@/api/modules/quant-grid', () => api)

import GridEnginePanel from '../GridEnginePanel.vue'

function page(strategyId = 7) {
  return mount(GridEnginePanel, {
    props: { strategyId },
    global: { plugins: [ElementPlus] },
  })
}

beforeEach(() => {
  vi.clearAllMocks()
  api.saveGridConfig.mockResolvedValue({ data: { data: { id: 12, strategyId: 7, status: 'INIT' } } })
  api.listGridConfigs.mockResolvedValue({ data: { data: [] } })
  api.generateGridCells.mockResolvedValue({
    data: {
      data: [
        { id: 1, cellIndex: 0, symbol: 'SH600519', buyPrice: 1, sellPrice: 1.1, orderStatus: 'PENDING' },
        { id: 2, cellIndex: 1, symbol: 'SH600519', buyPrice: 1.1, sellPrice: 1.2, orderStatus: 'PENDING' },
      ],
    },
  })
  api.listGridCells.mockResolvedValue({
    data: { data: [{ id: 2, cellIndex: 1, symbol: 'SH600519', buyPrice: 1.1, sellPrice: 1.2, orderStatus: 'RESTING' }] },
  })
  api.startGrid.mockResolvedValue({
    data: {
      data: {
        configId: 12,
        commandId: 99,
        command: 'GRID_START',
        status: 'PENDING',
        message: '启动命令已写入，Python Worker 将领取执行',
      },
    },
  })
  vi.spyOn(ElMessageBox, 'confirm').mockResolvedValue('confirm' as never)
})

describe('GridEnginePanel', () => {
  it('保存配置后按 configId 生成单元格并渲染', async () => {
    const w = page()
    await flushPromises()

    await w.find('input[aria-label="网格标的"]').setValue('SH600519')
    await w.findAll('button').find((b) => b.text() === '保存配置')!.trigger('click')
    await flushPromises()

    expect(api.saveGridConfig).toHaveBeenCalledWith(
      7,
      expect.objectContaining({
        symbol: 'SH600519',
        market: 'A_SHARE',
        mode: 'ARITHMETIC',
        lowerPrice: 1,
        upperPrice: 2,
        gridCount: 10,
      }),
    )
    expect(w.text()).toContain('当前配置 #12')

    await w.find('input[aria-label="前收价"]').setValue('1.5')
    await w.findAll('button').find((b) => b.text() === '生成单元格')!.trigger('click')
    await flushPromises()

    expect(api.generateGridCells).toHaveBeenCalledWith(7, { configId: 12, prevClose: 1.5 })
    expect(w.text()).toContain('SH600519')
    expect(w.text()).toContain('PENDING')
    w.unmount()
  })

  it('A 股生成单元格前要求填写前收价', async () => {
    const w = page()
    await flushPromises()
    await w.find('input[aria-label="网格标的"]').setValue('SH600519')
    await w.findAll('button').find((b) => b.text() === '保存配置')!.trigger('click')
    await flushPromises()
    await w.findAll('button').find((b) => b.text() === '生成单元格')!.trigger('click')
    await flushPromises()

    expect(api.generateGridCells).not.toHaveBeenCalled()
    expect(w.text()).toContain('必须填写有效前收价')
    w.unmount()
  })

  it('启动网格二次确认后写入 GRID_START 并展示 commandId', async () => {
    const w = page()
    await flushPromises()
    await w.find('input[aria-label="网格标的"]').setValue('SH600519')
    await w.findAll('button').find((b) => b.text() === '保存配置')!.trigger('click')
    await flushPromises()

    await w.findAll('button').find((b) => b.text() === '启动网格')!.trigger('click')
    await flushPromises()

    expect(ElMessageBox.confirm).toHaveBeenCalled()
    expect(api.startGrid).toHaveBeenCalledWith(12)
    expect(w.text()).toContain('commandId=99')
    expect(w.text()).toContain('PENDING')
    w.unmount()
  })

  it('进入页签自动加载历史配置并回显字段', async () => {
    api.listGridConfigs.mockResolvedValue({
      data: {
        data: [
          {
            id: 15,
            strategyId: 7,
            symbol: 'SZ000858',
            market: 'A_SHARE',
            mode: 'GEOMETRIC',
            lowerPrice: 100,
            upperPrice: 160,
            gridCount: 6,
            totalCapital: 50000,
            status: 'INIT',
          },
        ],
      },
    })
    const w = page()
    await flushPromises()

    expect(api.listGridConfigs).toHaveBeenCalledWith(7)
    expect(w.text()).toContain('当前配置 #15')
    const symbol = w.find('input[aria-label="网格标的"]').element as HTMLInputElement
    expect(symbol.value).toBe('SZ000858')
    expect(w.text()).toContain('历史配置')
    w.unmount()
  })

  it('查询单元格按标的拉取分页', async () => {
    const w = page()
    await flushPromises()
    await w.find('input[aria-label="网格标的"]').setValue('SH600519')
    await w.findAll('button').find((b) => b.text() === '查询单元格')!.trigger('click')
    await flushPromises()

    expect(api.listGridCells).toHaveBeenCalledWith(7, { symbol: 'SH600519', page: 1, size: 100 })
    expect(w.text()).toContain('RESTING')
    w.unmount()
  })
})