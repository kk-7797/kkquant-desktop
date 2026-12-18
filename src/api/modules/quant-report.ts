/**
 * 研报管理 API
 * 后端: ReportController (/quant/report)
 */
import request from '../base'

export interface ResearchReport {
  reportId?: number
  title?: string
  templateId?: number
  reportType?: string
  status?: string
  currentVersionNo?: number
  relatedTickers?: string
  industry?: string
  barrierGroupId?: number
  authorUserId?: number
  publishedAt?: string
  archivedAt?: string
  /** 研报正文（过渡形态：纯文本 / JSON 字符串，B2 迁移富文本） */
  contentJson?: string
}

export interface ReportVersion {
  versionId?: number
  reportId?: number
  versionNo?: number
  contentJson?: string
  relatedTickers?: string
  rejectReason?: string
}

export const listReports = (params: { status?: string; pageNum?: number; pageSize?: number }) =>
  request.get('/quant/report/list', { params })

export const createReport = (data: Partial<ResearchReport>) =>
  request.post('/quant/report/create', data)

export const saveReport = (reportId: number, data: { contentJson: string; relatedTickers?: string; expectedVersionNo?: number }) =>
  request.post(`/quant/report/${reportId}/save`, null, { params: data })

export const submitReport = (reportId: number) =>
  request.post(`/quant/report/${reportId}/submit`)

export const getReport = (reportId: number) =>
  request.get(`/quant/report/${reportId}`)

export const listReportVersions = (reportId: number) =>
  request.get(`/quant/report/${reportId}/versions`)

export const getReportVersion = (reportId: number, versionNo: number) =>
  request.get(`/quant/report/${reportId}/versions/${versionNo}`)

export const archiveReport = (reportId: number) =>
  request.post(`/quant/report/${reportId}/archive`)