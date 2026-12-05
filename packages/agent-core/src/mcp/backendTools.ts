// 后端工具路由（第二阶段联调）：把 Agent 的 MCP 工具映射到真实网关 REST 接口。
// 与 localTools 的本地实现不同，这里走 backendApi（/quant、/ai 原生网关路由），
// 请求自动携带 Bearer 令牌，响应由 api 拦截器解包 R 信封（.data 即业务数据）。
//
// 工具与后端接口对照：
//   indicator.list          -> 静态指标表（无需后端）
//   strategy.create_version -> POST /quant/strategy
//   strategy.get_history    -> GET  /quant/strategy/list | /quant/strategy/{id}
//   backtest.run            -> POST /quant/backtest/submit + 轮询 /quant/backtest/{taskId}
//   risk.list_events        -> GET  /quant/monitor/risk-events
//   deploy.get_positions    -> GET  /quant/monitor/portfolio
//   market.list             -> GET  /quant/research/tickers/list（A 股标的池）
//   trade.place_order       -> POST /quant/pending-order
//   trade.get_orders        -> GET  /quant/pending-order/list
//   trade.cancel_order      -> POST /quant/pending-order/{id}/cancel
//   market.a_share_quote    -> GET  /quant/research/a-share/snapshot

import { getBackendApi } from '../runtime/deps'
import { toolRegistry } from '../tools/registry'
import { TOOL_DEFS } from './localTools'
import type {
  BacktestResult,
  EquityPoint,
  MarketListing,
  Position,
  RiskEvent
} from '../types'

const INDICATORS = [
  { name: 'RSI', desc: '相对强弱指标，超买卖择时' },
  { name: 'MACD', desc: '指数平滑异同移动平均' },
  { name: 'MA', desc: '移动平均线' },
  { name: 'BOLL', desc: '布林带' },
  { name: 'ATR', desc: '平均真实波幅，止损参考' }
]

type Args = Record<string, unknown>

const num = (v: unknown, d = 0): number => (v == null || isNaN(Number(v)) ? d : Number(v))
const str = (v: unknown, d = ''): string => (v == null ? d : String(v))

// ---------- 策略 ----------

async function createStrategy(args: Args) {
  const res = await getBackendApi().post('/quant/strategy', {
    strategyName: str(args.name || args.projectId, 'Agent 策略'),
    strategyCode: str(args.code),
    strategyType: str(args.strategyType, 'RSI'),
    market: str(args.market, 'a-share'),
    symbolScope: str(args.symbolScope, ''),
    frequency: str(args.frequency, 'daily'),
    riskLevel: str(args.riskLevel, 'MEDIUM'),
    description: str(args.description, ''),
    strategySource: 'AGENT',
    strategyJson: '',
    paramsSchema: JSON.stringify(args.paramSchema ?? {}),
    pythonClass: '',
    status: 'DRAFT',
    currentVersion: '',
    remark: '由 AI 量化 Agent 创建'
  })
  return { strategyId: str((res as any).data), name: str(args.name), status: 'DRAFT' }
}

async function getStrategies(args: Args) {
  const id = str(args.projectId || args.strategyId)
  if (id) {
    const res = await getBackendApi().get(`/quant/strategy/${id}`)
    return res ? (res as any).data : null
  }
  const res = await getBackendApi().get('/quant/strategy/list', {
    params: { name: str(args.name), status: str(args.status), pageNum: 1, pageSize: 50 }
  })
  const data = (res as any).data
  return data?.records ?? data ?? []
}

// ---------- 回测（异步任务 + 轮询） ----------

