import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import StrategyDraftCard from '@/views/agent/components/StrategyDraftCard.vue'
import type { LocalDraft } from '@/api/modules/local'

const stubs = {
  'el-button': {
    props: ['disabled', 'loading', 'type', 'size'],
    template: '<button :disabled="disabled"><slot /></button>',
  },
  'el-alert': {
    props: ['title', 'type'],
    template: '<div class="alert">{{ title }}</div>',
  },
}

function draft(overrides: Partial<LocalDraft> = {}): LocalDraft {
  return {
    ok: true,
    intent: 'rsi_reversal',
    intent_label: 'RSI 反转',
    template: 'rsi_reversal',
    name: 'RSI 反转（oversold=25）',
    code: 'class RsiReversal(bt.Strategy):\n    params = dict(oversold=25)\n',
    explanation: '均值回归。原始想法：RSI 超卖 25 买入 600000',
    params: { oversold: 25 },
    sandbox: { passed: true, errors: [], warnings: [] },
    assumptions: [
      { key: 'market', label: '市场', value: 'A股', required: true, source: 'inferred', hint: 'A股 / 港股 / 美股' },
      { key: 'symbol', label: '标的代码', value: '600000', required: false, source: 'user', hint: '6 位代码' },
      { key: 'timeframe', label: 'K线周期', value: '日线', required: true, source: 'inferred', hint: '日线 / 60分钟' },
      { key: 'sample', label: '回测样本区间', value: '最近 250 个交易日', required: true, source: 'inferred', hint: '' },
      { key: 'capital', label: '初始资金', value: '100 万元', required: true, source: 'inferred', hint: '' },
      { key: 'fee', label: '手续费', value: '万三（0.03%）', required: true, source: 'inferred', hint: '' },
    ],
    missing: [],
    notes: ['草稿未包含止损逻辑：均线/RSI 模板只做反向信号离场'],
    backtest: { market: 'USHA', code: '600000', count: 250 },
    ...overrides,
  }
}

describe('StrategyDraftCard 草稿卡', () => {
  it('推断出来的假设要标出来，不能让用户以为是自己填的', () => {
    const wrapper = mount(StrategyDraftCard, { props: { draft: draft() }, global: { stubs } })
    expect(wrapper.text()).toContain('推断')
    expect(wrapper.text()).toContain('你填')
    wrapper.unmount()
  })

  it('缺必填假设时保存按钮不可点', () => {
    const wrapper = mount(StrategyDraftCard, {
      props: {
        draft: draft({
          assumptions: draft().assumptions.map((a) => (a.key === 'market' ? { ...a, value: '' } : a)),
          missing: ['market'],
        }),
      },
      global: { stubs },
    })
    const buttons = wrapper.findAll('button')
    const save = buttons[buttons.length - 1]
    expect(save.attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('还缺 1 项假设')
    wrapper.unmount()
  })

  it('标的留空不算缺：仍可保存，并提示自动选股', async () => {
    const wrapper = mount(StrategyDraftCard, {
      props: {
        draft: draft({
          assumptions: draft().assumptions.map((a) => (a.key === 'symbol' ? { ...a, value: '' } : a)),
          missing: [],
        }),
      },
      global: { stubs },
    })
    const buttons = wrapper.findAll('button')
    const save = buttons[buttons.length - 1]
    expect(save.attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).toContain('5 项必填')
    expect(wrapper.text()).toContain('自动')
    await save.trigger('click')
    const events = wrapper.emitted('save') as unknown[][]
    expect((events[0][0] as { assumptions: Record<string, string> }).assumptions.symbol).toBe('')
    wrapper.unmount()
  })

  it('沙箱没过时也不能保存，并显示失败原因', () => {
    const wrapper = mount(StrategyDraftCard, {
      props: { draft: draft({ sandbox: { passed: false, errors: ['禁止导入 os'], warnings: [] } }) },
      global: { stubs },
    })
    const buttons = wrapper.findAll('button')
    expect(buttons[buttons.length - 1].attributes('disabled')).toBeDefined()
    expect(wrapper.text()).toContain('禁止导入 os')
    wrapper.unmount()
  })

  it('补齐后保存会把假设原样交出去', async () => {
    const wrapper = mount(StrategyDraftCard, { props: { draft: draft() }, global: { stubs } })
    const buttons = wrapper.findAll('button')
    await buttons[buttons.length - 1].trigger('click')
    const events = wrapper.emitted('save') as unknown[][]
    expect(events).toHaveLength(1)
    expect((events[0][0] as { assumptions: Record<string, string> }).assumptions.symbol).toBe('600000')
    wrapper.unmount()
  })

  it('草稿没做的事要写出来（止损/做空这类）', () => {
    const wrapper = mount(StrategyDraftCard, { props: { draft: draft() }, global: { stubs } })
    expect(wrapper.text()).toContain('草稿未包含止损逻辑')
    wrapper.unmount()
  })
})
