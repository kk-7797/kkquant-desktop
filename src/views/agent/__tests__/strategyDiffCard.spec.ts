import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import StrategyDiffCard from '@/views/agent/components/StrategyDiffCard.vue'
import type { LocalVersionDiff } from '@/api/modules/local'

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

function diff(overrides: Partial<LocalVersionDiff> = {}): LocalVersionDiff {
  return {
    strategy_id: 'strat-1',
    from_version: 1,
    to_version: 2,
    params: [
      { key: 'oversold', label: '超卖阈值', old: 25, new: 30, changed: true, group: 'params', restorable: true },
      { key: 'period', label: '周期', old: 14, new: 14, changed: false, group: 'params', restorable: true },
      { key: 'symbol', label: '标的代码', old: '600000', new: '600000', changed: false, group: 'assumptions', restorable: true },
    ],
    code_changed: true,
    code_lines: [
      { kind: ' ', text: 'class RsiReversal(bt.Strategy):' },
      { kind: '-', text: '    params = dict(oversold=25)' },
      { kind: '+', text: '    params = dict(oversold=30)' },
    ],
    code_truncated: false,
    restorable: true,
    restorable_reason: '',
    changed_count: 1,
    ...overrides,
  }
}

describe('StrategyDiffCard 版本对照', () => {
  it('逐项列出旧值新值，选中后回滚只提交选中的 key', async () => {
    const wrapper = mount(StrategyDiffCard, { props: { diff: diff() }, global: { stubs } })
    expect(wrapper.text()).toContain('超卖阈值')
    expect(wrapper.text()).toContain('25')
    expect(wrapper.text()).toContain('30')

    const checkbox = wrapper.find('input[type="checkbox"]')
    await checkbox.setValue(true)
    const buttons = wrapper.findAll('button')
    await buttons[0].trigger('click')
    const events = wrapper.emitted('rollback') as unknown[][]
    expect(events).toHaveLength(1)
    expect(events[0][0]).toEqual(['oversold'])
    wrapper.unmount()
  })

    it('没选任何项时"回滚选中项"不可点', () => {
    const wrapper = mount(StrategyDiffCard, { props: { diff: diff() }, global: { stubs } })
    const buttons = wrapper.findAll('button')
    expect(buttons[0].attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('没有模板来源时不给逐项回滚，只留整版回滚并说明原因', () => {
    const wrapper = mount(StrategyDiffCard, {
      props: {
        diff: diff({
          restorable: false,
          restorable_reason: '该策略没有可用的模板来源，逐项回滚会让参数与代码不一致；请整版回滚。',
        }),
      },
      global: { stubs },
    })
    expect(wrapper.text()).toContain('模板来源')
    expect(wrapper.find('input[type="checkbox"]').exists()).toBe(false)
    const buttons = wrapper.findAll('button')
    expect(buttons[0].attributes('disabled')).toBeDefined()
    wrapper.unmount()
  })

  it('整版回滚是独立动作，按钮始终可用', async () => {
    const wrapper = mount(StrategyDiffCard, { props: { diff: diff({ changed_count: 0 }) }, global: { stubs } })
    const buttons = wrapper.findAll('button')
    await buttons[buttons.length - 1].trigger('click')
    expect(wrapper.emitted('rollback-all')).toHaveLength(1)
    wrapper.unmount()
  })

  it('代码差异用 +/- 标记，能看出只改了数字', () => {
    const wrapper = mount(StrategyDiffCard, { props: { diff: diff() }, global: { stubs } })
    expect(wrapper.text()).toContain('-    params = dict(oversold=25)')
    expect(wrapper.text()).toContain('+    params = dict(oversold=30)')
    wrapper.unmount()
  })
})
