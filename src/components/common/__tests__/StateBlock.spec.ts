import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import StateBlock from '../StateBlock.vue'

const stubs = {
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
  'el-button': {
    props: ['size', 'type'],
    template: '<button class="action-stub"><slot /></button>',
  },
}

function mountBlock(props: Record<string, unknown> = {}, slots?: Record<string, string>) {
  return mount(StateBlock, { props: props as never, global: { stubs }, slots })
}

describe('StateBlock 状态块', () => {
  it('渲染标题；description 缺省时不渲染描述段', () => {
    const wrapper = mountBlock({ title: '暂无持仓' })
    expect(wrapper.find('.state-block__title').text()).toBe('暂无持仓')
    expect(wrapper.find('.state-block__desc').exists()).toBe(false)
    wrapper.unmount()
  })

  it('传入 description 时渲染描述段', () => {
    const wrapper = mountBlock({ title: '行情暂不可用', description: '数据源降级 · fuyao 未配置 Key' })
    expect(wrapper.find('.state-block__desc').text()).toContain('fuyao')
    wrapper.unmount()
  })

  it('actionText 缺省且无插槽时不渲染操作区', () => {
    const wrapper = mountBlock({ title: '空态' })
    expect(wrapper.find('.state-block__action').exists()).toBe(false)
    wrapper.unmount()
  })

  it('传入 actionText 渲染按钮，点击触发 action 事件', async () => {
    const wrapper = mountBlock({ title: '降级', actionText: '查看数据源配置' })
    const btn = wrapper.find('.action-stub')
    expect(btn.exists()).toBe(true)
    expect(btn.text()).toBe('查看数据源配置')
    await btn.trigger('click')
    expect(wrapper.emitted('action')).toHaveLength(1)
    wrapper.unmount()
  })

  it('默认插槽内容覆盖默认按钮', () => {
    const wrapper = mountBlock({ title: '空态' }, { default: '<a class="custom-link">去新增</a>' })
    expect(wrapper.find('.action-stub').exists()).toBe(false)
    expect(wrapper.find('.custom-link').text()).toBe('去新增')
    wrapper.unmount()
  })

  it('size 映射到对应尺寸 class', () => {
    const small = mountBlock({ title: '小', size: 'small' })
    expect(small.classes()).toContain('state-block--small')
    small.unmount()

    const large = mountBlock({ title: '大', size: 'large' })
    expect(large.classes()).toContain('state-block--large')
    large.unmount()

    const def = mountBlock({ title: '中' })
    expect(def.classes()).toContain('state-block--default')
    def.unmount()
  })
})
