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

/**
 * 白名单键被服务端拒绝（IF-15 的 422）：整体 PUT 里夹带了未知键或密钥类键。
 * 必须回显键名——只说"参数错误"的话，用户与排查的人都不知道该删哪一个。
 */
export class UserSettingsRejectedError extends Error {
  unknownKeys: string[]
  secretKeys: string[]

  constructor(message: string, unknownKeys: string[] = [], secretKeys: string[] = []) {
    super(message)
    this.name = 'UserSettingsRejectedError'
    this.unknownKeys = unknownKeys
    this.secretKeys = secretKeys
  }
}

/**
 * 网关是否已支持设置 PUT（IF-15）。null=还没探测过。
 * 探到 404/405 就记住，后续保存直接走旧 POST：既少一次必然失败的往返，
 * 也不再把 405 当异常噪音刷在控制台/日志里。
 */
let settingsPutSupported: boolean | null = null

/**
 * 整体提交白名单键值（IF-15：PUT /api/desktop/user/settings）。
 *
 * 云端按"最后写入者生效"落库，不做版本比较，也不做冲突裁决（表4-1）。
 * 网关若还没切到 PUT 契约（老版本回 404/405），退回旧的 POST 形态一次，
 * 避免设置功能因为服务端未升级而整块不可用。
 */
export const putUserSettings = async (
  settings: Record<string, string>,
  clientUpdatedAt?: string
) => {
  if (settingsPutSupported === false) {
    return updateUserSettings(settings)
  }
  const body = {
    settings,
    clientUpdatedAt: clientUpdatedAt || new Date().toISOString(),
    clientType: 'desktop' as const
  }
  try {
    const res = await request.put('/api/desktop/user/settings', body)
    settingsPutSupported = true
    return res
  } catch (e) {
    const err = e as {
      response?: { status?: number; data?: unknown }
      status?: number
      data?: unknown
      message?: string
    }
    const status = err.response?.status ?? err.status
    // 404/405/501 是"网关没有这个方法"的常见形态；400 则是网关把未映射的 PUT 直接拒了
    // （kk-iam 目前只有 GET /settings 与 POST /update-settings，没有 PUT /settings）。
    // 这几种都当作"服务端未支持整体 PUT"，退回旧的 POST 形态，别让设置整块同步不上。
    if (status === 404 || status === 405 || status === 501 || status === 400) {
      settingsPutSupported = false
      return updateUserSettings(settings)
    }
    if (status === 422) {
      const detail = (err.response?.data as { detail?: Record<string, unknown> } | undefined)?.detail
        ?? (err.data as { data?: Record<string, unknown> } | undefined)?.data
      const unknown = (detail?.unknownKeys as string[] | undefined) ?? []
      const secret = (detail?.secretKeys as string[] | undefined) ?? []
      const message = (detail?.message as string | undefined)
        || (typeof detail === 'string' ? detail : '')
        || err.message
        || '设置有不允许上云的键'
      throw new UserSettingsRejectedError(message, unknown, secret)
    }
    throw e
  }
}
