/**
 * 系统参数配置 API
 * 后端: SysConfigController (/system/config)
 */
import request from '@/api/base'

export interface SysConfig {
  configId?: number
  configName: string
  configKey: string
  configValue: string
  configType: string    // 'Y'=内置, 'N'=否
  remark?: string
  createTime?: string
}

export interface ConfigQuery {
  pageNum?: number
  pageSize?: number
  configName?: string
  configKey?: string
  configType?: string
}

export const getConfigList = (params: ConfigQuery) =>
  request.get('/system/config/list', { params })

export const getConfig = (configId: number) =>
  request.get(`/system/config/${configId}`)

export const getConfigByKey = (configKey: string) =>
  request.get(`/system/config/configKey/${configKey}`)

export const addConfig = (data: Partial<SysConfig>) =>
  request.post('/system/config', data)

export const updateConfig = (data: Partial<SysConfig>) =>
  request.put('/system/config', data)

export const deleteConfig = (configIds: string) =>
  request.delete(`/system/config/${configIds}`)

export const refreshConfigCache = () =>
  request.delete('/system/config/refreshCache')

// 导出
export const exportConfig = (params: ConfigQuery) =>
  request.get('/system/config/export', { params, responseType: 'blob' })