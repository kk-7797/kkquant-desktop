/**
 * 会员管理 API
 * 后端: MemberProfileController (/member/profile)
 */
import request from '../base'

export interface MemberProfile {
  id?: number
  userId?: number
  nickname?: string
  avatar?: string
  levelId?: number
  points?: number
  totalPoints?: number
  totalSpend?: number | string
  status?: string       // active=正常 frozen=冻结 expired=过期
  expireTime?: string
  source?: string
  birthday?: string
  createTime?: string
  updateTime?: string
}

export interface MemberLevel {
  levelId?: number
  levelName?: string
  [key: string]: any
}

export interface MemberQuery {
  pageNum?: number
  pageSize?: number
  nickname?: string
  status?: string
  levelId?: number
  source?: string
  beginTime?: string
  endTime?: string
}

/** 会员列表 */
export const getMemberPage = (params: MemberQuery) =>
  request.get('/member/profile/list', { params })

/** 会员详情 */
export const getMemberById = (id: number) =>
  request.get(`/member/profile/${id}`)

/** 更新会员资料 */
export const updateMember = (data: MemberProfile) =>
  request.put('/member/profile', data)

/** 冻结/解冻 */
export const changeMemberStatus = (id: number, status: string) =>
  request.put('/member/profile/status', { id, status })

/** 调整积分（后端硬风控 PIN 校验） */
export const adjustMemberPoints = (id: number, delta: number) =>
  request.post('/member/profile/points', { id, delta })

/** 删除会员 */
export const deleteMember = (id: number) =>
  request.delete(`/member/profile/${id}`)

/** 会员等级列表 */
export const getMemberLevels = () =>
  request.get('/member/profile/levels')
