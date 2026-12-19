/**
 * 量化交易 API
 * 后端: kk-quant 模块
 * - StrategyController (/quant/strategy)
 * - BacktestController (/quant/backtest)
 * - CompareController (/quant/compare)
 * - EvalController (/quant/eval)
 */
import request from '../base'

// ==================== 策略管理 ====================

export interface QuantStrategy {
  strategyId?: number
  strategyName?: string
  strategyCode?: string
  strategyType?: string
  market?: string
  symbolScope?: string
  frequency?: string
  riskLevel?: string
  description?: string
  strategySource?: string
  strategyJson?: string
  paramsSchema?: string
  pythonClass?: string
  status?: string  // DRAFT / PUBLISHED / DEPRECATED
  currentVersion?: string
  /** 在跑策略实例数（后端 StrategyService 列表/详情回填的实时聚合） */
  runningInstanceCount?: number
  /** 最近一条 DONE 回测总收益率（比率，0.12 = 12%；无数据为 null/undefined） */
  lastBacktestReturn?: number | null
  /** 最近一条 DONE 回测夏普比率 */
  lastBacktestSharpe?: number | null
  /** 最近一条 DONE 回测最大回撤（比率，0.08 = 8%） */
  lastBacktestMaxDrawdown?: number | null
  createBy?: string
  createTime?: string
  updateBy?: string
  updateTime?: string
  remark?: string
  /** 来源客户端对象 id（桌面端本机策略 id）；云端据此 upsert，重复转存不新建 */
  originClientId?: string
  /** 转存时的本机修订号（本机 version） */
  originRev?: number
}

export const getStrategyList = (
  params: { pageNum?: number; pageSize?: number; name?: string; status?: string },
  timeoutMs?: number
) =>
  request.get('/quant/strategy/list', { params, ...(timeoutMs ? { timeout: timeoutMs } : {}) })

export const getStrategy = (strategyId: number) =>
  request.get(`/quant/strategy/${strategyId}`)

export const addStrategy = (data: Partial<QuantStrategy>) =>
  request.post('/quant/strategy', data)

export const updateStrategy = (data: Partial<QuantStrategy>) =>
  request.put('/quant/strategy', data)

export const deleteStrategy = (strategyId: number) =>
  request.delete(`/quant/strategy/${strategyId}`)

export const publishStrategy = (strategyId: number) =>
  request.put(`/quant/strategy/publish/${strategyId}`)

export const deprecateStrategy = (strategyId: number) =>
  request.put(`/quant/strategy/deprecate/${strategyId}`)

/** 复制策略：后端生成当前用户名下 DRAFT/v1 副本，返回新 strategyId */
export const cloneStrategy = (strategyId: number) =>
  request.post(`/quant/strategy/${strategyId}/clone`)

/** 策略版本快照（列表不含源码/节点/参数大字段，详情接口才返回） */
export interface QuantStrategyVersion {
  id: number
  strategyId: number
  versionNo: number
  action: string
  status?: string
  strategyName?: string
  strategyCode?: string
  strategyType?: string
  market?: string
  symbolScope?: string
  frequency?: string
  riskLevel?: string
  pythonClass?: string
  description?: string
  allowLimitUpBuy?: number
  currentVersion?: string
  changeSummary?: string
  operatorUserId?: number
  createTime?: string
  strategySource?: string
  strategyJson?: string
  paramsSchema?: string
}

/** 策略版本历史列表（倒序，最新在前） */
export const getStrategyVersions = (strategyId: number) =>
  request.get(`/quant/strategy/${strategyId}/versions`)

/** 单个策略版本快照详情（含源码/节点 JSON/参数结构） */
export const getStrategyVersion = (strategyId: number, versionId: number) =>
  request.get(`/quant/strategy/${strategyId}/versions/${versionId}`)

// ==================== 本地成交回执补传 ====================

