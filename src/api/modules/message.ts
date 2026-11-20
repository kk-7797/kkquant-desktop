/**
 * 站内信管理 API
 * 后端: SysMessageController (/system/message)
 *       MessageViewController (/system/message/view)
 */
import request from '@/api/base'

export interface SysMessage {
  messageId?: number
  messageTitle: string
  messageContent: string
  messageType: string
  priority: string
  receiveScope: string
  sendBy?: string
  publishWay?: string
  sendTime?: string
  expireTime?: string
  status?: string
  expired?: number
  revoked?: number
  revokeTime?: string
  revokeBy?: string
  channels?: string
  bizModule?: string
  bizId?: string
  createBy?: string
  createTime?: string
  remark?: string
  version?: number
  readCount?: number
  receiverCount?: number
  readRate?: number
}

export interface MessageSendDTO {
  messageTitle: string
  messageContent: string
  messageType: string
  priority: string
  receiveScope: string
  targetUserIds?: number[]
  targetRoleIds?: number[]
  targetDeptIds?: number[]
  publishWay?: string
  sendTime?: string
  expireTime?: string
  bizModule?: string
  bizId?: string
  remark?: string
  /** 模板编码(可选,传入后自动渲染标题/内容) */
  templateKey?: string
  /** 模板变量(与 templateKey 搭配使用) */
  variables?: Record<string, string>
  /** 通知渠道(如 ['station','email']),不传默认 station */
  channels?: string[]
}

export interface MessageQuery {
  pageNum?: number
  pageSize?: number
  messageType?: string
  priority?: string
  messageTitle?: string
  sendBy?: string
  beginTime?: string
  endTime?: string
}

export interface MessageViewQuery {
  pageNum?: number
  pageSize?: number
  messageType?: string
  priority?: string
  readStatus?: string
  messageTitle?: string
}

export interface MessageViewDTO {
  messageId: number
  messageTitle: string
  messageType: string
  priority: string
  isRead: number
  readTime?: string
  sendTime: string
  bizModule?: string
  bizId?: string
}

export interface MessageDetailDTO {
  messageId: number
  messageTitle: string
  messageContent: string
  messageType: string
  priority: string
  sendTime: string
  expireTime?: string
  bizModule?: string
  bizId?: string
  isRead: number
  readTime?: string
}

export const getMessageList = (params: MessageQuery) =>
  request.get('/system/message/list', { params })

export const getMessage = (messageId: number) =>
  request.get(`/system/message/${messageId}`)

export const sendMessage = (data: MessageSendDTO) =>
  request.post('/system/message', data)

export const deleteMessage = (messageIds: string) =>
  request.delete(`/system/message/${messageIds}`)

export const revokeMessage = (messageId: number) =>
  request.put(`/system/message/revoke/${messageId}`)

export const statSend = (params: { beginTime?: string; endTime?: string; groupBy?: string }) =>
  request.get('/system/message/stat/send', { params })

export const statReadRate = (messageId: number) =>
  request.get(`/system/message/stat/read-rate/${messageId}`)

export const statUnreadTop = (limit: number = 10) =>
  request.get('/system/message/stat/unread-top', { params: { limit } })

export const getMessageViewList = (params: MessageViewQuery) =>
  request.get('/system/message/view/list', { params })

export const getMessageViewDetail = (messageId: number) =>
  request.get(`/system/message/view/${messageId}`)

export const getUnreadCount = () =>
  request.get('/system/message/view/unread/count')

export interface UnreadSummary {
  messageUnread: number
  noticeUnread: number
  total: number
}

/** 未读聚合(站内信+公告) */
export const getUnreadSummary = () =>
  request.get('/system/message/view/unread/summary')

export const markMessageRead = (messageId: number) =>
  request.put(`/system/message/view/read/${messageId}`)

export const markBatchMessageRead = (messageIds: number[]) =>
  request.put('/system/message/view/read/batch', { messageIds })

export const markAllMessageRead = () =>
  request.put('/system/message/view/read/all')

export const deleteMessageView = (messageIds: string) =>
  request.delete(`/system/message/view/${messageIds}`)

/** ============ 消息模板 ============ */

export interface MessageTemplate {
  templateId?: number
  templateName: string
  templateKey: string
  templateType?: string
  priority?: string
  channels?: string
  templateTitle: string
  templateContent: string
  status?: string
  tenantId?: string
  createBy?: string
  createTime?: string
  updateBy?: string
  updateTime?: string
  remark?: string
}

export const getMessageTemplateList = (params: {
  pageNum?: number; pageSize?: number; templateName?: string; templateType?: string; status?: string
}) =>
  request.get('/system/message/template/list', { params })

export const getMessageTemplate = (templateId: number) =>
  request.get(`/system/message/template/${templateId}`)

export const addMessageTemplate = (data: MessageTemplate) =>
  request.post('/system/message/template', data)

export const editMessageTemplate = (data: MessageTemplate) =>
  request.put('/system/message/template', data)

export const deleteMessageTemplate = (templateIds: string) =>
  request.delete(`/system/message/template/${templateIds}`)

export const previewMessageTemplate = (data: {
  templateTitle: string; templateContent: string; variables?: Record<string, string>
}) =>
  request.post('/system/message/template/preview', data)

/** ============ 渠道发送记录 ============ */

export interface ChannelRecord {
  recordId: number
  messageId: number
  channel: string
  status: number
  errorMsg?: string
  retryCount: number
  sendTime?: string
  createTime?: string
}

/** 渠道发送记录列表 */
export const getChannelRecords = (params: { messageId?: number; channel?: string; status?: number }) =>
  request.get('/system/message/channel/records', { params })

/** 渠道发送失败重试 */
export const retryChannelRecord = (recordId: number) =>
  request.post(`/system/message/channel/retry/${recordId}`)