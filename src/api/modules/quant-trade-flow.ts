/**
 * 交易流水 API（只读审计视图）
 * 后端: TradeFlowController (/quant/trade-flow)
 */
import request from '../base'
import type { AxiosResponse } from 'axios'

/** 委托流水记录 */
export interface OrderLogRecord {
  id: number
  orderLogId: string
  signalId?: string
  instanceId?: string
  strategyId?: number
  symbol: string
  action: string
  orderType?: string
  price?: number | string
  quantity?: number | string
  filledPrice?: number | string
  filledQuantity?: number | string
  status?: string
  /** 券商通道（真实 BrokerAdapter 名称，如 relay/demo/futu）：下单链路记录，用于审计展示 */
  channel?: string
  /** 资金账户 quant_account.id（补传回执会带上；为空表示未绑定账户） */
  accountId?: number
  /** 账户性质 SIM / LIVE / UNCLASSIFIED（冗余自 quant_account；未知值不再算实盘） */
  accountType?: string
  createTime?: string
}

/** 成交回报记录 */
export interface FillLogRecord {
  id: number
  fillId: string
  signalId?: string
  instanceId?: string
  orderLogId?: string
  clientOrderId?: string
  relayOrderId?: string
  channelOrderId?: string
  symbol: string
  action: string
  fillPrice?: number | string
  fillQuantity?: number | string
  fillTime?: string
  commission?: number | string
  /** 成交通道（从委托流水冗余；此前本表无此列，只能 join 才知道模拟/实盘） */
  channel?: string
  accountId?: number
  accountType?: string
}

export interface TradeFlowListResp<T> {
  records: T[]
  total: number
  size: number
  current: number
  pages: number
}

export interface TradeFlowQuery {
  instanceId?: string
  symbol?: string
  action?: string
  orderLogId?: string
  /** 资金账户过滤 */
  accountId?: number
  /** 市场口径：SIM / LIVE / UNCLASSIFIED；缺省 ALL（不过滤） */
  market?: 'SIM' | 'LIVE' | 'UNCLASSIFIED' | ''
  startTime?: string
  endTime?: string
  pageNum?: number
  pageSize?: number
}

/** 委托流水列表（分页，按当前用户隔离） */
export const listOrderLogs = (params: TradeFlowQuery): Promise<AxiosResponse> =>
  request.get('/quant/trade-flow/order/list', { params })

/** 成交记录列表（分页，租户内可见，可按 orderLogId 收敛） */
export const listFillLogs = (params: TradeFlowQuery): Promise<AxiosResponse> =>
  request.get('/quant/trade-flow/fill/list', { params })