/** 单机模式成交回执条目（与 quant-desk outbox payload 对齐） */
export interface LocalOrderReceipt {
  entryId: string
  clientOrderId: string
  eventType?: string
  symbol: string
  side: string
  quantity: number
  price?: number
  status?: string
  channel?: string
  /** 资金账户业务号（quant_account.account_no，云端内部编号），云端据此归到具体账户 */
  accountNo?: string
  /**
   * 云端账户 id（P0-3）：本机 slot 认领后拿到的 quant_account.id，优先级高于 accountNo。
   * 本机账户的券商账号原文和云端内部编号本来就对不上，靠 id 才能真正归账。
   */
  cloudAccountId?: number
  /** 账户性质 SIM / LIVE（本机桌面端真实券商账户为 LIVE） */
  accountType?: string
  /** 执行模式 PAPER / BROKER（paper 不进补传队列，正常只有 BROKER） */
  execMode?: string
  /** 本机账户 slot（排查用，不参与云端记账） */
  accountSlot?: number
  adviceId?: string
  placedAt?: string
  /** 真实成交/成交查询时间（truth_as_of）；缺省才退回 placedAt */
  filledAt?: string
  fillPrice?: number
  fillQuantity?: number
}

/**
 * 批量补传单机成交到 Java 账本。走登录态（base.ts 拦截器注入 Bearer token +
 * X-Tenant-Id），服务端从会话派生 tenant/user，不信任请求体归属。
 * 返回 data.accepted 是成功入库的 entryId，前端据此回 ack 本地 outbox。
 */
export const syncLocalOrderReceipts = (items: LocalOrderReceipt[]) =>
  request.post('/quant/order-receipt/sync', items)

// ==================== 回测任务 ====================

export interface QuantBacktestTask {
  taskId?: number
  strategyId?: number
  strategyVersion?: string
  startDate?: string
  endDate?: string
  initialCapital?: number
  status?: string  // QUEUED / RUNNING / DONE / FAILED
  resultMetrics?: string
  equityCurve?: string
  signalSummary?: string
  failReason?: string
  traceId?: string
  finishAt?: string
  createBy?: string
  createTime?: string
  remark?: string
}

export const getBacktestList = (params: { pageNum?: number; pageSize?: number; strategyId?: number; status?: string }) =>
  request.get('/quant/backtest/list', { params })

export const getBacktest = (taskId: number) =>
  request.get(`/quant/backtest/${taskId}`)

export const submitBacktest = (data: {
  strategyId: number
  startDate: string
  endDate: string
  initialCapital?: number
  commission?: number
  slippage?: number
  benchmark?: string
}) =>
  request.post('/quant/backtest/submit', data)

export const getBacktestSignals = (taskId: number) =>
  request.get(`/quant/backtest/${taskId}/signals`)

export const getBacktestEquity = (taskId: number) =>
  request.get(`/quant/backtest/${taskId}/equity`)

/** 在线参数网格扫描（云端 gRPC 引擎）：只回整张网格，不排序/不标最优 */
export interface BacktestSweepCell {
  params: Record<string, number>
  status: 'ok' | 'invalid' | 'error'
  reason?: string | null
  return_pct?: number | null
  max_drawdown_pct?: number | null
  sharpe_ratio?: number | null
  win_rate?: number | null
  final_value?: number | null
}

export interface BacktestSweepSummary {
  cells: number
  ok: number
  invalid: number
  error: number
  positive_share: number | null
  return_min: number | null
  return_max: number | null
  complete: boolean
}

export interface BacktestSweepResult {
  jobId: number
  strategyId: number
  strategyName?: string
  strategyVersion?: string
  count: number
  grid: Record<string, number[]>
  cells: BacktestSweepCell[]
  summary: BacktestSweepSummary
  note?: string
}