async function runBacktest(args: Args): Promise<BacktestResult> {
  const strategyId = num(args.strategyId ?? args.versionId)
  if (!strategyId) throw new Error('BACKTEST_NEED_STRATEGY_ID')
  const submit = await getBackendApi().post('/quant/backtest/submit', {
    strategyId,
    startDate: str(args.startDate),
    endDate: str(args.endDate),
    initialCapital: num(args.initialCapital, 100000),
    marketDataJson: '',
    benchmark: str(args.benchmark, '沪深300')
  })
  const taskId = num((submit as any).data)
  if (!taskId) throw new Error('BACKTEST_SUBMIT_FAILED')

  // 轮询任务状态（最多 ~36s）
  let task: any = null
  for (let i = 0; i < 24; i++) {
    await sleep(1500)
    const r = await getBackendApi().get(`/quant/backtest/${taskId}`)
    task = (r as any).data
    if (task?.status === 'DONE' || task?.status === 'FAILED') break
  }
  if (!task) throw new Error('BACKTEST_NO_TASK')
  if (task.status === 'FAILED') {
    throw new Error(`BACKTEST_FAILED:${task.failReason ?? ''}`)
  }

  const metrics = parseJson(task.resultMetrics, {})
  const equity: EquityPoint[] = normalizeEquity(parseJson(task.equityCurve, []))
  return {
    backtestId: String(taskId),
    versionId: String(strategyId),
    status: 'DONE',
    metrics: {
      totalReturn: num(metrics.totalReturn),
      annualReturn: num(metrics.annualReturn),
      sharpe: num(metrics.sharpe),
      maxDrawdown: num(metrics.maxDrawdown),
      winRate: num(metrics.winRate),
      trades: num(metrics.trades ?? metrics.signalCount),
      sampleIn: num(metrics.sampleIn),
      sampleOut: num(metrics.sampleOut)
    },
    equityCurve: equity,
    summary: `回测任务 ${taskId} 完成；` + str(metrics.summary)
  }
}

// ---------- 风控 / 持仓 / 行情 ----------

async function listRiskEvents(_args: Args): Promise<RiskEvent[]> {
  const res = await getBackendApi().get('/quant/monitor/risk-events', {
    params: { page: 1, size: 20 }
  })
  const data = (res as any).data
  const items = data?.items ?? data?.records ?? (Array.isArray(data) ? data : [])
  return items.map((e: any, i: number) => ({
    id: str(e.id ?? `rk_${i}`),
    symbol: str(e.symbol ?? e.thscode),
    action: str(e.decision ?? e.action ?? 'REVIEW'),
    level: str(e.level ?? 'INFO'),
    message: str(e.message ?? e.msg ?? e.reason ?? ''),
    ts: str(e.ts ?? e.createTime ?? new Date().toISOString())
  }))
}

async function getPortfolio(_args: Args): Promise<Position[]> {
  const res = await getBackendApi().get('/quant/monitor/portfolio')
  const data = (res as any).data ?? {}
  const positions = data.positions ?? data.holdings ?? []
  return positions.map((p: any) => ({
    symbol: str(p.symbol ?? p.thscode),
    side: str(p.side ?? (num(p.qty) >= 0 ? 'LONG' : 'SHORT')),
    qty: num(p.qty ?? p.volume ?? p.quantity),
    avgPrice: num(p.avgPrice ?? p.costPrice),
    marketPrice: num(p.marketPrice ?? p.lastPrice ?? p.latestPrice),
    pnl: num(p.pnl ?? p.profit)
  }))
}

async function listTickers(args: Args): Promise<MarketListing[]> {
  const res = await getBackendApi().get('/quant/research/tickers/list', {
    params: {
      assetType: str(args.assetType, 'a-share'),
      limit: num(args.limit, 100),
      offset: num(args.offset, 0)
    }
  })
  const data = (res as any).data
  const items = Array.isArray(data) ? data : data?.records ?? []
  return items.map((t: any, i: number) => ({
    id: str(t.thscode ?? t.ticker ?? `lst_${i}`),
    title: str(t.name ?? t.ticker),
    author: 'KKQuant',
    strategy: str(t.market ?? t.assetType ?? ''),
    priceMonthly: 0,
    sharpe: 0,
    maxDrawdown: 0,
    rating: 0,
    subscribers: 0
  }))
}

