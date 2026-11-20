/**
 * 证据链渲染规则（W3-2）。核心一条：**没有来源与时间的数字不上屏**。
 * 反过来，缺什么必须明说缺什么，不能悄悄省略。
 */
import { describe, expect, it } from 'vitest'
import { evidenceView } from '@/utils/evidence'

describe('evidenceView', () => {
  it('行情：价格 + 报价时间才成行，来源标为行情快照', () => {
    const view = evidenceView({
      quote: { price: 1700, time: '2026-11-09T09:30:00' },
    })
    expect(view.rows).toHaveLength(1)
    expect(view.rows[0]).toMatchObject({
      label: '行情快照',
      value: '1700',
      source: '行情快照',
      time: '2026-11-09 09:30',
    })
    expect(view.hidden).toHaveLength(0)
  })

  it('行情只有价格没有时间：数字不渲染，并说明缺时间', () => {
    const view = evidenceView({ quote: { price: 1700 } })
    expect(view.rows).toHaveLength(0)
    expect(view.hidden[0].reason).toContain('时间')
  })

  it('回测缺产出方或时间口径：不渲染数字', () => {
    const view = evidenceView({ backtest: { samples: 240, return: 12.4 } })
    expect(view.rows).toHaveLength(0)
    expect(view.hidden[0]).toMatchObject({ label: '回测样本' })
    expect(view.hidden[0].reason).toContain('来源')
  })

  it('回测：策略 + 样本区间齐备时展示样本与收益', () => {
    const view = evidenceView({
      backtest: { strategy: 'sma_cross', period: '2024-01~2025-06', samples: 240, return: 12.4 },
    })
    expect(view.rows[0].value).toBe('240 个样本 · +12.40%')
    expect(view.rows[0].source).toBe('sma_cross')
    expect(view.rows[0].time).toBe('2024-01~2025-06')
  })

  it('模拟信号：策略与信号时间齐备才展示', () => {
    const ok = evidenceView({ signal: { strategy_id: 'st-1', bar_time: '2026-11-09T14:55', action: 'buy' } })
    expect(ok.rows[0]).toMatchObject({ label: '模拟信号', value: 'buy', source: 'st-1' })
    const bad = evidenceView({ signal: { strategy_id: 'st-1', action: 'buy' } })
    expect(bad.rows).toHaveLength(0)
  })

  it('顶层裸数字一律不渲染（没有可核对的来源与时间）', () => {
    const view = evidenceView({ backtest_return: 12.4, sample: 250 })
    expect(view.rows).toHaveLength(0)
    expect(view.hidden).toHaveLength(2)
    expect(view.hidden.map((h) => h.label)).toEqual(['回测收益', '样本数'])
  })

  it('未识别的对象自带 source + time 时才展示数字', () => {
    const view = evidenceView({
      valuation: { pe: 12.3, source: 'FQGate', as_of: '2026-11-09T15:00' },
    })
    expect(view.rows[0]).toMatchObject({ label: 'valuation', value: 'pe 12.30', source: 'FQGate' })
  })

  it('字符串类证据不需要来源也能展示（它本身就是来源信息）', () => {
    const view = evidenceView({ revised_from: 'adv-001' })
    expect(view.rows[0]).toMatchObject({ label: '改量来源', value: 'adv-001' })
    expect(view.hidden).toHaveLength(0)
  })

  it('完全没有证据链时给出明确说明', () => {
    const view = evidenceView({})
    expect(view.rows).toHaveLength(0)
    expect(view.emptyNote).toContain('未附证据链')
  })
})
