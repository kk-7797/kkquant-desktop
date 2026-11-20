/**
 * 角色管理 API
 * 后端: SysRoleController (/system/role)
 */
import request from '@/api/base'

export interface SysRole {
  roleId?: number
  roleName: string
  roleKey: string
  roleSort: number
  dataScope: string    // '1'=全部, '2'=本部门, '3'=本部门及以下, '4'=仅本人, '5'=自定义
  status: string       // '0'=正常, '1'=停用
  tenantId?: string
  menuIds?: string[]
  deptIds?: string[]
  remark?: string
  createTime?: string
}

export interface RoleQuery {
  pageNum?: number
  pageSize?: number
  roleName?: string
  roleKey?: string
  status?: string
  beginTime?: string
  endTime?: string
}

// 分页列表
export const getRoleList = (params: RoleQuery) =>
  request.get('/system/role/list', { params })

// 全部角色
export const getAllRoles = () =>
  request.get('/system/role/all')

// 详情
export const getRole = (roleId: number) =>
  request.get(`/system/role/${roleId}`)

// 获取角色菜单
export const getRoleAuthMenu = (roleId: number) =>
  request.get('/system/role/authMenu', { params: { roleId } })

// 获取角色数据权限
export const getRoleDataScope = (roleId: number) =>
  request.get(`/system/role/${roleId}/dataScope`)

// 新增
export const addRole = (data: Partial<SysRole>) =>
  request.post('/system/role', data)

// 修改
export const updateRole = (data: Partial<SysRole>) =>
  request.put('/system/role', data)

// 修改状态
export const changeRoleStatus = (roleId: number, status: string) =>
  request.put('/system/role/status', { roleId, status })

// 分配菜单权限
export const assignRoleMenu = (roleId: number, menuIds: number[]) =>
  request.put('/system/role/authMenu', menuIds, { params: { roleId } })

// 分配数据权限
export const assignRoleDataScope = (roleId: number, dataScope: string, deptIds: string) =>
  request.put('/system/role/authDataScope', { roleId, dataScope, deptIds })

// 删除
export const deleteRole = (roleIds: string) =>
  request.delete(`/system/role/${roleIds}`)

// 复制角色
export const copyRole = (roleId: number, newRoleName: string) =>
  request.post(`/system/role/${roleId}/copy`, { roleName: newRoleName })

// 导出
export const exportRole = (params: RoleQuery) =>
  request.get('/system/role/export', { params, responseType: 'blob' })
