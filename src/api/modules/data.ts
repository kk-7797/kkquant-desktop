/**
 * 数据域 API（data/* 各子页后端对接）
 * 统一返回 R<T>，取值方式：(res as any)?.data?.data
 */
import request from '../base'

// ==================== 数据源 DataSourceController /data/source/v1 ====================
export const dataSourcePage = (params: {
  pageNum?: number; pageSize?: number; sourceName?: string; category?: string; lifecycleStatus?: string; enabled?: number
}) => request.get('/data/source/v1/page', { params })

export const getDataSource = (sourceCode: string) => request.get(`/data/source/v1/${sourceCode}`)

export const createDataSource = (data: any) => request.post('/data/source/v1', data)

export const updateDataSource = (sourceCode: string, data: any) =>
  request.put(`/data/source/v1/${sourceCode}`, data)

export const deleteDataSource = (sourceCode: string) => request.delete(`/data/source/v1/${sourceCode}`)

export const testDataSource = (data: any) => request.post('/data/source/v1/test', data)

export const testDataSourceByCode = (sourceCode: string) =>
  request.post(`/data/source/v1/${sourceCode}/test`)

export const transitionDataSource = (
  sourceCode: string,
  body: { targetStatus: string; reason?: string; operator?: string }
) => request.post(`/data/source/v1/${sourceCode}/transition`, body)

export const batchHealthCheck = (sourceCodes: string[], concurrency = 5) =>
  request.post('/data/source/v1/health-check/batch', { sourceCodes, concurrency })

// ==================== 数据预览 DataPreviewController /data/preview/v1 ====================
export const previewSchema = (sourceCode: string) =>
  request.get(`/data/preview/v1/${sourceCode}/schema`)

export const previewSample = (sourceCode: string, table: string, pageNum = 1, pageSize = 100) =>
  request.get(`/data/preview/v1/${sourceCode}/sample`, { params: { table, pageNum, pageSize } })

export const previewSql = (sourceCode: string, sql: string) =>
  request.post(`/data/preview/v1/${sourceCode}/sql`, { sql })

export const previewKline = (sourceCode: string, symbol: string, period = 'daily', count = 100) =>
  request.get(`/data/preview/v1/${sourceCode}/kline`, { params: { symbol, period, count } })

export const previewExport = (sourceCode: string, format: string, sql: string) =>
  request.post(`/data/preview/v1/${sourceCode}/export`, { format, sql })

// ==================== 数据血缘 DataLineageController /data/lineage/v1 ====================
export const lineageParse = (sourceCode: string) =>
  request.post('/data/lineage/v1/parse', null, { params: { sourceCode } })

export const lineageGraph = (sourceCode: string) =>
  request.get(`/data/lineage/v1/${sourceCode}/graph`)

// ==================== 数据审计 DataAuditController /data/audit/v1 ====================
export const dataAuditPage = (params: {
  pageNum?: number; pageSize?: number; operator?: string; operationType?: string; sourceCode?: string; startTime?: string; endTime?: string
}) => request.get('/data/audit/v1/page', { params })

// ==================== 数据同步 DataSyncController /data/sync/v1 ====================
export const syncTaskPage = (params: { pageNum?: number; pageSize?: number; sourceCode?: string }) =>
  request.get('/data/sync/v1/task/page', { params })

export const syncExecute = (sourceCode: string) => request.post(`/data/sync/v1/execute/${sourceCode}`)

export const syncStatus = () => request.get('/data/sync/v1/status')

// ==================== 数据质量 DataQualityController /data/quality/v1 ====================
export const qualityRulePage = (params: { pageNum?: number; pageSize?: number; sourceCode?: string }) =>
  request.get('/data/quality/v1/rule/page', { params })

export const qualityReportPage = (params: { pageNum?: number; pageSize?: number; ruleId?: number }) =>
  request.get('/data/quality/v1/report/page', { params })

export const createQualityRule = (data: any) => request.post('/data/quality/v1/rule', data)

export const updateQualityRule = (ruleId: number, data: any) =>
  request.put(`/data/quality/v1/rule/${ruleId}`, data)

export const deleteQualityRule = (ruleId: number) => request.delete(`/data/quality/v1/rule/${ruleId}`)

export const checkQualityRule = (ruleId: number) => request.post(`/data/quality/v1/check/${ruleId}`)

// ==================== 数据源权限 DataSourcePermissionController /data/permission/v1 ====================
export const permissionPage = (params: {
  pageNum?: number; pageSize?: number; tenantId?: string; roleId?: number; sourceId?: number
}) => request.get('/data/permission/v1/page', { params })

export const permissionBySource = (sourceId: number) =>
  request.get(`/data/permission/v1/source/${sourceId}`)

export const createPermission = (data: any) => request.post('/data/permission/v1', data)

export const updatePermission = (permissionId: number, data: any) =>
  request.put(`/data/permission/v1/${permissionId}`, data)

export const deletePermission = (permissionId: number) => request.delete(`/data/permission/v1/${permissionId}`)
