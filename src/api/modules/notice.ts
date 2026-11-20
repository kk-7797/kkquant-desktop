/**
 * 通知公告管理 API
 * 后端: SysNoticeController (/system/notice)
 *       NoticeViewController (/system/notice/view)
 */
import request from '@/api/base'

// ========== 类型定义 ==========
export interface SysNotice {
  noticeId?: number
  noticeTitle: string
  noticeType: string
  noticeContent: string
  pushWay: string
  status?: string
  isTop?: string
  publishWay?: string
  publishTime?: string
  expireTime?: string
  expired?: number
  publishBy?: string
  revokeBy?: string
  revokeTime?: string
  createBy?: string
  createTime?: string
  remark?: string
  version?: number
  targetRoleIds?: number[]
  targetDeptIds?: number[]
}

export interface NoticeQuery {
  pageNum?: number
  pageSize?: number
  noticeType?: string
  status?: string
  noticeTitle?: string
  beginTime?: string
  endTime?: string
}

export interface NoticeAddDTO {
  noticeTitle: string
  noticeType: string
  noticeContent: string
  pushWay: string
  targetRoleIds?: number[]
  targetDeptIds?: number[]
  isTop?: string
  publishWay?: string
  publishTime?: string
  expireTime?: string
  remark?: string
}

export interface NoticeEditDTO {
  noticeId: number
  noticeTitle?: string
  noticeType?: string
  noticeContent?: string
  pushWay?: string
  targetRoleIds?: number[]
  targetDeptIds?: number[]
  isTop?: string
  publishWay?: string
  publishTime?: string
  expireTime?: string
  remark?: string
  version?: number
}

export interface NoticeViewQuery {
  pageNum?: number
  pageSize?: number
  noticeType?: string
  readStatus?: string
  noticeTitle?: string
}

export interface NoticeViewDTO {
  noticeId: number
  noticeTitle: string
  noticeType: string
  isTop: string
  publishTime: string
  createBy: string
  isRead: boolean
  readTime?: string
}

export interface NoticeDetailDTO {
  noticeId: number
  noticeTitle: string
  noticeType: string
  noticeContent: string
  isTop: string
  publishTime: string
  createBy: string
  createTime: string
  isRead: boolean
  readTime?: string
}

// ========== 管理端 API ==========
export const getNoticeList = (params: NoticeQuery) =>
  request.get('/system/notice/list', { params })

export const getNotice = (noticeId: number) =>
  request.get(`/system/notice/${noticeId}`)

export const addNotice = (data: NoticeAddDTO) =>
  request.post('/system/notice', data)

export const updateNotice = (data: NoticeEditDTO) =>
  request.put('/system/notice', data)

export const deleteNotice = (noticeIds: string, confirm?: boolean) =>
  request.delete(`/system/notice/${noticeIds}`, { params: { confirm } })

export const publishNotice = (noticeId: number) =>
  request.put(`/system/notice/publish/${noticeId}`)

export const revokeNotice = (noticeId: number) =>
  request.put(`/system/notice/revoke/${noticeId}`)

export const toggleNoticeTop = (noticeId: number) =>
  request.put(`/system/notice/top/${noticeId}`)

// ========== 用户端 API ==========
export const getNoticeViewList = (params: NoticeViewQuery) =>
  request.get('/system/notice/view/list', { params })

export const getNoticeViewDetail = (noticeId: number) =>
  request.get(`/system/notice/view/${noticeId}`)

export const getUnreadCount = () =>
  request.get('/system/notice/view/unread/count')

export const markNoticeRead = (noticeId: number) =>
  request.put(`/system/notice/view/read/${noticeId}`)

export const markAllNoticeRead = () =>
  request.put('/system/notice/view/read/all')