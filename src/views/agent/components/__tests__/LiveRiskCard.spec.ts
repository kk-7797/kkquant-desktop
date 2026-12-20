import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import LiveRiskCard from '../LiveRiskCard.vue'
import type { RiskOverviewView } from '@/utils/personal-workbench'

function view(): RiskOverviewView {
  return {
    sourceLabel: 'live',
    metrics: [
      { label: '最大单只占比', value: '32.1%', tone: 'ok', hint: '按券商持仓市值计算' },
      { label: '今日盈亏', value: '+1,234.50', tone: 'up', hint: '覆盖有现价的持仓' },
    ],
    note: '券商只读快照',
  }
}

describe('LiveRiskCard 实盘持仓风险只读展示', () => {
  it('有券商快照时渲染指标、方向色与备注', () => {
    const wrapper = mount(LiveRiskCard, {
      props: { view: view(), emptyText: '券商未返回实盘持仓' },
    })
    expect(wrapper.text()).toContain('实盘持仓风险')
    expect(wrapper.text()).toContain('仅券商快照口径')
    expect(wrapper.findAll('.wb-metric-label').map((el) => el.text())).toEqual(['最大单只占比', '今日盈亏'])
    expect(wrapper.find('.wb-metric-value.tone-up').text()).toBe('+1,234.50')
    expect(wrapper.text()).toContain('券商只读快照')
    wrapper.unmount()
  })

  it('无快照时展示不可用占位，不渲染指标与备注', () => {
    const wrapper = mount(LiveRiskCard, {
      props: { view: null, emptyText: '券商未返回实盘持仓，风险指标不可用' },
    })
    expect(wrapper.text()).toContain('券商未返回实盘持仓，风险指标不可用')
    expect(wrapper.findAll('.wb-metric')).toHaveLength(0)
    expect(wrapper.find('.wb-note').exists()).toBe(false)
    wrapper.unmount()
  })
})
