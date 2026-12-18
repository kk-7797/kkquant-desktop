import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import TitleArea from '../TitleArea.vue'

const stubs = {
  'el-button': {
    props: ['loading', 'icon', 'circle', 'ariaLabel'],
    template: '<button class="refresh-stub" :aria-label="ariaLabel"><slot /></button>',
  },
}

describe('TitleArea 标题区', () => {
  it('渲染标题，description 缺省时不渲染描述段', () => {
    const wrapper = mount(TitleArea, { props: { title: '策略工作台' }, global: { stubs } })
    expect(wrapper.find('h2').text()).toBe('策略工作台')
    expect(wrapper.find('.title-area__desc').exists()).toBe(false)
    wrapper.unmount()
  })

  it('传入 description 时渲染描述段', () => {
    const wrapper = mount(TitleArea, {
      props: { title: '策略工作台', description: '管理你的策略与回测' },
      global: { stubs },
    })
    expect(wrapper.find('.title-area__desc').text()).toBe('管理你的策略与回测')
    wrapper.unmount()
  })

  it('传入 subtitle（兼容别名）时渲染描述段', () => {
    const wrapper = mount(TitleArea, {
      props: { title: '策略工作台', subtitle: '管理你的策略与回测' },
      global: { stubs },
    })
    expect(wrapper.find('.title-area__desc').text()).toBe('管理你的策略与回测')
    wrapper.unmount()
  })

  it('subtitle 与 description 同时传入时 subtitle 优先', () => {
    const wrapper = mount(TitleArea, {
      props: { title: '策略工作台', description: '主描述', subtitle: '别名描述' },
      global: { stubs },
    })
    expect(wrapper.find('.title-area__desc').text()).toBe('别名描述')
    wrapper.unmount()
  })

  it('showRefresh 关闭时不出现刷新按钮', () => {
    const wrapper = mount(TitleArea, { props: { title: '持仓' }, global: { stubs } })
    expect(wrapper.find('[aria-label="刷新页面数据"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('showRefresh 开启后点击刷新按钮触发 refresh 事件', async () => {
    const wrapper = mount(TitleArea, {
      props: { title: '持仓', showRefresh: true, loading: false },
      global: { stubs },
    })
    const btn = wrapper.find('[aria-label="刷新页面数据"]')
    expect(btn.exists()).toBe(true)
    await btn.trigger('click')
    expect(wrapper.emitted('refresh')).toHaveLength(1)
    wrapper.unmount()
  })

  it('actions 插槽内容透出到操作区', () => {
    const wrapper = mount(TitleArea, {
      props: { title: '持仓' },
      slots: { actions: '<span class="custom-action">自定义操作</span>' },
      global: { stubs },
    })
    expect(wrapper.find('.custom-action').text()).toBe('自定义操作')
    wrapper.unmount()
  })
})
