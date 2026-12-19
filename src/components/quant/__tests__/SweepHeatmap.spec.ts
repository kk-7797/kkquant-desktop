/**
 * 参数网格热力图：2 个参数时按网格原值顺序铺成表格，颜色仅表示当前指标在网格内的相对强弱，
 * 不排序、不标最优；缺格与跑不出的格保持 —。
 */
import { flushPromises, mount } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { describe, expect, it } from 'vitest'
import SweepHeatmap from '@/components/quant/SweepHeatmap.vue'

const cells = [
  { params: { fast: 5, slow: 20 }, status: 'ok', return_pct: 8.1, max_drawdown_pct: 3.2, sharpe_ratio: 1.2 },
  { params: { fast: 5, slow: 30 }, status: 'ok', return_pct: 1.2, max_drawdown_pct: 4.1, sharpe_ratio: 0.4 },
  { params: { fast: 10, slow: 20 }, status: 'error', reason: '引擎耗时超限' },
  { params: { fast: 10, slow: 30 }, status: 'ok', return_pct: -2.5, max_drawdown_pct: 6.2, sharpe_ratio: -0.2 },
]

function mountHeatmap(overrides: Record<string, unknown> = {}) {
  return mount(SweepHeatmap, {
    props: {
      cells,
      grid: { fast: [5, 10], slow: [20, 30] },
      ...overrides,
    },
    global: { plugins: [ElementPlus] },
  })
}

describe('SweepHeatmap 参数网格热力图', () => {
  it('两个参数时按网格原值顺序渲染 4 格，展示收益并保留缺失格的 —', async () => {
    const w = mountHeatmap()
    await flushPromises()

    expect(w.text()).toContain('fast × slow')
    expect(w.findAll('th.heat-axis')).toHaveLength(4)
    const cellWrappers = w.findAll('td.heat-cell')
    expect(cellWrappers).toHaveLength(4)
    expect(cellWrappers[0].text()).toBe('8.10%')
    expect(cellWrappers[1].text()).toBe('—')
    expect(cellWrappers[1].classes()).toContain('is-muted')
    expect(cellWrappers[1].attributes('title')).toContain('引擎耗时超限')
    expect(cellWrappers[2].text()).toBe('1.20%')
    expect(cellWrappers[3].text()).toBe('-2.50%')
    // 颜色只表示相对强弱：最高/最低有不同层级，但不出现“最优”标记
    expect(cellWrappers[0].attributes('data-level')).not.toBe(cellWrappers[3].attributes('data-level'))
    expect(w.find('.best').exists()).toBe(false)
  })

  it('切换夏普与最大回撤指标后按对应字段显示并同步颜色方向', async () => {
    const w = mountHeatmap()
    await flushPromises()
    const radios = w.findAll('.el-radio-button input')
    expect(radios).toHaveLength(3)

    await radios[1].setValue(true)
    await flushPromises()
    const sh = w.findAll('td.heat-cell')
    expect(sh[0].text()).toBe('1.20')
    expect(sh[2].text()).toBe('0.40')
    expect(sh[3].text()).toBe('-0.20')
    expect(sh[0].attributes('data-tone')).toBe('pos')
    expect(sh[3].attributes('data-tone')).toBe('neg')

    await radios[2].setValue(true)
    await flushPromises()
    const dd = w.findAll('td.heat-cell')
    expect(dd[0].text()).toBe('3.20%')
    expect(dd[3].text()).toBe('6.20%')
    expect(dd[0].attributes('data-tone')).toBe('neg')
    expect(dd[3].attributes('data-tone')).toBe('neg')
    expect(Number(dd[3].attributes('data-level'))).toBeGreaterThan(
      Number(dd[0].attributes('data-level')),
    )
  })

  it('参数不是恰好 2 个时显式提示不画热力图', async () => {
    const w = mountHeatmap({
      grid: { fast: [5, 10], slow: [20, 30], pos: [1, 2] },
      cells: [{ params: { fast: 5, slow: 20, pos: 1 }, status: 'ok', return_pct: 1 }],
    })
    await flushPromises()
    expect(w.text()).toContain('热力图需要恰好 2 个网格参数（当前 3 个）')
    expect(w.findAll('td.heat-cell')).toHaveLength(0)
  })

  it('网格缺格时对应位置保留 — 且不伪造颜色', async () => {
    const w = mountHeatmap({
      grid: { fast: [5, 10], slow: [20, 30] },
      cells: [{ params: { fast: 5, slow: 20 }, status: 'ok', return_pct: 8.1 }],
    })
    await flushPromises()
    const c = w.findAll('td.heat-cell')
    expect(c).toHaveLength(4)
    expect(c[0].text()).toBe('8.10%')
    expect(c[1].text()).toBe('—')
    expect(c[1].classes()).toContain('is-muted')
  })
})