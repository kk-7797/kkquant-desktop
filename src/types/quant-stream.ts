/**
 * 量化交易实时流类型定义
 * 对应后端 SSE / WebSocket 推送事件
 * 协议来源：量化设计文档 §3.3 中间事件契约 + §4.1/§4.2 流程定义
 */

/** 流连接状态 */
export type QuantStreamStatus = 'idle' | 'connecting' | 'connected' | 'reconnecting' | 'error' | 'closed'

/** 实例运行状态 */
export type InstanceStatus = 'INIT' | 'RUNNING' | 'STOPPED' | 'ERROR' | 'PAUSED'

/** 订单状态 */
export type OrderStatus = 'PENDING' | 'FILLED' | 'PARTIAL' | 'REJECTED' | 'CANCELLED'

/** 信号动作 */
export type SignalAction = 'BUY' | 'SELL' | 'HOLD'

/** 回测任务状态 */
export type BacktestStatus = 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED'

/** ==================== 基础事件 envelope ==================== */

/**
 * SSE 事件 envelope，所有量化事件均遵循此结构
 */
export interface QuantStreamEvent<T = unknown> {
  /** 事件类型，见 EVENT_TYPES */
  event: string
  /** 事件数据载荷 */
  data: T
  /** 事件时间戳（毫秒） */
  ts: number
  /** 追踪 ID（全链路追踪） */
  traceId?: string
}

/** ==================== 回测相关事件 ==================== */

/**
 * 回测进度更新
 * 对应设计文档 §4.1 回测流程中的流式进度推送
 */
export interface BacktestProgressPayload {
  taskId: number
  status: BacktestStatus
  /** 已处理 bar 数量 */
  processed: number
  /** 总 bar 数量 */
  total: number
  /** 进度百分比（0~100） */
  progress: number
  /** 当前处理的时间点 */
  currentTs?: number
  /** 预估剩余秒数 */
  estimatedRemainingSeconds?: number
  /** 消息 */
  message?: string
}

/**
 * 回测信号推送（实时信号，边回测边看到）
 * 对应设计文档 §2.3 信号输出监控 + §3.2 Signal 子结构
 */
export interface BacktestSignalPayload {
  signalId: string
  taskId: number
  ts: number
  symbol: string
  action: SignalAction
  price?: number
  quantity?: number
  confidence?: number
  reason?: string
  /** 信号生成时累计收益率（可选，用于实时展示） */
  runningReturn?: number
}

/**
 * 回测完成事件（final）
 * 对应设计文档 §4.1 步骤5：Python 将结果返回给 Java
 */
export interface BacktestCompletePayload {
  taskId: number
  status: 'DONE' | 'FAILED'
  traceId: string
  /** 绩效指标（JSON 字符串，解析后为 BacktestMetrics） */
  metricsJson?: string
  /** 净值曲线（JSON 字符串） */
  equityJson?: string
  /** 真实成交清单（JSON 字符串，[{signal_id, symbol, action, fill_price, fill_qty, fill_ts, date}]） */
  fillsJson?: string
  /** 失败原因 */
  failReason?: string
  /** 完成时间 */
  finishAt?: string
}

/**
 * 回测绩效指标（解析 metricsJson 得到）
 * 对应设计文档 §3.2 标准输出契约
 */
export interface BacktestMetrics {
  totalReturn: number        // 累计收益率（小数，如 0.15 表示 15%）
  annualReturn: number       // 年化收益率
  sharpeRatio: number        // 夏普比率
  maxDrawdown: number        // 最大回撤（小数）
  winRate: number            // 胜率（0~1）
  profitFactor: number        // 盈亏比
  calmarRatio: number        // 卡尔马比率
  totalTrades: number        // round-trip 完整交易数（配对买卖次数）
  signalCount?: number       // 策略 emit 的原始信号总数
  fillCount?: number         // 实际撮合成交数（BUY/SELL 成功数）
  avgHoldingDays?: number     // 平均持仓天数
  avgProfit?: number          // 平均盈利
  avgLoss?: number            // 平均亏损
  // 账户快照
  initialCapital?: number    // 初始资金
  finalCash?: number         // 最终现金余额
  positionsValue?: number    // 最终持仓市值
  finalEquity?: number       // 最终账户总市值
  profit?: number            // 净盈亏（finalEquity - initialCapital）
}

/**
 * 净值曲线数据点
 */
export interface EquityPoint {
  date: string
  equity: number
  benchmark?: number
  nav?: number  // 归一化净值
}

/** ==================== 实盘相关事件 ==================== */

/**
 * 行情 bar 推送（market:bar）
 * Python MarketFeeder 产出新 bar → gRPC StreamFrame.bar → Java SSE market:bar → 前端增量更新 K 线
 */
export interface MarketBarPayload {
  instanceId: string
  symbol: string
  freq: string
  open: string
  high: string
  low: string
  close: string
  volume: string
  ts: number
  date: string
  source: string
}

/**
 * 实盘信号推送
 * 对应设计文档 §4.2 实盘交易流程
 */
export interface RealtimeSignalPayload {
  signalId: string
  instanceId: string
  ts: number
  symbol: string
  action: SignalAction
  price?: number
  quantity?: number
  confidence?: number
  reason?: string
  /** 策略 ID */
  strategyId?: number
  /** 策略名称（监控页信号归因用，启动时载入） */
  strategyName?: string
  /** 策略版本 */
  version?: string
  /** 账户 ID */
  accountId?: string
  /**
   * 风控决策结果
   * PASS: 风控通过，等待成交回报
   * REJECT: 风控拒绝
   * MANUAL: 转人工处理
   */
  riskDecision?: 'PASS' | 'REJECT' | 'MANUAL'
  riskReason?: string
  /** 信号有效期（毫秒时间戳），超时由 Java 自动作废 */
  expiresAt?: number
}

