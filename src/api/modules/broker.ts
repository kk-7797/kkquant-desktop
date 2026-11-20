/**
 * 交易渠道（券商）管理 API 模块
 * 对接 BrokerController (/quant/broker/*)
 */
import request from '../base'
import { unwrapApi } from '@/utils/api-response'

const BASE = '/quant/broker'

export interface BrokerCredential {
  credentialId?: number
  brokerName: string
  accountId?: string
  credentialRef?: string
  configJson?: string
  isActive?: boolean
  userId?: number
  createTime?: string
  updateTime?: string
}

/** 券商通道健康状态（GET /quant/broker/channels） */
export interface BrokerChannel {
  name: string
  available: boolean
}

/** 通道启用前置（quant-desk enablement 透传）：ready=false 时 blockers 说明缺什么 */
export interface ChannelEnablement {
  ready?: boolean
  blockers?: string[]
  /** 机器可读码：token_missing / allow_live_off / pregate_blocked（旧版后端可能缺省） */
  blocker_codes?: string[]
  warnings?: string[]
}

/** 单条通道明细（quant-desk /api/trade-channels 的 channels 元素） */
export interface TradeChannelItem {
  spec?: { code?: string; name?: string }
  pregate?: { status?: string; detail?: string }
  enablement?: ChannelEnablement
  contract_gate_ready?: boolean
  contract_gate_enforced?: boolean
}

/** 通道明细（GET /quant/broker/trade-channels） */
export interface TradeChannelsResult {
  ok?: boolean
  channels?: TradeChannelItem[]
  javaEnabled?: boolean
  adapterName?: string
  unreachable?: boolean
  blockers?: string[]
}

export const brokerApi = {
  /** 已注册券商目录（BrokerAdapterRegistry 中的名称，如 relay） */
  listSupported: (): Promise<string[]> =>
    request.get(`${BASE}/supported`).then(unwrapApi<string[]>),

  /** 券商通道健康状态（聚合各 BrokerAdapter.isAvailable 探测） */
  getChannels: (): Promise<BrokerChannel[]> =>
    request.get(`${BASE}/channels`).then(unwrapApi<BrokerChannel[]>),

  /** 通道就绪明细（透传 quant-desk enablement，解释"为什么不可用"） */
  getTradeChannels: (): Promise<TradeChannelsResult> =>
    request.get(`${BASE}/trade-channels`).then(unwrapApi<TradeChannelsResult>),

  /** 当前用户已绑定且活跃的券商凭证 */
  listCredentials: (): Promise<BrokerCredential[]> =>
    request.get(`${BASE}/credentials`).then(unwrapApi<BrokerCredential[]>),

  /** 为当前用户绑定一个券商凭证 */
  createCredential: (data: Partial<BrokerCredential>): Promise<number> =>
    request.post(`${BASE}/credential`, data).then(unwrapApi<number>),

  /** 逻辑停用某券商凭证 */
  deactivateCredential: (id: number): Promise<void> =>
    request.post(`${BASE}/credential/${id}/deactivate`).then(unwrapApi<void>),

  /** 凭证级资金（GET /quant/broker/credentials/{id}/balance） */
  getCredentialBalance: (id: number): Promise<Record<string, unknown>> =>
    request.get(`${BASE}/credentials/${id}/balance`).then(unwrapApi<Record<string, unknown>>),

  /** 凭证级持仓（GET /quant/broker/credentials/{id}/positions） */
  getCredentialPositions: (id: number): Promise<Record<string, unknown>> =>
    request.get(`${BASE}/credentials/${id}/positions`).then(unwrapApi<Record<string, unknown>>),
}