export interface BacktestSweepJob {
  jobId: number
  strategyId: number
  status: 'QUEUED' | 'RUNNING' | 'DONE' | 'FAILED' | string
  totalCells: number
  completedCells: number
  errorMessage?: string | null
  /** DONE 后为 BacktestSweepResult 的 JSON 字符串 */
  resultJson?: string | null
  startTime?: string | null
  finishTime?: string | null
}

export interface BacktestSweepReq {
  strategyId: number
  startDate: string
  endDate: string
  initialCapital?: number
  commission?: number
  slippage?: number
  benchmark?: string
  /** 参数网格：{参数名: [数值取值...]}，展开后最多 20 格 */
  grid: Record<string, number[]>
  /** 可选基线参数覆盖（不传则沿用策略 paramsSchema 默认值） */
  baseParams?: Record<string, unknown>
  maxCells?: number
}

export const startBacktestSweep = (data: BacktestSweepReq) =>
  request.post('/quant/backtest/sweep', data)

export const getBacktestSweep = (jobId: number) =>
  request.get(`/quant/backtest/sweep/${jobId}`)

// ==================== Phase 2: 向量化回测（B7） ====================

export const vectorizedBacktest = (data: {
  bars: Array<{ date?: string; close: number; open?: number; high?: number; low?: number; volume?: number }>
  signals: Array<{ position: number }>
  initial_capital?: number
  commission_rate?: number
  slippage_rate?: number
  benchmark?: number[]
}) => request.post('/quant/backtest/vectorized', data)

// ==================== Phase 2: LLM 辅助回测（B8） ====================

export interface LlmBacktestReq {
  prompt: string
  suggestedStrategyName?: string
  strategyTypeHint?: string
  marketHint?: string
  symbolScopeHint?: string
  frequencyHint?: string
  startDate?: string
  endDate?: string
  initialCapital?: number
  benchmark?: string
  symbol?: string
  frequency?: string
}

export interface LlmBacktestResult {
  success: boolean
  error?: string
  strategyName?: string
  sourceCode?: string
  pythonClass?: string
  reasoning?: string
  groundingRounds?: number
  groundingPassed?: boolean
  groundingDetails?: string[]
  backtestTaskId?: number
  metrics?: {
    totalReturn?: number
    annualReturn?: number
    sharpe?: number
    maxDrawdown?: number
    winRate?: number
    signalCount?: number
  }
}

export const llmAssistedBacktest = (data: LlmBacktestReq) =>
  request.post('/quant/backtest/llm-assisted', data)

// ==================== 回测对比 ====================

export interface QuantCompareTask {
  compareId?: number
  compareName?: string
  taskIds?: string
  compareType?: string  // SAME_STRATEGY / CROSS_STRATEGY
  resultSummary?: string
  createBy?: string
  createTime?: string
  remark?: string
}

export const getCompareList = (params: { pageNum?: number; pageSize?: number }) =>
  request.get('/quant/compare/list', { params })

export const getCompareDetail = (compareId: number) =>
  request.get(`/quant/compare/${compareId}`)

export const submitCompare = (data: { compareName: string; taskIds: number[]; compareType?: string }) =>
  request.post('/quant/compare/submit', data)

// ==================== 考核评分 ====================

export interface EvalRule {
  ruleId?: number
  ruleCode?: string
  ruleName?: string
  weight?: number
  params?: string
  scope?: string  // GLOBAL / STRATEGY
  refId?: number
  enabled?: number
  createTime?: string
}

export interface EvalResult {
  resultId?: number
  taskId?: number
  strategyId?: number
  strategyVersion?: string
  dimensions?: string
  totalScore?: number
  grade?: string  // A / B / C / D
  suggestions?: string
  evalAt?: string
}

export const getEvalTask = (params: { pageNum?: number; pageSize?: number; taskId?: number }) =>
  params.taskId
    ? request.get(`/quant/eval/task/${params.taskId}`)
    : request.get('/quant/eval/tasks', { params })

export const getEvalRules = () =>
  request.get('/quant/eval/rules')

export const getEvalRanking = (params: { pageNum?: number; pageSize?: number }) =>
  request.get('/quant/eval/ranking', { params })

