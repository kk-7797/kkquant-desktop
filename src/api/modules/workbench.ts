/**
 * 工作台数据（实时，不掺回测）
 *
 * - 净值曲线：`/quant/monitor/equity-curve`（风控服务，按 SIM/LIVE 返回真实成交流水聚合的净值）
 * - 委托分布 / 最近委托流：`/quant/workbench/*`（交易服务的委托流水）
 *
 * 与 Workbench 原有的"最近一次成功回测净值"严格分开：那是假设，这里是事实。
 */
import request from '../base'

const WB = '/quant/workbench'
const MON = '/quant/monitor'

export interface CurvePoint {
  date: string
  nav: number
}

export interface EquityCurveMetrics {
  cumReturn?: number
  maxDrawdown?: number
  pointCount?: number
  volatility?: number
  sharpe?: number
}

export interface EquityCurve {
  hasData?: boolean
  source?: string
  baseCapital?: number
  tradeCount?: number
  startDate?: string
  endDate?: string
  points?: CurvePoint[]
  baseline?: CurvePoint[]
  metrics?: EquityCurveMetrics
  note?: string
}

export interface DistBucket {
  symbol?: string
  strategyId?: number | null
  strategyName?: string
  channel?: string
  kind?: string
  count?: number
  buyCount?: number
  sellCount?: number
  amount?: number | string
  buyAmount?: number | string
  sellAmount?: number | string
}

export interface OrderDist {
  days?: number
  fromDate?: string
  toDate?: string
  total?: number
  buyCount?: number
  sellCount?: number
  buyAmount?: number
  sellAmount?: number
  bySymbol?: DistBucket[]
  byStrategy?: DistBucket[]
  byChannel?: DistBucket[]
  updatedAt?: string
}

export interface TapeItem {
  id: number
  time?: string
  date?: string
  strategyId?: number | null
  strategyName?: string
  symbol?: string
  action?: string
  quantity?: string
  price?: number
  status?: string
  channel?: string
  kind?: string
}

export interface Tape {
  mode?: string
  items?: TapeItem[]
  updatedAt?: string
}

function unwrap<T>(body: unknown): T {
  const r = body as { data?: T } | T
  return ((r as { data?: T })?.data ?? r) as T
}

/** 真实净值曲线（SIM/LIVE）：无成交流水时后端会降级到最近回测基准，source 字段标明来源 */
export const getEquityCurve = (mode?: 'SIM' | 'LIVE'): Promise<EquityCurve> =>
  request
    .get(MON + '/equity-curve', { params: mode ? { mode } : {} })
    .then((r) => unwrap<EquityCurve>(r))

/** 委托分布：最近 N 日按标的/策略/通道；mode 与视图一致，避免模拟视图混进实盘单 */
export const getOrderDist = (params?: {
  days?: number
  limit?: number
  mode?: 'SIM' | 'LIVE' | 'ALL'
}): Promise<OrderDist> =>
  request.get(WB + '/order-dist', { params: { days: 1, limit: 8, ...params } }).then((r) => unwrap<OrderDist>(r))

/** 最近委托流（跑马灯）：mode=SIM/LIVE/ALL */
export const getTape = (params?: { limit?: number; mode?: string }): Promise<Tape> =>
  request.get(WB + '/tape', { params: { limit: 20, ...params } }).then((r) => unwrap<Tape>(r))
