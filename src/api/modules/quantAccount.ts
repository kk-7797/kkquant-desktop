/**
 * 资金账户 API（服务端 /quant/account，与 Vue 网页端同一套数据）
 *
 * 为什么单独开一个模块：桌面端的「账户管理」在单机模式读本机引擎
 * （/api/accounts，guling-trader 的 slot 概念），在线模式必须读服务端，
 * 否则网页端改完账户，桌面端还显示旧数据——两套数据并存比没有更糟。
 */
import request from '../base'
import { unwrapApi } from '@/utils/api-response'

const BASE = '/quant/account'

/** 服务端账户（QuantAccount 实体，字段与网页端一致） */
export interface ServerQuantAccount {
  id: number
  accountNo?: string
  accountName?: string
  /** SIM / LIVE */
  accountType?: string
  /** 通道标识，例如 relay / guling */
  channel?: string
  brokerCredentialId?: number
  currency?: string
  /** ACTIVE / FROZEN / CLOSED */
  status?: string
  initialCapital?: number | string
  cashAvailable?: number | string
  cashFrozen?: number | string
  marketValue?: number | string
  totalAsset?: number | string
  realizedPnl?: number | string
  unrealizedPnl?: number | string
  allocatedCapital?: number | string
  syncSource?: string
  lastSyncAt?: string
  remark?: string
  /** P0-2 券商账号唯一键映射：掩码（****后4位），原文不落库 */
  brokerAccountMasked?: string
  brokerSlot?: string
  /** CLOUD=云端建账；LOCAL=本机建账后被认领 */
  originKind?: string
  originClientId?: string
}

/** ensure 的返回：账户身份 + 是否本次新建 */
export interface EnsureAccountResult {
  accountId: number
  accountNo?: string
  accountName?: string
  accountType?: string
  channel?: string
  status?: string
  brokerAccountMasked?: string
  brokerSlot?: string
  originKind?: string
  totalAsset?: number | string
  created?: boolean
}

export interface ServerAccountPage {
  records?: ServerQuantAccount[]
  total?: number
}

export interface ServerAccountPosition {
  symbol?: string
  quantity?: number | string
  costPrice?: number | string
  lastPrice?: number | string
  marketValue?: number | string
  unrealizedPnl?: number | string
}

export const quantAccountApi = {
  /** 分页列表（默认一次拉 50 条，桌面端不做翻页） */
  list: (params?: { accountType?: string; status?: string; pageNum?: number; pageSize?: number }): Promise<ServerAccountPage> =>
    request
      .get(BASE, { params: { pageNum: 1, pageSize: 50, ...params } })
      .then((res: unknown) => {
        const page = unwrapApi<ServerAccountPage | ServerQuantAccount[]>(res)
        if (Array.isArray(page)) return { records: page, total: page.length }
        return { records: page?.records ?? [], total: page?.total ?? (page?.records?.length ?? 0) }
      }),

  create: (data: {
    accountName: string
    /** SIM=模拟台账 / LIVE=实盘 */
    accountType?: string
    channel?: string
    initialCapital?: number
    currency?: string
    brokerCredentialId?: number
  }): Promise<ServerQuantAccount> => request.post(BASE, data).then(unwrapApi<ServerQuantAccount>),

  update: (
    id: number,
    data: { accountName?: string; channel?: string; status?: string; remark?: string }
  ): Promise<ServerQuantAccount> => request.put(`${BASE}/${id}`, data).then(unwrapApi<ServerQuantAccount>),

  /** 销户（服务端要求无持仓；销户后不可再记账） */
  close: (id: number): Promise<ServerQuantAccount> => request.post(`${BASE}/${id}/close`).then(unwrapApi<ServerQuantAccount>),

  positions: (id: number): Promise<ServerAccountPosition[]> =>
    request.get(`${BASE}/${id}/positions`).then(unwrapApi<ServerAccountPosition[]>),

  /**
   * 按券商账号唯一键 ensure 云端台账账户（P0-2）。
   *
   * 本机 slot 账户在在线模式下必须走这里"认领"，而不是在云端再建一个户：
   * 同一 (broker, account_no, slot) 在云端只会有一行，多设备/网页端录入都落到同一账户。
   * 已有账户只更新名称，金额不动（云端台账才是权威）。
   */
  ensure: (data: {
    broker: string
    /** 券商资金账号原文：服务端只存掩码与哈希 */
    accountNo: string
    /** 券商席位/槽位；本机引擎的 slot 序号也走这里 */
    slot: string
    accountName?: string
    accountType?: 'SIM' | 'LIVE'
    channel?: string
    /** 仅首次建账时作为期初资金入账 */
    initialCapital?: number
    brokerCredentialId?: number
    originKind?: 'LOCAL' | 'CLOUD'
    originClientId?: string
  }): Promise<EnsureAccountResult> => request.post(`${BASE}/ensure`, data).then(unwrapApi<EnsureAccountResult>)
}
