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

export interface ReportApprovalEvent {
  eventId?: string
  eventType?: 'WORKFLOW' | 'AUDIT' | string
  action?: string
  title?: string
  operatorUserId?: number | null
  opinion?: string | null
  time?: string | null
  source?: string
  nodeCode?: string | null
  nodeName?: string | null
  nodeMode?: string | null
  delegateFromUserId?: number | null
}

/** 研报模板（后端 ReportTemplateController: /quant/report-template） */
export interface ReportTemplate {
  templateId?: number
  templateName?: string
  /** 报告类型：INDUSTRY_DEEP / INDUSTRY / THEME / STRATEGY */
  reportType?: string
  /** 章节定义 JSON */
  chaptersJson?: string
  /** ENABLED / DISABLED */
  status?: string
  description?: string
  createTime?: string
  updateTime?: string
}

export const listReportTemplates = (params: { reportType?: string; includeDisabled?: boolean } = {}) =>
  request.get('/quant/report-template/list', { params })

export const getReportTemplate = (templateId: number) =>
  request.get(`/quant/report-template/${templateId}`)

export const saveReportTemplate = (data: Partial<ReportTemplate>) =>
  request.post('/quant/report-template/save', data)

export const toggleReportTemplate = (templateId: number, status: 'ENABLED' | 'DISABLED') =>
  request.put(`/quant/report-template/${templateId}/toggle`, null, { params: { status } })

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

/** 审批轨迹（创建/提交/节点审批/驳回/归档，按时间升序） */
export const listReportApprovalTrail = (reportId: number) =>
  request.get(`/quant/report/${reportId}/approval-trail`)

export const archiveReport = (reportId: number) =>
  request.post(`/quant/report/${reportId}/archive`)

/** 审批通过（需 quant:workflow:approve 权限）：APPROVING 走审批流回写 PUBLISHED，PENDING 兼容直发 */
export const approveReport = (reportId: number, opinion?: string) =>
  request.post(`/quant/report/${reportId}/approve`, null, { params: { opinion } })

/** 驳回研报：APPROVING 走审批流回写 REJECTED，PENDING 兼容直驳，作者可修改后重新提交 */
export const rejectReport = (reportId: number, opinion?: string) =>
  request.post(`/quant/report/${reportId}/reject`, null, { params: { opinion } })