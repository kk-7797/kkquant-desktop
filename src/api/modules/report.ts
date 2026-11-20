/**
 * 报表管理 API（系统报表定义）
 * 后端: ReportController (/report/report)
 */
import request from '@/api/base'

export interface RptReportForm {
  reportId?: number
  code?: string
  name: string
  category?: string
  designJson?: string
  datasetBindings?: string
  paramsJson?: string
  status?: string
}

export const listReports = (params: { pageNum?: number; pageSize?: number; name?: string; category?: string }) =>
  request.get('/report/report/list', { params })

export const getReport = (reportId: number) =>
  request.get(`/report/report/${reportId}`)

export const addReport = (data: RptReportForm) =>
  request.post('/report/report', data)

export const editReport = (data: RptReportForm) =>
  request.put('/report/report', data)

export const deleteReport = (reportId: number) =>
  request.delete(`/report/report/${reportId}`)

export const changeReportStatus = (reportId: number, status: string, menuId?: number) =>
  request.put(`/report/report/status/${reportId}`, null, { params: { status, menuId } })

// ==================== 报表数据集 ====================
export const listDatasets = (params: { pageNum?: number; pageSize?: number; name?: string }) =>
  request.get('/report/dataset/list', { params })

export const getDataset = (datasetId: number) =>
  request.get(`/report/dataset/${datasetId}`)

export const addDataset = (data: any) =>
  request.post('/report/dataset', data)

export const editDataset = (data: any) =>
  request.put('/report/dataset', data)

export const deleteDataset = (datasetId: number) =>
  request.delete(`/report/dataset/${datasetId}`)

export const trialDataset = (datasetId: number, params?: Record<string, any>) =>
  request.post(`/report/dataset/trial/${datasetId}`, params || {})

export const parseDatasetFields = (datasourceId: number, sqlContent: string) =>
  request.post('/report/dataset/parseFields', null, { params: { datasourceId, sqlContent } })

// ==================== 报表数据源（旧，已废弃但仍可用） ====================
export const listDatasources = (params: { pageNum?: number; pageSize?: number; name?: string }) =>
  request.get('/report/datasource/list', { params })

export const getDatasource = (datasourceId: number) =>
  request.get(`/report/datasource/${datasourceId}`)

export const addDatasource = (data: any) =>
  request.post('/report/datasource', data)

export const editDatasource = (data: any) =>
  request.put('/report/datasource', data)

export const deleteDatasource = (datasourceId: number) =>
  request.delete(`/report/datasource/${datasourceId}`)

export const testDatasource = (datasourceId: number) =>
  request.get(`/report/datasource/test/${datasourceId}`)

// ==================== 报表数据源（新闭环 /report/ds） ====================
export const pageDatasources = (params: { pageNum?: number; pageSize?: number; name?: string }) =>
  request.get('/report/ds/page', { params })

export const getDs = (id: number) =>
  request.get(`/report/ds/${id}`)

export const addDs = (data: any) =>
  request.post('/report/ds', data)

export const editDs = (id: number, data: any) =>
  request.put(`/report/ds/${id}`, data)

export const deleteDs = (id: number) =>
  request.delete(`/report/ds/${id}`)

export const testDs = (id: number) =>
  request.post(`/report/ds/${id}/test`)
