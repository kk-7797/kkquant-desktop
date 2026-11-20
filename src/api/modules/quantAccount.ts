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
    request.get(`${BASE}/${id}/positions`).then(unwrapApi<ServerAccountPosition[]>)
}
