/**
 * 运维监控 - 日志与在线用户 API
 * 后端:
 *   LoginLogController      (/monitor/logininfor)
 *   OperLogController       (/monitor/operlog)
 *   OnlineUserController    (/monitor/online)
 */
import request from '@/api/base'

// ==================== 登录日志 ====================
export interface LogininforQuery {
  pageNum?: number
  pageSize?: number
  loginName?: string
  status?: string // '0'=成功 '1'=失败
  ipaddr?: string
  beginTime?: string
  endTime?: string
}

export const listLogininfor = (params: LogininforQuery) =>
  request.get('/monitor/logininfor/list', { params })

export const deleteLogininfor = (ids: string) =>
  request.delete(`/monitor/logininfor/${ids}`)

export const cleanLogininfor = () =>
  request.delete('/monitor/logininfor/clean')

export const unlockLogininfor = (userName: string) =>
  request.put(`/monitor/logininfor/unlock/${userName}`)

// ==================== 操作日志 ====================
export interface OperlogQuery {
  pageNum?: number
  pageSize?: number
  operation?: string
  success?: number // 1=成功 0=失败
  beginTime?: string
  endTime?: string
}

export const listOperlog = (params: OperlogQuery) =>
  request.get('/monitor/operlog/list', { params })

export const deleteOperlog = (ids: string) =>
  request.delete(`/monitor/operlog/${ids}`)

export const cleanOperlog = () =>
  request.delete('/monitor/operlog/clean')

// ==================== 在线用户 ====================
export interface OnlineUser {
  tokenId?: string
  userName?: string
  ipaddr?: string
  loginLocation?: string
  browser?: string
  os?: string
  loginTime?: string
  [k: string]: unknown
}

export const listOnline = (params: { username?: string; ipaddr?: string; pageNum?: number; pageSize?: number }) =>
  request.get('/monitor/online/list', { params })

export const forceLogout = (tokenId: string) =>
  request.delete(`/monitor/online/${tokenId}`)

export const countOnline = () =>
  request.get('/monitor/online/count')

// ==================== 服务器 / 数据库 / 缓存监控 ====================
export const getServerMonitor = () =>
  request.get('/monitor/server')

export const getDbMonitor = () =>
  request.get('/monitor/db')

export const getCacheMonitor = () =>
  request.get('/monitor/cache')

export const clearCache = () =>
  request.delete('/monitor/cache/clean')

// ==================== 服务注册中心（Nacos） ====================
export const listServices = () =>
  request.get('/monitor/service/list')

export const getService = (serviceId: string) =>
  request.get(`/monitor/service/${serviceId}`)

export const offlineService = (serviceId: string) =>
  request.get(`/monitor/service/${serviceId}/offline`)
