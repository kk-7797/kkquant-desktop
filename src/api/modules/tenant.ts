/**
 * 租户管理 API
 * 后端: TenantController (/tenant)
 */
import request from '@/api/base'

export interface TenantInfo {
  id?: string
  tenantCode?: string
  tenantName?: string
  tenantDesc?: string
  contactName?: string
  contactPhone?: string
  contactEmail?: string
  expireTime?: string
  status?: string
  createTime?: string
  updateTime?: string
}

export interface TenantQuery {
  pageNum?: number
  pageSize?: number
  name?: string
  status?: string
}

/** 分页列表 */
export const getTenantPage = (params: TenantQuery) =>
  request.get('/tenant/page', { params })

/** 租户详情 */
export const getTenant = (tenantId: string) =>
  request.get(`/tenant/${tenantId}`)

/** 新增租户 */
export const addTenant = (data: Partial<TenantInfo>) =>
  request.post('/tenant', data)

/** 修改租户 */
export const updateTenant = (data: Partial<TenantInfo>) =>
  request.put('/tenant', data)

/** 删除租户 */
export const deleteTenant = (tenantId: string) =>
  request.delete(`/tenant/${tenantId}`)

/** 启用租户 */
export const enableTenant = (tenantId: string) =>
  request.put(`/tenant/${tenantId}/enable`)

/** 禁用租户 */
export const disableTenant = (tenantId: string) =>
  request.put(`/tenant/${tenantId}/disable`)

/** 租户用户列表 */
export const getTenantUsers = (tenantId: string) =>
  request.get(`/tenant/${tenantId}/users`)

/** 批量添加租户用户 */
export const batchAddTenantUsers = (tenantId: string, userIds: string[]) =>
  request.post(`/tenant/${tenantId}/users`, { userIds })

/** 移除租户用户 */
export const removeTenantUser = (tenantId: string, userId: string) =>
  request.delete(`/tenant/${tenantId}/users/${userId}`)
