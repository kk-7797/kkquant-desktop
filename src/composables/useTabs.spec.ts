import { describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

const routerMock = vi.hoisted(() => ({
  getRoutes: vi.fn(),
  afterEach: vi.fn(),
}))
vi.mock('vue-router', () => ({
  useRouter: () => ({ getRoutes: routerMock.getRoutes, afterEach: routerMock.afterEach }),
}))

import { useAppStore } from '@/stores/app'
import { useTabs } from './useTabs'

function setup(routes: string[] = []) {
  setActivePinia(createPinia())
  localStorage.clear()
  routerMock.getRoutes.mockReturnValue(routes.map((path) => ({ path })))
  routerMock.afterEach.mockClear()
  const app = useAppStore()
  app.tabs = [{ path: '/home', title: '首页', closable: false }]
  app.activeTabPath = '/home'
  const tabs = useTabs()
  return { app, tabs }
}

describe('useTabs openTab', () => {
  it('新路径添加标签并激活，标题取 meta.title', () => {
    const { app, tabs } = setup(['/home', '/strategy'])
    tabs.openTab({ path: '/strategy', meta: { title: '策略管理' } })
    expect(app.tabs.map((t) => t.path)).toEqual(['/home', '/strategy'])
    expect(app.activeTabPath).toBe('/strategy')
    expect(app.tabs[1].title).toBe('策略管理')
  })

  it('已存在的标签只激活，不重复添加', () => {
    const { app, tabs } = setup(['/home', '/strategy'])
    tabs.openTab({ path: '/strategy', meta: { title: '策略' } })
    tabs.openTab({ path: '/strategy', meta: { title: '策略' } })
    expect(app.tabs).toHaveLength(2)
    expect(app.activeTabPath).toBe('/strategy')
  })

  it('标题回退到路由 name，再回退 path', () => {
    const { app, tabs } = setup(['/home', '/x'])
    tabs.openTab({ path: '/x', name: 'XPage' })
    expect(app.tabs[1].title).toBe('XPage')
  })
})

describe('useTabs closeTab', () => {
  it('首页标签受守卫保护，返回 null', () => {
    const { tabs } = setup(['/home'])
    expect(tabs.closeTab('/home')).toBeNull()
  })

  it('关闭不存在的标签返回 null', () => {
    const { tabs } = setup(['/home'])
    expect(tabs.closeTab('/nonexistent')).toBeNull()
  })

  it('关闭激活标签后切回首页', () => {
    const { app, tabs } = setup(['/home', '/strategy'])
    tabs.openTab({ path: '/strategy', meta: { title: '策略' } })
    const next = tabs.closeTab('/strategy')
    expect(next).toBe('/home')
    expect(app.tabs.map((t) => t.path)).toEqual(['/home'])
    expect(app.activeTabPath).toBe('/home')
  })

  it('关闭非激活标签不改变当前激活', () => {
    const { app, tabs } = setup(['/home', '/a', '/b'])
    tabs.openTab({ path: '/a' })
    tabs.openTab({ path: '/b' })
    tabs.closeTab('/a')
    expect(app.tabs.map((t) => t.path)).toEqual(['/home', '/b'])
    expect(app.activeTabPath).toBe('/b')
  })
})

describe('useTabs restoreTabs', () => {
  it('过滤掉路由未注册的标签，当前激活失效则回首页', () => {
    const { app, tabs } = setup(['/home', '/strategy'])
    app.addTab({ path: '/ghost', title: '幽灵', closable: true })
    app.addTab({ path: '/strategy', title: '策略', closable: true })
    app.setActiveTab('/ghost')

    tabs.restoreTabs()

    expect(app.tabs.map((t) => t.path)).toEqual(['/home', '/strategy'])
    expect(app.activeTabPath).toBe('/home')
  })

  it('有效标签为空时回首页', () => {
    const { app, tabs } = setup([])
    app.addTab({ path: '/ghost', title: '幽灵', closable: true })
    tabs.restoreTabs()
    expect(app.tabs.map((t) => t.path)).toEqual(['/home'])
    expect(app.activeTabPath).toBe('/home')
  })
})
