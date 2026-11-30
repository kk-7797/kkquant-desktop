import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import TermBubble from '../TermBubble.vue'

const stubs = {
  'el-tooltip': { template: '<span class="tooltip-stub"><slot /></span>' },
}

function mountBubble(props: Record<string, unknown> = {}, slots?: Record<string, string>) {
  return mount(TermBubble, { props, global: { stubs }, slots })
}

describe('TermBubble 术语气泡', () => {
  it('按 term 从词表取展示名与解释，渲染问号标记', () => {
    const wrapper = mountBubble({ term: 'sharpe' })
    expect(wrapper.text()).toContain('夏普比率')
    const sup = wrapper.find('sup')
    expect(sup.exists()).toBe(true)
    expect(sup.attributes('aria-label')).toBe('术语解释：夏普比率')
    wrapper.unmount()
  })

  it('自定义 label 与 definition 优先于词表', () => {
    const wrapper = mountBubble({ term: 'sharpe', label: '回撤', definition: '净值回落幅度' })
    expect(wrapper.text()).toContain('回撤')
    expect(wrapper.text()).not.toContain('夏普比率')
    expect(wrapper.find('sup').exists()).toBe(true)
    wrapper.unmount()
  })

  it('词表查不到且未给解释时不渲染问号标记', () => {
    const wrapper = mountBubble({ term: 'not-exist', label: '生词' })
    expect(wrapper.text()).toContain('生词')
    expect(wrapper.find('sup').exists()).toBe(false)
    wrapper.unmount()
  })

  it('默认插槽内容覆盖展示文本', () => {
    const wrapper = mountBubble({ term: 'sharpe' }, { default: '<em>插槽术语</em>' })
    expect(wrapper.find('em').text()).toBe('插槽术语')
    expect(wrapper.text()).not.toContain('夏普比率')
    wrapper.unmount()
  })
})