export const reEval = (taskId: number) =>
  request.post(`/quant/eval/re-eval/${taskId}`)
// ==================== 实盘实例 ====================

/**
 * 实盘策略实例
 * 对齐后端 com.kk.quant.domain.entity.QuantInstance
 * 注意：/quant/instance/list 返回 R<List<QuantInstance>>（纯数组，非分页），
 * 且不返回 strategyName（需按 strategyId 自行补全）。
 */
export interface QuantInstance {
  id?: number
  instanceId?: string
  strategyId?: number
  /** 策略版本 */
  strategyVersion?: string
  /** 账户 ID（中继 device_id） */
  accountId?: string
  /** 初始资金 */
  initialCapital?: number
  /** 状态：INIT / RUNNING / PAUSED / STOPPED / ERROR */
  status?: string
  /** 最近处理的 bar 时间戳（毫秒） */
  lastBarTs?: number
  startedAt?: string
  stoppedAt?: string
  /** 虚拟持仓快照 JSON 字符串 */
  positionsSnapshot?: string
  /** 状态消息（ERROR 时的错误描述） */
  message?: string
  traceId?: string
  createTime?: string
  updateTime?: string
  // ---- 兼容旧字段（部分视图/早期后端返回） ----
  strategyName?: string
  statusText?: string
  statusType?: string
  lastHeartbeat?: string
  positions?: string
  remark?: string
}

export const getInstanceList = (params?: { pageNum?: number; pageSize?: number; status?: string }) =>
  request.get('/quant/instance/list', { params })

/**
 * 实例运行状态快照（P0 加固 2.4）：含 market_state 行情流状态，
 * 交易员端据此显示"行情降级/恢复中"提示。对应后端 RealtimeController.stateList。
 */
export interface QuantInstanceState {
  instanceId?: string
  status?: string
  marketState?: string  // streaming / silent / reconnecting / degraded / recovering / halted_manual
  lastHeartbeatTs?: number
  lastBarTs?: number
  message?: string
  restartCount?: number
}

export const getInstanceStateList = () =>
  request.get('/quant/instance/state/list')

export const startInstance = (data: {
  strategyId?: number
  instanceId?: string
  accountId?: string
  initialCapital?: number
  remark?: string
  brokerCredentialId?: number
  brokerName?: string
  /** 闸门 5 本机绑定：券商标识、资金账号、槽位、绑定 ID，四项必须同时提供 */
  broker?: string
  accountNo?: string
  slot?: string
  accountBindingId?: string
}) =>
  request.post('/quant/instance/start', data)

export const resumeInstance = (instanceId: string) =>
  request.post(`/quant/instance/${instanceId}/start`)

export const stopInstance = (instanceId: string) =>
  request.post(`/quant/instance/${instanceId}/stop`)

export const pauseInstance = (instanceId: string) =>
  request.post(`/quant/instance/${instanceId}/pause`)

export const deleteInstance = (instanceId: string) =>
  request.delete(`/quant/instance/${instanceId}`)

// ==================== 量化开发工作台（DevStudio） ====================
// 对应后端 DevStudioController (/quant/devstudio) - 4 步式研发闭环

export interface DevStudioStrategySaveReq {
  strategyId?: number
  strategyName?: string
  strategyCode?: string
  strategyType?: string
  market?: string
  symbolScope?: string
  frequency?: string
  riskLevel?: string
  description?: string
  strategySource?: string
  pythonClass?: string
  paramsSchema?: string
  currentVersion?: string
  /** 仓位比例（%），页面可自由调整，由风控层兜底兜底 */
  positionRatio?: number
}

export interface DevStudioBacktestReq {
  strategyId: number
  startDate: string
  endDate: string
  initialCapital?: number
  marketDataJson?: string
  commission?: number
  slippage?: number
  benchmark?: string
  note?: string
}