/**
 * 实例运行状态变更
 * 对应设计文档 §2.4 策略部署与实盘运行
 */
export interface InstanceStatusPayload {
  instanceId: string
  strategyId: number
  strategyName: string
  version: string
  status: InstanceStatus
  /** 账户 ID */
  accountId?: string
  /** 交易渠道（券商）名称：启动时选定的 BrokerAdapter 名称（relay/demo/futu…），用于展示实例所属券商通道 */
  brokerName?: string
  /** 最近处理的 bar 时间 */
  lastBarTs?: number
  /** 启动时间 */
  startedAt?: string
  /** 停止时间 */
  stoppedAt?: string
  /** 虚拟持仓快照 */
  positions?: PositionSnapshot[]
  /** 消息（如 ERROR 时的错误描述） */
  message?: string
}

/**
 * 实例心跳
 * 对应设计文档 §3.3 运行状态上报
 */
export interface InstanceHeartbeatPayload {
  instanceId: string
  /** 最近处理的 bar 时间 */
  lastBarTs: number
  /** CPU 使用率（0~1） */
  cpu: number
  /** 内存使用率（0~1） */
  mem: number
  /** 单轮计算耗时（毫秒） */
  latencyMs: number
  /** 今日累计下单数 */
  orderCount?: number
  /** 今日累计信号数 */
  signalCount?: number
  ts: number
}

/**
 * 虚拟持仓快照
 */
export interface PositionSnapshot {
  symbol: string
  quantity: number
  available: number
  cost: number
  /** 持仓市值 */
  marketValue: number
  /** 持仓盈亏 */
  pnl: number
  /** 持仓盈亏率（%） */
  pnlRate: number
}

/**
 * 成交回报
 * 对应设计文档 §3.3 on_order_filled 回调
 */
export interface OrderFilledPayload {
  signalId: string
  /** 历史字段（relay 通道命名）。Phase D 起后端双写，优先读 channelOrderId */
  relayOrderId: string
  /** 通道委托号（通道无关命名，Phase D 起与 relayOrderId 双写） */
  channelOrderId?: string
  instanceId: string
  /** 实际成交价 */
  fillPrice: number
  /** 实际成交量 */
  fillQty: number
  /** 成交时间 */
  fillTs: number
  status: OrderStatus
  /** 拒绝原因（仅 REJECTED 时有值） */
  rejectReason?: string
}

/** ==================== 统一错误事件 ==================== */

/**
 * 错误事件（error 事件）
 */
export interface QuantStreamErrorPayload {
  code: string
  message: string
  /** 关联任务 ID（可选） */
  taskId?: number
  /** 关联实例 ID（可选） */
  instanceId?: string
  stack?: string
}

/** ==================== 连接状态变更事件 ==================== */

/**
 * 连接建立事件（connected 事件）
 */
export interface QuantConnectedPayload {
  sessionId: string
  ts: number
  /** 支持的事件类型列表 */
  supportedEvents: string[]
}

/** ==================== 事件类型常量 ==================== */

export const QUANT_EVENT_TYPES = {
  // 回测事件
  BACKTEST_PROGRESS: 'backtest:progress',
  BACKTEST_SIGNAL: 'backtest:signal',
  BACKTEST_COMPLETE: 'backtest:complete',
  BACKTEST_ERROR: 'backtest:error',

  // 实盘事件
  REALTIME_SIGNAL: 'realtime:signal',
  INSTANCE_STATUS: 'instance:status',
  INSTANCE_HEARTBEAT: 'instance:heartbeat',
  REALTIME_TRACE: 'realtime:trace',
  REALTIMETEST_STATUS: 'realtimetest:status',
  MARKET_BAR: 'market:bar',
  DATASOURCE_HEALTH: 'datasource:health',

  // 订单事件
  ORDER_FILLED: 'order:filled',
  ORDER_REJECTED: 'order:rejected',

  // 系统事件
  CONNECTED: 'connected',
  ERROR: 'error',
  HEARTBEAT: 'heartbeat',
} as const

export type QuantEventType = typeof QUANT_EVENT_TYPES[keyof typeof QUANT_EVENT_TYPES]

/** ==================== handler 类型 ==================== */

export type BacktestProgressHandler = (payload: BacktestProgressPayload) => void
export type BacktestSignalHandler = (payload: BacktestSignalPayload) => void
export type BacktestCompleteHandler = (payload: BacktestCompletePayload) => void
export type RealtimeSignalHandler = (payload: RealtimeSignalPayload) => void
export type InstanceStatusHandler = (payload: InstanceStatusPayload) => void
export type InstanceHeartbeatHandler = (payload: InstanceHeartbeatPayload) => void
export type OrderFilledHandler = (payload: OrderFilledPayload) => void
export type MarketBarHandler = (payload: MarketBarPayload) => void

export interface DataSourceHealthPayload {
  total: number
  healthy: number
  unhealthy: number
  unhealthyList: Array<{
    sourceId: number
    sourceName: string
    errorMsg: string
    ts: number
  }>
  ts: number
}
export type DataSourceHealthHandler = (payload: DataSourceHealthPayload) => void
export type StreamErrorHandler = (payload: QuantStreamErrorPayload) => void
export type ConnectedHandler = (payload: QuantConnectedPayload) => void
