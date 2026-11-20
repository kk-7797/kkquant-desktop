/**
 * Agent 接入令牌（个人端自助管理）
 * 后端: AgentTokenAdminController (/quant/agent/tokens，个人只可见/可管自己的令牌)
 *
 * 说明：
 * - 明文 token 只在「签发」响应里出现一次，服务端只存 bcrypt 哈希，页面必须提示用户立即保存；
 * - 交易权限（T）不在自助页开放，需工单 + 双签 + 管理员启用，页面只展示 R/W/B。
 */
import request from '../base'

export interface AgentTokenRow {
  tokenId: number
  name: string
  tokenPrefix: string
  scopeNames: string[]
  tradeEnabled: boolean
  active: boolean
  expiresAt?: string | null
  lastUsedAt?: string | null
  revokedAt?: string | null
  createdAt?: string | null
}

export interface AgentTokenListResp {
  items: AgentTokenRow[]
  total: number
}

export interface CreateAgentTokenReq {
  name: string
  scopes: string[]
  /** yyyy-MM-dd；空则默认 90 天 */
  expiresAt?: string
}

export interface CreatedAgentToken {
  tokenId: number
  /** 明文，仅本次返回 */
  token: string
  tokenPrefix?: string
  scopeNames?: string[]
  expiresAt?: string
}

export const listAgentTokens = (params: { limit?: number; offset?: number } = {}) =>
  request.get('/quant/agent/tokens', { params })

export const createAgentToken = (data: CreateAgentTokenReq) =>
  request.post('/quant/agent/tokens', data)

export const revokeAgentToken = (tokenId: number) =>
  request.post(`/quant/agent/tokens/${tokenId}/revoke`)

/** 原地轮换：tokenId 不变、名称/权限/有效期沿用，旧密钥立即失效；明文同样只返回一次 */
export const rotateAgentToken = (tokenId: number) =>
  request.post(`/quant/agent/tokens/${tokenId}/rotate`)
