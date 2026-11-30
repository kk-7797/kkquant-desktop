import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import SearchArea from '../SearchArea.vue'

const stubs = {
  'el-card': { template: '<div class="card-stub"><slot /></div>' },
  'el-form': { template: '<form class="form-stub"><slot /></form>' },
  'el-form-item': { template: '<div class="form-item-stub"><slot /></div>' },
  'el-button': { props: ['type', 'icon'], template: '<button class="btn-stub"><slot /></button>' },
}

function mountArea(props: Record<string, unknown> = {}, slots?: Record<string, string>) {
  return mount(SearchArea, { props: { model: {}, ...props }, global: { stubs }, slots })
}

describe('SearchArea 搜索区', () => {
  it('默认渲染搜索与重置按钮文案', () => {
    const wrapper = mountArea()
    const buttons = wrapper.findAll('button')
    expect(buttons[0].text()).toBe('搜索')
    expect(buttons[1].text()).toBe('重置')
    wrapper.unmount()
  })

  it('支持自定义按钮文案', () => {
    const wrapper = mountArea({ searchText: '查询', resetText: '清空' })
    const buttons = wrapper.findAll('button')
    expect(buttons[0].text()).toBe('查询')
    expect(buttons[1].text()).toBe('清空')
    wrapper.unmount()
  })

  it('点击搜索按钮触发 search 事件', async () => {
    const wrapper = mountArea()
    await wrapper.findAll('button')[0].trigger('click')
    expect(wrapper.emitted('search')).toHaveLength(1)
    expect(wrapper.emitted('reset')).toBeUndefined()
    wrapper.unmount()
  })

  it('点击重置按钮触发 reset 事件', async () => {
    const wrapper = mountArea()
    await wrapper.findAll('button')[1].trigger('click')
    expect(wrapper.emitted('reset')).toHaveLength(1)
    expect(wrapper.emitted('search')).toBeUndefined()
    wrapper.unmount()
  })

  it('默认插槽与 extra-actions 插槽内容透出', () => {
    const wrapper = mountArea({}, {
      default: '<input class="inline-field" />',
      'extra-actions': '<span class="extra">高级</span>',
    })
    expect(wrapper.find('.inline-field').exists()).toBe(true)
    expect(wrapper.find('.extra').text()).toBe('高级')
    wrapper.unmount()
  })
})