export interface SelfCheckResult {
  key: string
  title: string
  passed: boolean
  message?: string
}

export interface SelfCheckResp {
  results: SelfCheckResult[]
  passed: boolean
}

export interface CompileResp {
  ok: boolean
  className?: string
  error?: string
}

export interface EngineHealth {
  status?: string
  registered?: string[]
  grpc_alive?: boolean
  [k: string]: unknown
}

/** 步骤1+2：保存策略基本信息与源码 */
export const saveDevStrategy = (data: DevStudioStrategySaveReq) =>
  request.post('/quant/devstudio/strategy/save', data)

/** 检查策略编码是否已存在（blur 实时校验） */
export const checkStrategyCode = (code: string) =>
  request.get('/quant/devstudio/strategy/check-code', { params: { code } })

/** 步骤2：策略自检（语法/继承/方法/风控/数据引用） */
export const selfCheckStrategy = (source: string) =>
  request.post('/quant/devstudio/self-check', { source })

/** 步骤2：策略编译（注册到 Python 运行时） */
export const compileStrategy = (source: string, className?: string) =>
  request.post('/quant/devstudio/compile', { source, className })

/** 引擎健康检查（Python 自检 HTTP + gRPC Ping） */
export const getDevEngineHealth = () =>
  request.get('/quant/devstudio/engine/health')

/** 步骤3：提交流式回测（异步，立即返回 task_id，进度/信号/完成通过 SSE 推送） */
export const submitDevBacktest = (data: DevStudioBacktestReq) =>
  request.post('/quant/devstudio/backtest/submit', data)

/** 步骤4：回测历史归档列表（按策略过滤，最近优先） */
export const getDevBacktestHistory = (params: { pageNum?: number; pageSize?: number; strategyId?: number }) =>
  request.get('/quant/devstudio/backtest/history', { params })

/** 步骤4：回测任务详情（含指标/净值/信号） */
export const getDevBacktestDetail = (taskId: number) =>
  request.get(`/quant/devstudio/backtest/${taskId}`)

// ==================== 引擎监控 ====================

export interface EngineInfo {
  status: string
  grpcAlive: boolean
  cpuPercent: number | null
  memoryPercent: number | null
  memoryUsedMb: number | null
  memoryTotalMb: number | null
  diskPercent: number | null
  uptimeSeconds: number | null
  activeStreams: number | null
  registeredStrategies: string[]
}

export interface TaskStats {
  queued: number
  running: number
  todayDone: number
  todayFailed: number
}

export interface InstanceStats {
  running: number
  error: number
  total: number
}

export interface MonitorOverview {
  engine: EngineInfo
  tasks: TaskStats
  instances: InstanceStats
}

/** 引擎监控概览（聚合指标） */
export const getEngineMonitorOverview = () =>
  request.get<MonitorOverview>('/quant/monitor/engine')

/** 单条引擎日志条目 */
export interface EngineLogEntry {
  id?: number
  ts?: number
  level?: string
  logger?: string
  message?: string
  instance_id?: string  // 日志所属实例（Python quant-engine 写入）
  rootCause?: 'PUBLIC_LOG' | 'INSTANCE_NOT_REACHED' | 'ENGINE_NOT_BACKFILLED'  // 空 instance_id 根因标注
}

/** 引擎日志增量查询响应 */
export interface EngineLogResp {
  status?: string
  count?: number
  logs: EngineLogEntry[]
  latest_id?: number
  message?: string
}

/** 引擎日志（Python 引擎内存日志，支持增量查询；传入 instanceId 时仅返回该实盘实例自己的日志） */
export const getEngineLogs = (params: { lastId?: number; level?: string; limit?: number; instanceId?: string }) =>
  request.get<EngineLogResp>('/quant/monitor/logs', { params })

// ==================== 监控大盘（M3 T3-1） ====================

