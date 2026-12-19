import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

const routeState = vi.hoisted(() => ({ meta: {} as Record<string, unknown> }))

vi.mock('vue-router', () => ({ useRoute: () => routeState }))

import ModuleWorkspace from '../ModuleWorkspace.vue'

const stubs = {
  TitleArea: {
    name: 'TitleArea',
    props: ['title', 'subtitle', 'description'],
    template: '<div class="title-area-stub" :data-title="title" :data-subtitle="subtitle" />',
  },
  'el-card': { template: '<div class="card-stub"><slot /></div>' },
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
  'el-alert': { template: '<div class="alert-stub"><slot /></div>' },
}

function mountWorkspace(props: Record<string, unknown> = {}) {
  return mount(ModuleWorkspace, { props: props as never, global: { stubs } })
}

describe('ModuleWorkspace 模块建设占位页', () => {
  beforeEach(() => {
    routeState.meta = { title: '路由标题' }
  })

  it('title prop 优先于 route.meta.title', () => {
    const wrapper = mountWorkspace({ title: '显式标题' })
    const head = wrapper.findComponent({ name: 'TitleArea' })
    expect(head.props('title')).toBe('显式标题')
    expect(wrapper.find('.ws-title').text()).toBe('显式标题')
    wrapper.unmount()
  })

  it('未传 title 时回退 route.meta.title', () => {
    const wrapper = mountWorkspace()
    expect(wrapper.findComponent({ name: 'TitleArea' }).props('title')).toBe('路由标题')
    expect(wrapper.find('.ws-title').text()).toBe('路由标题')
    wrapper.unmount()
  })

  it('title 与路由 meta 均缺失时回退默认「功能模块」', () => {
    routeState.meta = {}
    const wrapper = mountWorkspace()
    expect(wrapper.find('.ws-title').text()).toBe('功能模块')
    wrapper.unmount()
  })

  it('subtitle 透传到 TitleArea；默认描述文案展示，无 features 列表', () => {
    const wrapper = mountWorkspace({ subtitle: '模块建设中' })
    expect(wrapper.findComponent({ name: 'TitleArea' }).props('subtitle')).toBe('模块建设中')
    expect(wrapper.find('.ws-desc').text()).toContain('尚未在桌面端开放')
    expect(wrapper.find('.ws-features').exists()).toBe(false)
    wrapper.unmount()
  })

  it('自定义 description 与 features 列表透传渲染', () => {
    const wrapper = mountWorkspace({
      description: '本模块用于演示占位。',
      features: ['策略回测', '信号推送'],
    })
    expect(wrapper.find('.ws-desc').text()).toBe('本模块用于演示占位。')
    expect(wrapper.findAll('.ws-features li')).toHaveLength(2)
    expect(wrapper.find('.ws-features').text()).toContain('策略回测')
    expect(wrapper.find('.ws-features').text()).toContain('信号推送')
    wrapper.unmount()
  })
})
