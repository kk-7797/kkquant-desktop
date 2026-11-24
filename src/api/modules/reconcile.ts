/**
 * 日终对账 API（P1，服务端 /quant/reconcile）
 *
 * 对账只产出差异记录，不改任何台账数据：资金与持仓的权威在撮合发生地，
 * 云端台账与它的口径差是常态，界面要做的是"让差异可见"，而不是自动抹平。
 */
import request from '../base'
import { unwrapApi } from '@/utils/api-response'

const BASE = '/quant/reconcile'

export interface ReconcileDiff {
  id: number
  tradeDate?: string
  /** FILL_MISSING / ACCOUNT_UNRESOLVED / ASSET_UNBALANCED / CASH_DRIFT / POSITION_DRIFT */
  checkType?: string
  /** WARN=需处理 / INFO=仅记录 */
  severity?: string
  accountId?: number
  refId?: string
  symbol?: string
  cloudValue?: string
  localValue?: string
  delta?: number | string
  detail?: string
  /** OPEN / ACK */
  status?: string
  ackBy?: string
  ackTime?: string
  updateTime?: string
}

export interface ReconcileRunResult {
  tradeDate?: string
  checked?: number
  created?: number
  updated?: number
  reopened?: number
  open?: number
  warnOpen?: number
}

export const reconcileApi = {
  /** 跑一次对账（默认当天）；只写差异记录，不动台账 */
  run: (tradeDate?: string): Promise<ReconcileRunResult> =>
    request
      .post(BASE + '/run', null, { params: tradeDate ? { tradeDate } : {} })
      .then(unwrapApi<ReconcileRunResult>),

  diffs: (params?: {
    tradeDate?: string
    status?: string
    severity?: string
    limit?: number
  }): Promise<ReconcileDiff[]> =>
    request.get(BASE + '/diffs', { params: { limit: 50, ...params } }).then(unwrapApi<ReconcileDiff[]>),

  /** 确认已知晓：只标状态，明细再次变化会自动重开 */
  ack: (id: number): Promise<unknown> => request.post(`${BASE}/diffs/${id}/ack`).then(unwrapApi<unknown>)
}