/**
 * 建议式看板：账户组合口径。
 *
 * 后端 `/quant/dashboard` 会按 mode 聚合该用户全部 ACTIVE 账户：
 * 总资产 = 可用现金 + 冻结现金 + 持仓市值，todayFloatPnl 为今日浮动盈亏变化，
 * todayPnl = 今日已实现 + 今日浮动。工作台首屏直接读这一份，避免前端自己拼口径。
 */
export interface QuantDashboard {
  todayPnl?: number | null
  totalPnl?: number | null
  equity?: number | null
  todayFloatPnl?: number | null
  todayRealizedPnl?: number | null
  marketValue?: number | null
  cashAvailable?: number | null
  positionCount?: number | null
  accountCount?: number | null
}

export const getDashboard = (mode: 'SIM' | 'LIVE') =>
  request.get<QuantDashboard>('/quant/dashboard', { params: { mode } })

/** 实时净值与持仓视图：{source, timestamp, balance, positions, totalAsset, available, marketValue, fallback?} */
export const getMonitorPortfolio = () =>
  request.get<Record<string, unknown>>('/quant/monitor/portfolio')

/** 风控事件中心：{items, total, page, size, rejectedToday, approvedTotal} */
export const getMonitorRiskEvents = (params: { page?: number; size?: number; decision?: string; instanceId?: string }) =>
  request.get<Record<string, unknown>>('/quant/monitor/risk-events', { params })

/** 绩效仪表盘：{totalSignals, filled, rejected, cancelled, fillRate, buyAmount, sellAmount, symbolCount, winRate} */
export const getMonitorPerformance = () =>
  request.get<Record<string, unknown>>('/quant/monitor/performance')

/** 中继运行状态：{connected, latencyMs, message, callId?} */
export const getMonitorRelayStatus = () =>
  request.get<Record<string, unknown>>('/quant/monitor/relay')

/** 标的K线 + 信号标注：{symbol, bars:[{date,open,high,low,close,volume}], count, marks:[{action,status,quantity,price,time}]} */
export const getMonitorKline = (params: { symbol: string; period?: string; start?: string; end?: string }) =>
  request.get<Record<string, unknown>>('/quant/monitor/kline', { params })

// ==================== 投研工作台（同花顺 Fuyao） ====================
// 后端: ResearchController (/quant/research)
// 权限点: quant:research:view / quant:research:export

/** 标的检索结果项（对应 ResearchTickerVO） */
export interface ResearchTicker {
  thscode: string
  name: string
  ticker: string
  assetType?: string  // a-share / fund / index
  market?: string     // SH / SZ / BJ
  spell?: string
}

/** 行情快照结果项（对应 ResearchSnapshotVO） */
export interface ResearchSnapshot {
  thscode: string
  name: string
  latestPrice?: number | string
  prevClose?: number | string
  open?: number | string
  high?: number | string
  low?: number | string
  close?: number | string
  volume?: number | string
  amount?: number | string
  pctChg?: number | string
  change?: number | string
  turnoverRate?: number | string
  ts?: number
}

/** 历史 K 线结果项（对应 ResearchPriceBarVO） */
export interface ResearchPriceBar {
  ts: number
  open: number | string
  high: number | string
  low: number | string
  close: number | string
  volume?: number | string
  amount?: number | string
  pctChg?: number | string
  date?: string
}

// --- 标的检索 ---
export const researchSearchTicker = (params: { q: string; assetType?: string; limit?: number }) =>
  request.get<ResearchTicker[]>('/quant/research/tickers/search', { params })

export const researchListTickers = (params: { assetType?: string; limit?: number; offset?: number }) =>
  request.get<ResearchTicker[]>('/quant/research/tickers/list', { params })

// --- A 股行情 ---
export const researchSnapshot = (thscodes: string) =>
  request.get<ResearchSnapshot[]>('/quant/research/a-share/snapshot', { params: { thscodes } })

export const researchHistorical = (params: {
  symbol: string
  interval?: string
  start: number
  end: number
  adjust?: string
}) =>
  request.get<ResearchPriceBar[]>('/quant/research/a-share/historical', { params })

