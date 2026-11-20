/**
 * 用户管理 API
 * 后端: SysUserController (/system/user)
 */
import request from '@/api/base'

export interface SysUser {
  userId?: number
  deptId?: number
  deptName?: string
  loginName: string
  userName: string
  email?: string
  phonenumber?: string
  sex?: string          // '0'=男, '1'=女, '2'=未知
  avatar?: string
  status?: string      // '0'=正常, '1'=停用
  tenantId?: string
  remark?: string
  createTime?: string
  roles?: SysRole[]
  roleIds?: number[]
}

export interface SysRole {
  roleId: number
  roleName: string
  roleKey: string
  roleSort: number
  dataScope: string
  status: string
}

export interface UserQuery {
  pageNum?: number
  pageSize?: number
  loginName?: string
  userName?: string
  status?: string
  deptId?: number
  phonenumber?: string
  beginTime?: string
  endTime?: string
}

// 分页列表
export const getUserList = (params: UserQuery) =>
  request.get('/system/user/list', { params })

// 详情
export const getUser = (userId: number) =>
  request.get(`/system/user/${userId}`)

// 获取用户角色
export const getUserRoles = (userId: number) =>
  request.get(`/system/user/${userId}/roles`)

// 新增
export const addUser = (data: Partial<SysUser>) =>
  request.post('/system/user', data)

// 修改
export const updateUser = (data: Partial<SysUser>) =>
  request.put('/system/user', data)

// 修改状态
export const changeUserStatus = (userId: number, status: string) =>
  request.put('/system/user/status', { userId, status })

// 重置密码
export const resetUserPwd = (userId: number, password: string) =>
  request.put('/system/user/resetPwd', { userId, password })

// 删除
export const deleteUser = (userIds: string) =>
  request.delete(`/system/user/${userIds}`)

// 分配角色
export const assignUserRole = (userId: number, roleIds: string) =>
  request.put('/system/user/authRole', { userId, roleIds })

// 导入模板
export const getImportTemplate = () =>
  request.get('/system/user/importTemplate', { responseType: 'blob' })

// 导入
export const importUser = (data: FormData) =>
  request.post('/system/user/import', data, { headers: { 'Content-Type': 'multipart/form-data' } })

// 导出
export const exportUser = (params: UserQuery) =>
  request.get('/system/user/export', { params, responseType: 'blob' })

// 获取当前用户信息
export const getCurrentUserInfo = () =>
  request.get('/system/user/info')

// ==================== 用户偏好设置（UserController /user/settings） ====================
// 桌面端所有系统类接口都必须带 /api/desktop 前缀（网关 /api/desktop/** StripPrefix=2 后落到 kk-iam）。
// 早前写成 '/user/settings' 时，dev 代理没有 /user/ 规则、网关也不认裸 /user/**，
// 结果是"读到的设置是 index.html、写设置没落库"，跨端同步静默失效。

/** 用户偏好键值映射（后端 sys_user_settings 表） */
export type UserSettings = Record<string, string>

/** 获取用户偏好设置：GET /api/desktop/user/settings → R<Map<String,String>> */
export const getUserSettings = () =>
  request.get('/api/desktop/user/settings')

/** 更新用户偏好设置：POST /api/desktop/user/update-settings（body: Map<String,Object>） */
export const updateUserSettings = (data: Record<string, string>) =>
  request.post('/api/desktop/user/update-settings', data)
