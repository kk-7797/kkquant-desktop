import type { RouteRecordRaw } from 'vue-router'

export interface SysMenu {
  menuId: number
  menuName: string
  parentId: number
  path: string
  component?: string
  menuType: string
  visible: string
  status?: string
  perms?: string
  icon?: string
  query?: string
  children?: SysMenu[]
}

const modules = import.meta.glob('../views/**/*.vue')

const Placeholder = () => import('@/components/business/ModuleWorkspace.vue')

/** 拼接父子路径，规范化斜杠（parentPath 为空时子路径补前导 /） */
function joinMenuPath(parentPath: string, childPath: string): string {
  if (!childPath) return parentPath || ''
  if (!parentPath) return childPath.startsWith('/') ? childPath : '/' + childPath
  return (parentPath.replace(/\/+$/, '') + '/' + childPath.replace(/^\/+/, '')).replace(/\/{2,}/g, '/')
}

export function generateRoutes(menus: SysMenu[], parentPath = ''): RouteRecordRaw[] {
  const routes: RouteRecordRaw[] = []
  for (const menu of menus) {
    if (menu.menuType === 'F') continue
    if (menu.menuType === 'C') {
      const comp = menu.component ? modules[`../views/${menu.component}.vue`] : undefined
      // 菜单库中部分 path 存的是相对路径（父目录 path 为 '#'），
      // 必须按最近的非 '#' 祖先路径解析，否则注册成 /screener 之类
      // 与 /quant/screener 深链接、首页快捷入口不一致导致 404。
      const fullPath = menu.path?.startsWith('/') ? menu.path : joinMenuPath(parentPath, menu.path || '')
      routes.push({
        path: fullPath || '',
        name: `menu_${menu.menuId}`,
        component: comp || Placeholder,
        meta: {
          title: menu.menuName,
          icon: menu.icon,
          menuId: menu.menuId,
          perms: menu.perms
        }
      })
    } else if (menu.menuType === 'M' && menu.children?.length) {
      const nextParent = menu.path && menu.path !== '#' ? menu.path : parentPath
      routes.push(...generateRoutes(menu.children, nextParent))
    }
  }
  return routes
}

/**
 * 把菜单树里的相对 path 一次性解析成绝对 path（不改原对象，返回克隆）。
 *
 * 后端的 `sys_menu` 里有一批子菜单 path 只存了末段（`screener` / `stock-pool` /
 * `compare-ticker` / `report` …），父目录 path 是 `#`。路由注册侧（`generateRoutes`）
 * 会按祖先前缀解析成 `/quant/screener`，但侧栏点击侧只做了「补一个前导斜杠」，
 * 于是点进去是 `/screener` → 命中 catch-all → 「页面不存在」，用户看到的就是空白页。
 * 侧栏渲染前先用这个函数对齐路径，两边才不会各说各话。
 */
export function resolveMenuPaths(menus: SysMenu[], parentPath = ''): SysMenu[] {
  return menus.map((menu) => {
    const raw = menu.path || ''
    // 已经是绝对路径（`/quant/...`）的原样用，不再拼祖先前缀，否则会变成 /quant/quant/...
    const full = raw === '' || raw === '#'
      ? parentPath
      : (raw.startsWith('/') ? raw : joinMenuPath(parentPath, raw))
    const children = menu.children?.length ? resolveMenuPaths(menu.children, full) : menu.children
    return { ...menu, path: full, children }
  })
}

export function extractPerms(menus: SysMenu[]): string[] {
  const perms: string[] = []
  for (const menu of menus) {
    if (menu.perms) perms.push(menu.perms)
    if (menu.children?.length) perms.push(...extractPerms(menu.children))
  }
  return perms
}

export function buildMenuItems(menus: SysMenu[]): SysMenu[] {
  return menus.filter((m) => m.menuType === 'M' || m.menuType === 'C')
}

/** 桌面端是否真的存在该菜单对应的页面组件（与 generateRoutes 用同一份 glob 表） */
export function hasDesktopView(menu: SysMenu): boolean {
  if (menu.menuType !== 'C') return false
  const comp = menu.component?.trim()
  if (!comp) return false
  return Boolean(modules[`../views/${comp}.vue`])
}

/**
 * 剔除桌面端没有视图组件的菜单，避免侧栏/搜索/命令面板把用户带进
 * ModuleWorkspace 占位页；目录下的子菜单全部被剔除时目录自身也一并隐藏。
 * 路由注册不走这里（仍保留占位兜底，深链接不会 404），只影响导航入口展示。
 */
export function filterImplementedMenus(menus: SysMenu[]): SysMenu[] {
  const kept: SysMenu[] = []
  for (const m of menus) {
    if (m.menuType === 'M') {
      const children = filterImplementedMenus(m.children ?? [])
      if (children.length) kept.push({ ...m, children })
    } else if (hasDesktopView(m)) {
      kept.push(m)
    }
  }
  return kept
}