export const researchValuations = (thscodes: string) =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/valuations', { params: { thscodes } })

// --- A 股财务 ---
export const researchFinancials = (params: {
  reportType: 'income' | 'balance' | 'cashflow'
  symbol: string
  period?: 'annual' | 'quarterly'
  limit?: number
}) =>
  request.get<Record<string, unknown>[]>(`/quant/research/a-share/financials/${params.reportType}`, {
    params: { symbol: params.symbol, period: params.period, limit: params.limit }
  })

export const researchFinancialIndicators = (params: { symbol: string; limit?: number }) =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/financial-indicators', { params })

export const researchTradingCalendar = () =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/trading-calendar')

// --- 特色数据（涨跌停/热股/龙虎榜/异动） ---
export const researchLimitUp = () =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/limit-up')

export const researchLimitDown = () =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/limit-down')

export const researchLimitBreak = () =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/limit-break')

export const researchHotStock = () =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/hot')

export const researchDragonTiger = (date?: string) =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/dragon-tiger', { params: { date } })

export const researchAnomaly = (params: { symbol: string; limit?: number }) =>
  request.get<Record<string, unknown>[]>('/quant/research/a-share/anomaly', { params })

// --- 指数与板块 ---
export const researchIndexCatalog = (tag?: string) =>
  request.get<Record<string, unknown>[]>('/quant/research/index/catalog', { params: { tag } })

export const researchIndexConstituents = (thscode: string) =>
  request.get<Record<string, unknown>[]>('/quant/research/index/constituents', { params: { thscode } })

export const researchIndexHistorical = (params: {
  thscode: string
  interval?: string
  start: number
  end: number
  adjust?: string
}) =>
  request.get<ResearchPriceBar[]>('/quant/research/index/historical', { params })

export const researchIndexSnapshot = (thscodes: string) =>
  request.get<ResearchSnapshot[]>('/quant/research/index/snapshot', { params: { thscodes } })

// --- 基金 ---
export const researchFundSnapshot = (thscodes: string) =>
  request.get<Record<string, unknown>[]>('/quant/research/fund/snapshot', { params: { thscodes } })

export const researchFundNav = (params: {
  thscode: string
  start?: number
  end?: number
  limit?: number
}) =>
  request.get<Record<string, unknown>[]>('/quant/research/fund/nav', { params })

export const researchFundList = (params: { fundType?: string; pageSize?: number; pageNum?: number }) =>
  request.get<Record<string, unknown>>('/quant/research/fund/list', { params })

// ==================== 链路测试 ====================
// 后端: TestTradeController (/quant/test) + RelayConfigController (/quant/relay)
// 用于验证 vue → java → 中继MCP → 同花顺 全链路连通性

/** V2 结构化错误码：中继链路错误码 / 同花顺业务拒绝码的枚举。未识别码统一走 default。 */
export type RelayErrorCode =
  | 'ERR_RELAY_NO_APIKEY'
  | 'ERR_RELAY_INVALID_APIKEY'
  | 'ERR_RELAY_NO_DEVICE'
  | 'ERR_RELAY_DEVICE_OFFLINE'
  | 'ERR_RELAY_DEVICE_NOT_FOUND'
  | 'ERR_RELAY_ADMIN_UNREACHABLE'
  | 'ERR_RELAY_ORDER_GATEWAY_DOWN'
  | 'ERR_RELAY_NO_ACCOUNT'
  | 'ERR_RELAY_CONFIG_CONFLICT'
  | 'THS_REJECTED_INVALID_ORDER'
  | 'ERR_UNKNOWN'

