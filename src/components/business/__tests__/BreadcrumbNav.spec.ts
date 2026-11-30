import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'

const routerPush = vi.hoisted(() => vi.fn())
interface MatchedRoute {
  path: string
  meta?: { title?: string; icon?: string }
}
const routeState = vi.hoisted(() => ({ matched: [] as MatchedRoute[], fullPath: '/home' }))

vi.mock('vue-router', () => ({
  useRoute: () => routeState,
  useRouter: () => ({ push: routerPush }),
}))

import BreadcrumbNav from '../BreadcrumbNav.vue'

const stubs = {
  'el-icon': { template: '<span class="icon-stub"><slot /></span>' },
}

function mountNav(props: Record<string, unknown> = {}) {
  return mount(BreadcrumbNav, { props, global: { stubs } })
}

describe('BreadcrumbNav 面包屑', () => {
  beforeEach(() => {
    routerPush.mockReset()
    routeState.matched = []
    routeState.fullPath = '/home'
  })

  it('无任何路径时处于首页，不渲染导航', () => {
    const wrapper = mountNav()
    expect(wrapper.find('nav.breadcrumb-nav').exists()).toBe(false)
    wrapper.unmount()
  })

  it('外部传入多级项：前级可点击，末级为当前态不可点', () => {
    const wrapper = mountNav({
      items: [
        { title: '策略库', to: '/strategy' },
        { title: '均线突破' },
      ],
    })
    const items = wrapper.findAll('.breadcrumb-item')
    // 首页 + 两个路径项
    expect(items).toHaveLength(3)
    const links = wrapper.findAll('a.breadcrumb-link')
    const currents = wrapper.findAll('span.breadcrumb-current')
    expect(links).toHaveLength(2) // 首页 + 策略库
    expect(currents).toHaveLength(1)
    expect(currents[0].text()).toContain('均线突破')
    wrapper.unmount()
  })

  it('点击前级项跳转并抛出 select 事件', async () => {
    const wrapper = mountNav({
      items: [
        { title: '策略库', to: '/strategy' },
        { title: '均线突破' },
      ],
    })
    const links = wrapper.findAll('a.breadcrumb-link')
    await links[1].trigger('click')
    expect(routerPush).toHaveBeenCalledWith('/strategy')
    const selectEvent = wrapper.emitted('select')
    expect(selectEvent?.[0]?.[0]).toMatchObject({ title: '策略库' })
    expect(selectEvent?.[0]?.[1]).toBe(0)
    wrapper.unmount()
  })

  it('首页不在首页路径时点击跳 homePath', async () => {
    routeState.fullPath = '/strategy/detail'
    const wrapper = mountNav({ items: [{ title: '详情' }] })
    await wrapper.find('a.breadcrumb-link').trigger('click')
    expect(routerPush).toHaveBeenCalledWith('/home')
    wrapper.unmount()
  })

  it('默认从 route.matched 解析标题并过滤首页路径', () => {
    routeState.matched = [
      { path: '/home', meta: { title: '首页' } },
      { path: '/strategy', meta: { title: '策略' } },
      { path: '/strategy/detail', meta: { title: '详情' } },
    ]
    const wrapper = mountNav()
    const currents = wrapper.findAll('.breadcrumb-current')
    const links = wrapper.findAll('a.breadcrumb-link')
    // 首页路径项被过滤：路径链接只剩「策略」，不含被过滤的「首页」项
    expect(links).toHaveLength(2)
    expect(links[1].text()).toContain('策略')
    expect(currents).toHaveLength(1)
    expect(currents[0].text()).toContain('详情')
    wrapper.unmount()
  })
})
