import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import StrategyExplainCard from '@/views/agent/components/StrategyExplainCard.vue'
import type { LocalBacktestExplanation } from '@/api/modules/local'

function explanation(overrides: Partial<LocalBacktestExplanation> = {}): LocalBacktestExplanation {
  return {
    strategy_id: 'strat-1',
    backtest_id: 'bt-1',
    generated_at: '2026-11-10T10:00:00',
    has_report: true,
    metrics: [
      { key: 'return_pct', text: '总收益 0.25%（初始资金 1000000，期末 1002450）', refs: ['report.return_pct'] },
      { key: 'max_drawdown_pct', text: '期间最大回撤 18.68%', refs: ['report.max_drawdown_pct'] }
    ],
    sample: [{ key: 'bars', text: 'K 线 250 根（实际用于计算 250 根）', refs: ['run.count'] }],
    overfitting: [
      { key: 'few_trades', label: '成交笔数', verdict: 'ok', detail: '成交 27 笔，达到 20 笔的参考线', refs: [] },
      { key: 'out_of_sample', label: '样本外', verdict: 'unknown', detail: '没有样本外数据，无法判断', refs: [] }
    ],
    failure_conditions: [{ key: 'drawdown_break', text: '滚动最大回撤超过本次 18.68%', refs: [] }],
    limits: ['没有做样本外验证'],
    verification: { total: 6, verified: 6, unverified: [], passed: true },
    ...overrides
  }
}

describe('StrategyExplainCard 回测解释', () => {
  it('显示数字核对结果，并列出每个数字的来源路径', () => {
    const wrapper = mount(StrategyExplainCard, { props: { explanation: explanation() } })
    expect(wrapper.text()).toContain('数字核对 6/6')
    expect(wrapper.text()).toContain('report.return_pct')
    wrapper.unmount()
  })

  it('数字对不上报告时必须红着脸说出来，而不是照样展示', () => {
    const wrapper = mount(StrategyExplainCard, {
      props: {
        explanation: explanation({
          verification: { total: 7, verified: 5, unverified: ['3.3', '12.5'], passed: false }
        })
      }
    })
    expect(wrapper.text()).toContain('数字核对 5/7')
    expect(wrapper.text()).toContain('3.3')
    expect(wrapper.text()).toContain('12.5')
    wrapper.unmount()
  })

  it('判不了的项要写成"判不了"，不能伪装成通过', () => {
    const wrapper = mount(StrategyExplainCard, { props: { explanation: explanation() } })
    expect(wrapper.text()).toContain('判不了')
    expect(wrapper.text()).toContain('通过')
    wrapper.unmount()
  })

  it('没跑出报告时说清楚，并保留"没做的事"清单', () => {
    const wrapper = mount(StrategyExplainCard, {
      props: { explanation: explanation({ has_report: false, metrics: [], sample: [] }) }
    })
    expect(wrapper.text()).toContain('没有可解释的回测结果')
    expect(wrapper.text()).toContain('没有做样本外验证')
    wrapper.unmount()
  })

  it('失效条件原样呈现', () => {
    const wrapper = mount(StrategyExplainCard, { props: { explanation: explanation() } })
    expect(wrapper.text()).toContain('滚动最大回撤超过本次 18.68%')
    wrapper.unmount()
  })

  it('断网用的样例行情要标出来，不能让人当成真实历史', () => {
    const wrapper = mount(StrategyExplainCard, {
      props: { explanation: explanation({ market_source: 'offline_sample' }) }
    })
    expect(wrapper.text()).toContain('内置样例行情')
    wrapper.unmount()
  })
})