async function aShareQuote(args: Args) {
  const codes = str(args.thscodes ?? args.symbols ?? args.symbolsCsv)
  if (!codes) throw new Error('QUOTE_NEED_CODES')
  const res = await getBackendApi().get('/quant/research/a-share/snapshot', {
    params: { thscodes: codes }
  })
  return (res as any).data ?? []
}

// ---------- A 股交易 ----------

async function placeOrder(args: Args) {
  const side = str(args.side).toUpperCase()
  if (side !== 'BUY' && side !== 'SELL') throw new Error('ORDER_SIDE_BUY_OR_SELL')
  const qty = num(args.qty)
  if (qty <= 0) throw new Error('ORDER_QTY_MUST_BE_POSITIVE')
  const res = await getBackendApi().post('/quant/pending-order', {
    clientOrderId: str(args.clientOrderId, `agent_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`),
    strategyId: args.strategyId != null ? num(args.strategyId) : null,
    instanceId: str(args.instanceId) || null,
    symbol: str(args.symbol),
    side,
    qty,
    price: args.price != null ? num(args.price) : null,
    orderType: str(args.orderType, 'LIMIT'),
    timeInForce: str(args.timeInForce, 'GTC')
  })
  return (res as any).data ?? res
}

async function listOrders(args: Args) {
  const res = await getBackendApi().get('/quant/pending-order/list', {
    params: { status: str(args.status), pageNum: 1, pageSize: num(args.pageSize, 20) }
  })
  const data = (res as any).data
  return data?.records ?? data ?? []
}

async function cancelOrder(args: Args) {
  const id = str(args.id ?? args.orderId)
  if (!id) throw new Error('CANCEL_NEED_ORDER_ID')
  const res = await getBackendApi().post(`/quant/pending-order/${id}/cancel`)
  return (res as any).data ?? res
}

// ---------- 工具分发 ----------

/** 工具名 → 网关实现（本地实现由 localTools 注册，两边共用同一份 schema）。 */
const BACKEND_TOOLS: Record<string, (args: Args) => Promise<unknown>> = {
  'indicator.list': async () => INDICATORS,
  'strategy.create_version': createStrategy,
  'strategy.get_history': getStrategies,
  'backtest.run': runBacktest,
  'risk.list_events': listRiskEvents,
  'deploy.get_positions': getPortfolio,
  'market.list': listTickers,
  'market.a_share_quote': aShareQuote,
  'trade.place_order': placeOrder,
  'trade.get_orders': listOrders,
  'trade.cancel_order': cancelOrder
}

export async function dispatchBackendTool(tool: string, args: Args): Promise<unknown> {
  return toolRegistry.callBackend(tool, args)
}

// 为同名工具补上网关执行器；schema 沿用 localTools 那一份，避免两处描述漂移。
toolRegistry.registerMany(
  TOOL_DEFS.map((def) => ({
    def,
    backend: BACKEND_TOOLS[def.name]
  }))
)

// ---------- 工具函数 ----------

function sleep(ms: number) {
  return new Promise((r) => setTimeout(r, ms))
}

function parseJson(s: unknown, fallback: unknown) {
  if (!s) return fallback
  if (typeof s === 'object') return s
  try {
    return JSON.parse(String(s))
  } catch {
    return fallback
  }
}

// 兼容后端多种权益曲线格式：[{date,equity,benchmark}] 或 [equityNumber...]
function normalizeEquity(raw: unknown): EquityPoint[] {
  if (!Array.isArray(raw)) return []
  return raw.map((p: any, i: number) => {
    if (typeof p === 'number') return { date: `D${i}`, equity: p, benchmark: p }
    return {
      date: str(p.date ?? p.ts ?? `D${i}`),
      equity: num(p.equity ?? p.value ?? p.close),
      benchmark: num(p.benchmark ?? p.benchmarkValue ?? p.base)
    }
  })
}