/** 无效交易中继回执（V2 新增 error_code / suggestion 字段，兼容 V1 全量字段） */
export interface TestTradeResult {
  success: boolean
  call_id?: string
  status?: string
  code?: string
  data?: Record<string, unknown>
  error?: string
  client_order_id?: string
  /** V2：结构化错误码 */
  error_code?: RelayErrorCode
  /** V2：人类可读的修复建议 */
  suggestion?: string
  request_params?: {
    symbol: string
    price: number | string
    qty: number
    client_order_id: string
  }
}

/** 中继配置状态快照（GET /quant/relay/config-status 返回体，全量脱敏） */
export interface RelayConfigStatus {
  /** API Key 是否存在（sys_config 或 application.yml 任意一处命中） */
  apiKeyConfigured: boolean
  /** API Key 来源：sys_config / application_yml / none */
  apiKeySource: 'sys_config' | 'application_yml' | 'none'
  /** Device ID 是否存在 */
  deviceIdConfigured: boolean
  /** Device ID 来源：sys_config / application_yml / none */
  deviceIdSource: 'sys_config' | 'application_yml' | 'none'
  /** 脱敏后的 Device ID：形如 d721****03b2（空串表示未配置） */
  deviceIdMasked: string
  /** 是否开启 KEY / Device 自动同步（即 quant.relay.internal.shared-token 已配置） */
  autoSyncEnabled: boolean
  /** 中继管理面是否可达 */
  adminReachable: boolean
  /** 管面健康探测延迟（ms），失败/超时时为 -1 */
  adminLatencyMs: number
  /** 管面探测失败时的提示消息 */
  message?: string
  /** 中继侧当前在线设备数 */
  devicesConnected: number
  /** 中继侧当前 WebSocket 连接数 */
  wsConnections: number
  /** 最近一次热重载时间（ISO 字符串；空串表示从未热重载过） */
  lastReloadAt?: string
  /** 累计热重载次数 */
  reloadCount?: number
}

/** 获取 Java 侧中继配置的脱敏状态快照（公开，带 MONITOR_VIEW 权限） */
export const getRelayConfigStatus = () =>
  request.get<RelayConfigStatus>('/quant/relay/config-status')

/** 发送一笔无效交易到中继 → 同花顺（验证全链路连通性，返回带结构化错误码） */
export const sendInvalidTrade = (deviceId?: string) =>
  request.post<TestTradeResult>('/quant/test/invalid-trade', undefined, {
    params: deviceId ? { deviceId } : undefined,
  })

// ==================== 信号追踪 ====================

export interface SignalTrace {
  id?: number
  signalId: string
  instanceId?: string
  stage: string
  status: string
  message?: string
  detailJson?: string
  durationMs?: number
  createTime?: string
}

export const getInstanceTrace = (instanceId: string, limit = 100) =>
  request.get(`/quant/instance/${instanceId}/trace`, { params: { limit } })

// ==================== 实盘测试 ====================

export interface StartTestReq {
  strategyId: number
  version?: string
  symbol?: string
  frequency?: string
  initialCapital?: number | string
  startDate: string
  endDate: string
  speed?: number
}

export interface TestSessionVO {
  testId: string
  strategyId: number
  strategyName?: string
  symbol?: string
  frequency?: string
  startDate?: string
  endDate?: string
  speed?: number
  status: 'INIT' | 'RUNNING' | 'FINISHED' | 'ERROR' | 'STOPPED'
  signalCount: number
  processedBars: number
  totalBars: number
  errorMsg?: string
  createTime?: string
}

export const startRealtimeTest = (data: StartTestReq) =>
  request.post(`/quant/realtimetest/start`, data)

export const stopRealtimeTest = (testId: string) =>
  request.post(`/quant/realtimetest/${testId}/stop`)

export const listRealtimeTestSessions = () =>
  request.get(`/quant/realtimetest/sessions`)

export const getRealtimeTestSignals = (testId: string) =>
  request.get(`/quant/realtimetest/${testId}/signals`)

export const getRealtimeTestTrace = (testId: string, limit = 100) =>
  request.get(`/quant/realtimetest/${testId}/trace`, { params: { limit } })

