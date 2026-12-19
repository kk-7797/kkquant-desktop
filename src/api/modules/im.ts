/**
 * 即时通讯（IM）管理后台 API
 * 后端:
 *   ImAdminConversationController  (/admin/im/conversation)
 *   ImAdminAuditController         (/admin/im/audit)
 *   ImAdminRiskController          (/admin/im/risk)
 */
import request from '@/api/base'

// ==================== 会话管理（后台） ====================
export const listAdminConversations = (params: { pageNum?: number; pageSize?: number }) =>
  request.get('/admin/im/conversation/list', { params })

export const getConversationMembers = (conversationId: number) =>
  request.get(`/admin/im/conversation/${conversationId}/members`)

export const dismissConversation = (conversationId: number) =>
  request.delete(`/admin/im/conversation/${conversationId}`)

// ==================== 消息审核 ====================
export const listSensitiveWords = (params: { pageNum?: number; pageSize?: number; category?: string }) =>
  request.get('/admin/im/audit/sensitive/words', { params })

export const addSensitiveWord = (data: { word: string; category?: string; level: number; replaceTo?: string }) =>
  request.post('/admin/im/audit/sensitive/words', null, {
    params: { word: data.word, category: data.category, level: data.level, replaceTo: data.replaceTo }
  })

export const updateSensitiveWord = (word: { wordId: number; word?: string; category?: string; level?: number; replaceTo?: string; status?: number }) =>
  request.put(`/admin/im/audit/sensitive/words/${word.wordId}`, word)

export const deleteSensitiveWord = (wordId: number) =>
  request.delete(`/admin/im/audit/sensitive/words/${wordId}`)

export const listAuditQueue = (params: { pageNum?: number; pageSize?: number }) =>
  request.get('/admin/im/audit/queue', { params })

export const passMessage = (msgId: number) =>
  request.post(`/admin/im/audit/${msgId}/pass`)

export const rejectMessage = (msgId: number, remark?: string) =>
  request.post(`/admin/im/audit/${msgId}/reject`, null, { params: { remark } })

export const listAuditLog = (params: { pageNum?: number; pageSize?: number; senderId?: number }) =>
  request.get('/admin/im/audit/log/list', { params })

// ==================== 风控策略 ====================
export interface ImRiskRuleForm {
  ruleId?: number
  ruleName: string
  ruleType?: number
  targetAction?: string
  condition?: string
  action?: number
  actionDuration?: number
  status?: number
}

export const listRiskRules = (params: { pageNum?: number; pageSize?: number }) =>
  request.get('/admin/im/risk/rules', { params })

export const addRiskRule = (rule: ImRiskRuleForm) =>
  request.post('/admin/im/risk/rules', rule)

export const updateRiskRule = (rule: ImRiskRuleForm) =>
  request.put(`/admin/im/risk/rules/${rule.ruleId}`, rule)

export const toggleRiskRule = (ruleId: number, status: number) =>
  request.put(`/admin/im/risk/rules/${ruleId}/status`, null, { params: { status } })

export const deleteRiskRule = (ruleId: number) =>
  request.delete(`/admin/im/risk/rules/${ruleId}`)

export const listRiskTriggers = (params: { pageNum?: number; pageSize?: number; userId?: number }) =>
  request.get('/admin/im/risk/trigger/list', { params })

export const banUserIm = (userId: number, durationSeconds?: number) =>
  request.post(`/admin/im/risk/user/${userId}/ban`, null, { params: { durationSeconds: durationSeconds ?? 0 } })

export const unbanUserIm = (userId: number) =>
  request.post(`/admin/im/risk/user/${userId}/unban`)

// ==================== 数据统计（im/stat） ====================
export interface ImStatsOverview {
  onlineCount?: number
  totalConversations?: number
  todayMessages?: number
  violationCount?: number
  [k: string]: unknown
}

/** IM 数据统计总览 */
export const getImStatsOverview = () =>
  request.get('/admin/im/stats/overview')
