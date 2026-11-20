import { describe, it, expect } from 'vitest'

import { generateRoutes, extractPerms, buildMenuItems, type SysMenu } from './dynamic'

function makeMenu(overrides: Partial<SysMenu> = {}): SysMenu {
  return {
    menuId: 1,
    menuName: '测试菜单',
    parentId: 0,
    path: '/test',
    menuType: 'C',
    visible: '1',
    ...overrides,
  }
}

describe('generateRoutes', () => {
  it('正常菜单树生成路由', () => {
    const menus: SysMenu[] = [
      makeMenu({ menuId: 10, path: '/dashboard', component: 'dashboard/index', menuName: '仪表盘' }),
    ]
    const routes = generateRoutes(menus)
    expect(routes).toHaveLength(1)
    expect(routes[0].path).toBe('/dashboard')
    expect(routes[0].name).toBe('menu_10')
    expect(routes[0].meta?.title).toBe('仪表盘')
  })

  it('空菜单树返回空数组', () => {
    expect(generateRoutes([])).toEqual([])
  })

  it('全 F 类型菜单过滤返回空数组', () => {
    const menus: SysMenu[] = [
      makeMenu({ menuType: 'F', perms: 'btn:add' }),
      makeMenu({ menuId: 2, menuType: 'F', perms: 'btn:del' }),
    ]
    expect(generateRoutes(menus)).toEqual([])
  })

  it('无效 component 路径用 Placeholder 兜底', () => {
    const menus: SysMenu[] = [
      makeMenu({ menuId: 5, component: 'nonexistent/path' }),
    ]
    const routes = generateRoutes(menus)
    expect(routes).toHaveLength(1)
    expect(routes[0].component).toBeTypeOf('function')
  })

  it('嵌套菜单树递归生成子路由', () => {
    const menus: SysMenu[] = [
      makeMenu({
        menuId: 100,
        menuType: 'M',
        path: '/parent',
        children: [
          makeMenu({ menuId: 101, path: '/child1', component: 'child1/index', menuName: '子1' }),
          makeMenu({ menuId: 102, path: '/child2', component: 'child2/index', menuName: '子2' }),
        ],
      }),
    ]
    const routes = generateRoutes(menus)
    expect(routes).toHaveLength(2)
    expect(routes[0].path).toBe('/child1')
    expect(routes[1].path).toBe('/child2')
  })
})

describe('extractPerms', () => {
  it('提取菜单树权限标识', () => {
    const menus: SysMenu[] = [
      makeMenu({ menuId: 1, perms: 'sys:user:list', children: [
        makeMenu({ menuId: 2, menuType: 'F', perms: 'sys:user:add' }),
      ]}),
    ]
    expect(extractPerms(menus)).toEqual(['sys:user:list', 'sys:user:add'])
  })

  it('无 perms 字段返回空数组', () => {
    const menus: SysMenu[] = [
      makeMenu({ menuId: 1, perms: undefined }),
      makeMenu({ menuId: 2, perms: undefined }),
    ]
    expect(extractPerms(menus)).toEqual([])
  })
})

describe('buildMenuItems', () => {
  it('仅保留 M 和 C 类型，过滤 F 类型', () => {
    const menus: SysMenu[] = [
      makeMenu({ menuId: 1, menuType: 'M', menuName: '目录' }),
      makeMenu({ menuId: 2, menuType: 'C', menuName: '菜单' }),
      makeMenu({ menuId: 3, menuType: 'F', menuName: '按钮' }),
    ]
    const items = buildMenuItems(menus)
    expect(items).toHaveLength(2)
    expect(items.map((m) => m.menuType)).toEqual(['M', 'C'])
  })
})