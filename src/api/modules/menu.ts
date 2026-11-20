/**
 * 菜单管理 API
 * 后端: SysMenuController (/system/menu)
 */
import request from '@/api/base'

export interface SysMenu {
  menuId?: number
  menuName: string
  parentId?: number
  parentName?: string
  orderNum?: number
  path?: string
  component?: string
  menuType?: string   // 'M'=目录, 'C'=菜单, 'F'=按钮
  perms?: string
  query?: string
  isFrame?: number
  isCache?: number
  visible?: string    // '0'=显示, '1'=隐藏
  status?: string
  icon?: string
  remark?: string
  children?: SysMenu[]
}

// 菜单树
export const getMenuTree = () =>
  request.get('/system/menu/tree')

// 菜单列表
export const getMenuList = () =>
  request.get('/system/menu/list')

// 用户菜单（路由用）
export const getUserMenus = () =>
  request.get('/system/menu/user')

// 详情
export const getMenu = (menuId: number) =>
  request.get(`/system/menu/${menuId}`)

// 新增
export const addMenu = (data: Partial<SysMenu>) =>
  request.post('/system/menu', data)

// 修改
export const updateMenu = (data: Partial<SysMenu>) =>
  request.put('/system/menu', data)

// 修改状态
export const changeMenuStatus = (menuId: number, status: string) =>
  request.put('/system/menu/status', { menuId, status })

// 删除
export const deleteMenu = (menuId: number) =>
  request.delete(`/system/menu/${menuId}`)
