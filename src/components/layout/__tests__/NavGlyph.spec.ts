import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import NavGlyph from '../NavGlyph.vue'

function mountGlyph(name: string) {
  return mount(NavGlyph, { props: { name } })
}

describe('NavGlyph 线性图标', () => {
  it('svg 统一 24×24  viewBox 并继承 currentColor', () => {
    const wrapper = mountGlyph('workbench')
    const svg = wrapper.find('svg')
    expect(svg.attributes('viewBox')).toBe('0 0 24 24')
    expect(svg.attributes('stroke')).toBe('currentColor')
    wrapper.unmount()
  })

  it('workbench 渲染四宫格 rect', () => {
    const wrapper = mountGlyph('workbench')
    expect(wrapper.findAll('rect')).toHaveLength(4)
    expect(wrapper.findAll('path')).toHaveLength(0)
    wrapper.unmount()
  })

  it('strategy 渲染一个面板 rect 与两条路径', () => {
    const wrapper = mountGlyph('strategy')
    expect(wrapper.findAll('rect')).toHaveLength(1)
    expect(wrapper.findAll('path')).toHaveLength(2)
    wrapper.unmount()
  })

  it('trading 渲染折线与基线两条路径', () => {
    const wrapper = mountGlyph('trading')
    expect(wrapper.findAll('path')).toHaveLength(2)
    expect(wrapper.findAll('rect')).toHaveLength(0)
    wrapper.unmount()
  })

  it('ledger 渲染时钟圆与指针路径', () => {
    const wrapper = mountGlyph('ledger')
    expect(wrapper.findAll('circle')).toHaveLength(1)
    expect(wrapper.findAll('path')).toHaveLength(1)
    wrapper.unmount()
  })

  it('setting 与 account 共用齿轮图形', () => {
    for (const name of ['setting', 'account']) {
      const wrapper = mountGlyph(name)
      expect(wrapper.findAll('circle')).toHaveLength(1)
      expect(wrapper.findAll('path')).toHaveLength(1)
      wrapper.unmount()
    }
  })

  it('未知名称回退为默认圆', () => {
    const wrapper = mountGlyph('not-exist')
    expect(wrapper.findAll('circle')).toHaveLength(1)
    expect(wrapper.findAll('rect')).toHaveLength(0)
    expect(wrapper.findAll('path')).toHaveLength(0)
    wrapper.unmount()
  })
})
