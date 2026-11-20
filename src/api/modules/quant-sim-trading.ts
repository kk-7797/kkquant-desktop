/**
 * 模拟交易 API
 * 后端: SimTradingController (/quant/sim-trading)
 */
import request from '../base'

/** 模拟实例创建请求 */
export interface SimInstanceCreateRequest {
  strategyId: number
  initialCapital: number
  slippageMode?: string
  slippageValue?: number
  riskFreeRate?: number
}

/** 模拟实例视图 */
export interface SimInstanceVO {
  id: number
  instanceId: string
  strategyId: number
  initialCapital: number
  status: string
  startedAt: string
  stoppedAt: string
  lastHeartbeatAt: string | null
  lastErrorCode: string | null
  lastErrorMessage: string | null
  lastErrorAt: string | null
  lastLogTs: string | null
  errorStack: string | null
  channel: string
  slippageMode: string
  slippageValue: number
  riskFreeRate: number
  createTime: string
}

/** 模拟成交记录视图 */
export interface SimTradeRecordVO {
  id: number
  instanceId: string
  strategyId: number
  symbol: string
  buyPrice: number
  buyTime: string
  buySignalCode: string
  sellPrice: number
  sellTime: string
  sellSignalCode: string
  quantity: number
  holdingDuration: number
  returnRate: number
  pnlAmount: number
}

/** 模拟持仓视图 */
export interface SimPositionVO {
  id: number
  instanceId: string
  symbol: string
  quantity: number
  costPrice: number
  openedAt: string
  lastAddedAt: string
  openSignalCode: string
}

/** 模拟绩效视图 */
export interface SimPerformanceVO {
  id: number
  strategyId: number
  totalClosedTrades: number
  totalPnlAmount: number
  returnRate: number
  winRatio: number
  maxDrawdown: number
  sharpeRatio: number | null
  annualizedReturn: number | null
  avgHoldingDuration: number
  equityCurve: string
  statisticTime: string
}

/** 创建模拟实例 */
export const createInstance = (data: SimInstanceCreateRequest) =>
  request.post('/quant/sim-trading/instance', data)

/** 启动实例 */
export const startInstance = (instanceId: string) =>
  request.post(`/quant/sim-trading/instance/${instanceId}/start`)

/** 暂停实例 */
export const pauseInstance = (instanceId: string) =>
  request.post(`/quant/sim-trading/instance/${instanceId}/pause`)

/** 恢复实例 */
export const resumeInstance = (instanceId: string) =>
  request.post(`/quant/sim-trading/instance/${instanceId}/resume`)

/** 停止实例 */
export const stopInstance = (instanceId: string) =>
  request.post(`/quant/sim-trading/instance/${instanceId}/stop`)

/** 实例列表（分页 + 过滤） */
export const listInstances = (params: { strategyId?: number; status?: string; pageNum?: number; pageSize?: number }) =>
  request.get('/quant/sim-trading/instance', { params })

/** 实例详情 */
export const getInstanceDetail = (instanceId: string) =>
  request.get(`/quant/sim-trading/instance/${instanceId}`)

/** 成交记录查询（分页） */
export const queryTradeRecords = (params: {
  strategyId?: number
  instanceId?: string
  symbol?: string
  startTime?: string
  endTime?: string
  pageNum?: number
  pageSize?: number
}) =>
  request.get('/quant/sim-trading/trade-record', { params })

/** 持仓查询 */
/** 持仓查询（不传 instanceId 时查询全部实例持仓） */
export const queryPositions = (instanceId?: string) =>
  request.get('/quant/sim-trading/position', { params: instanceId ? { instanceId } : undefined })

/** 绩效查询 */
export const queryPerformance = (strategyId: number, params?: { startTime?: string; endTime?: string }) =>
  request.get(`/quant/sim-trading/performance/${strategyId}`, { params })

/** 绩效汇总 */
export const queryPerformanceSummary = (strategyId: number) =>
  request.get(`/quant/sim-trading/performance/${strategyId}/summary`)
/** 策略运行日志（信号记录）视图 */
export interface SimSignalLogVO {
  signalId: number
  signalCode: string
  instanceId: string
  strategyId: number
  ts: number
  tradeDate: string
  symbol: string
  direction: string
  price: number
  volume: number
  signalJson: string
}

/** 查询实例策略运行日志（信号记录，分页） */
export const querySignalLogs = (instanceId: string, params: {
  direction?: string
  symbol?: string
  pageNum?: number
  pageSize?: number
}) =>
  request.get(`/quant/sim-trading/signal-log/${instanceId}`, { params })
/** 运行日志条目 */
export interface RuntimeLogEntry {
  id: number | null
  engineLogId: number | null
  ts: string | null
  level: string
  logger: string | null
  message: string
  traceId: string | null
  stack: string | null
  source: string
}

/** 运行日志查询结果 */
export interface RuntimeLogResult {
  logs: RuntimeLogEntry[]
  total: number
  engineOnline: boolean
  engineStatus: string
  persistedCount: number
  engineCount: number
}

/** 查询实例运行日志（合并持久化 + quant-engine 内存） */
export const queryRuntimeLogs = (instanceId: string, params: {
  level?: string
  limit?: number
}) =>
  request.get(`/quant/sim-trading/instance/${instanceId}/runtime-logs`, { params })

/** 诊断日志通道 */
export const diagnoseChannel = (instanceId: string) =>
  request.get(`/quant/sim-trading/instance/${instanceId}/diagnose`)