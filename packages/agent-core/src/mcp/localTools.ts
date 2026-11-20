// quant-tool-server 的工具实现（纯 TS，浏览器/Node 共用）。
// 设计文档 §6.2 / §8.4：strategy.create_version、backtest.run、indicator.list、
// risk.list_events、deploy.get_positions、market.list、strategy.get_history。
// 回测为可运行的 PoC：种子化合成行情 + RSI 择时策略，输出绩效与权益曲线。

import type {
  BacktestResult,
  EquityPoint,
  McpToolDef,
  MarketListing,
  Position,
  RiskEvent,
  StrategyProject,
  StrategyVersion
} from '../types'
import type { StoreBackend } from './store'
import { compileStrategy } from '../sandbox/SandboxRunner'
import { toolRegistry } from '../tools/registry'

// ---------- 工具注册表 ----------

export interface ToolContext {
  store: StoreBackend
  userId: string
}

type ToolFn = (args: Record<string, unknown>, ctx: ToolContext) => Promise<unknown>

export const TOOL_DEFS: McpToolDef[] = [
  {
    name: 'indicator.list',
    description: '列出平台支持的量化指标，供策略代码生成参考。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false }
  },
  {
    name: 'strategy.create_version',
    description:
      '提交一个策略版本（不可变快照）：保存代码 + 参数 schema + 元数据，返回 versionId。',
    inputSchema: {
      type: 'object',
      required: ['projectId', 'code', 'paramSchema'],
      properties: {
        projectId: { type: 'string', description: '所属策略项目 id' },
        code: { type: 'string', description: '策略源码' },
        paramSchema: { type: 'object', description: '参数 JSON Schema' },
        name: { type: 'string', description: '版本备注名' }
      },
      additionalProperties: false
    }
  },
  {
    name: 'strategy.get_history',
    description: '查询某策略项目的历史版本列表。',
    inputSchema: {
      type: 'object',
      required: ['projectId'],
      properties: { projectId: { type: 'string' } },
      additionalProperties: false
    }
  },
  {
    name: 'backtest.run',
    description:
      '对策略版本发起回测：在沙箱中执行用户保存的策略代码 generate_signal，作用于种子化合成行情，输出绩效与权益曲线。',
    inputSchema: {
      type: 'object',
      required: ['versionId'],
      properties: {
        versionId: { type: 'string' },
        symbol: { type: 'string', default: 'BTC/USDT' },
        days: { type: 'number', default: 365 },
        params: {
          type: 'object',
          description: '策略参数，如 { period, oversold, overbought, stopLoss }',
          default: { period: 14, oversold: 30, overbought: 70, stopLoss: 0.05 }
        }
      },
      additionalProperties: false
    }
  },
  {
    name: 'risk.list_events',
    description: '列出近期风控事件（沿用 quant_risk_event 体系）。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false }
  },
  {
    name: 'deploy.get_positions',
    description: '查询当前运行实例的持仓快照。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false }
  },
  {
    name: 'market.list',
    description: '列出策略广场在架策略与排行榜。',
    inputSchema: {
      type: 'object',
      properties: { sort: { type: 'string', enum: ['sharpe', 'drawdown', 'subscribers'] } },
      additionalProperties: false
    }
  },
  {
    name: 'market.a_share_quote',
    description: '查询 A 股实时行情快照（传入逗号分隔的 thscode，如 600000.SH,000001.SZ）。',
    inputSchema: {
      type: 'object',
      required: ['thscodes'],
      properties: { thscodes: { type: 'string', description: '逗号分隔的证券代码' } },
      additionalProperties: false
    }
  },
  {
    name: 'trade.place_order',
    description: '下达 A 股委托单：买入/卖出指定标的与数量（幂等键 clientOrderId）。',
    inputSchema: {
      type: 'object',
      required: ['symbol', 'side', 'qty'],
      properties: {
        symbol: { type: 'string', description: '证券代码，如 600000.SH' },
        side: { type: 'string', enum: ['BUY', 'SELL'], description: '买卖方向' },
        qty: { type: 'number', description: '委托数量（股）' },
        price: { type: 'number', description: '委托价格；市价单留空' },
        orderType: { type: 'string', enum: ['LIMIT', 'MARKET', 'STOP_LIMIT', 'STOP_MARKET'], description: '订单类型，默认 LIMIT' },
        timeInForce: { type: 'string', enum: ['GTC', 'IOC', 'FOK'], description: '时效，默认 GTC' },
        strategyId: { type: 'number', description: '关联策略 id（可选）' },
        clientOrderId: { type: 'string', description: '幂等键（可选，自动生成）' }
      },
      additionalProperties: false
    }
  },
  {
    name: 'trade.get_orders',
    description: '查询 A 股委托单列表（挂单/历史）。',
    inputSchema: {
      type: 'object',
      properties: {
        status: { type: 'string', description: '订单状态过滤（可选）' },
        pageSize: { type: 'number', default: 20 }
      },
      additionalProperties: false
    }
  },
  {
    name: 'trade.cancel_order',
    description: '撤单：按订单 id 撤销一笔挂单。',
    inputSchema: {
      type: 'object',
      required: ['id'],
      properties: { id: { type: 'string', description: '订单 id' } },
      additionalProperties: false
    }
  }
]

// ---------- 实现 ----------

const INDICATORS = [
  { name: 'RSI', desc: '相对强弱指标，超买卖择时' },
  { name: 'MACD', desc: '指数平滑异同移动平均' },
  { name: 'MA', desc: '移动平均线' },
  { name: 'BOLL', desc: '布林带' },
  { name: 'ATR', desc: '平均真实波幅，止损参考' }
]

// 种子化 PRNG（mulberry32），保证同一 versionId/symbol 回测可复现。
function mulberry32(seed: number) {
  let a = seed >>> 0
  return function () {
    a |= 0
    a = (a + 0x6d2b79f5) | 0
    let t = Math.imul(a ^ (a >>> 15), 1 | a)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

function hashSeed(s: string): number {
  let h = 2166136261
  for (let i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return h >>> 0
}

function genPrices(days: number, seed: number): number[] {
  const rnd = mulberry32(seed)
  const prices: number[] = []
  let p = 100 + rnd() * 50
  for (let i = 0; i < days; i++) {
    // 噪声 + 慢周期趋势项：让 RSI 在超买/超卖两侧都能触及，从而驱动策略产生交易。
    const noise = (rnd() - 0.5) * 0.04
    const trend = 0.025 * Math.sin(i / 18)
    p = Math.max(1, p * (1 + noise + trend))
    prices.push(p)
  }
  return prices
}

const round2 = (x: number) => Math.round(x * 100) / 100

const TOOLS: Record<string, ToolFn> = {
  'indicator.list': async () => INDICATORS,

  'strategy.create_version': async (args, ctx) => {
    const projectId = String(args.projectId)
    const code = String(args.code ?? '')
    const paramSchema = (args.paramSchema as Record<string, unknown>) ?? {}
    const versionNo = ctx.store.nextSeq(`verseq_${projectId}`, ctx.userId)
    const version: StrategyVersion = {
      id: `ver_${projectId}_${versionNo}_${Date.now().toString(36)}`,
      projectId,
      versionNo,
      code,
      codeOssKey: `oss://strategy/${projectId}/${versionNo}.py`,
      paramSchema,
      status: 'DRAFT',
      createdAt: new Date().toISOString()
    }
    ctx.store.write('version', version.id, version, ctx.userId)
    const name = args.name != null ? String(args.name) : `版本 v${versionNo}`
    return { versionId: version.id, versionNo, name, codeOssKey: version.codeOssKey }
  },

  'strategy.get_history': async (args, ctx) => {
    const all = ctx.store.list<StrategyVersion>('version', ctx.userId)
    // projectId 省略时返回全部版本（AI 面板与策略开发共享同一存储，便于统一管理）。
    if (args.projectId == null || args.projectId === '') {
      return all.sort((a, b) => a.createdAt.localeCompare(b.createdAt))
    }
    return all
      .filter((v) => v.projectId === String(args.projectId))
      .sort((a, b) => a.versionNo - b.versionNo)
  },

  'backtest.run': async (args, ctx) => {
    const versionId = String(args.versionId)
    const version = ctx.store.read<StrategyVersion>('version', versionId, ctx.userId)
    if (!version) throw new Error(`VERSION_NOT_FOUND:${versionId}`)

    const symbol = String(args.symbol ?? 'BTC/USDT')
    const days = Number(args.days ?? 365)
    const params = (args.params as Record<string, number>) ?? {}
    const stopLoss = Number(params.stopLoss ?? 0.05)

    // 编译用户策略代码（静态扫描 + 受限作用域），回测全程复用同一函数。
    const compiled = await compileStrategy(version.code)
    if (!compiled.ok) {
      throw new Error(`STRATEGY_COMPILE_FAILED:${compiled.error ?? ''} ${compiled.blocked?.join(',') ?? ''}`)
    }

    const seed = hashSeed(versionId + symbol)
    const prices = genPrices(days, seed)

    // 样本外占比 >= 30%（设计 §11.3 准入门槛参考）
    const splitIdx = Math.floor(days * 0.7)

    let cash = 10000
    let position = 0 // 持仓数量
    let entryPrice = 0
    const equity: EquityPoint[] = []
    let trades = 0
    let wins = 0
    const returns: number[] = []

    for (let i = 0; i < prices.length; i++) {
      const price = prices[i]
      // 把截至当日的价格前缀交给策略，由用户代码自行计算指标并给出信号。
      const signal = await compiled.generateSignal!(prices.slice(0, i + 1), params)
      // 信号约定：>0 偏多（空仓则买入），<0 偏空（持仓则平仓）。
      if (position === 0 && (signal as number) > 0) {
        position = cash / price
        cash = 0
        entryPrice = price
        trades++
      }
      if (position > 0 && ((signal as number) < 0 || price <= entryPrice * (1 - stopLoss))) {
        const pnl = (price - entryPrice) * position
        if (pnl > 0) wins++
        cash = position * price
        returns.push(pnl / (entryPrice * position))
        position = 0
      }
      const eq = cash + position * price
      equity.push({
        date: `D${i}`,
        equity: round2(eq),
        benchmark: round2((prices[i] / prices[0]) * 10000)
      })
    }
    if (position > 0) {
      cash = position * prices[prices.length - 1]
      position = 0
    }

    const finalEq = cash
    const totalReturn = (finalEq - 10000) / 10000
    const dailyRet: number[] = []
    for (let i = 1; i < equity.length; i++) {
      dailyRet.push(equity[i].equity / equity[i - 1].equity - 1)
    }
    const mean = dailyRet.reduce((a, b) => a + b, 0) / (dailyRet.length || 1)
    const variance =
      dailyRet.reduce((a, b) => a + (b - mean) ** 2, 0) / (dailyRet.length || 1)
    const std = Math.sqrt(variance) || 1e-9
    const annualReturn = Math.pow(1 + totalReturn, 365 / days) - 1
    const sharpe = (mean / std) * Math.sqrt(252)
    let peak = equity[0]?.equity ?? 10000
    let maxDd = 0
    for (const e of equity) {
      if (e.equity > peak) peak = e.equity
      const dd = (peak - e.equity) / peak
      if (dd > maxDd) maxDd = dd
    }

    const result: BacktestResult = {
      backtestId: `bt_${versionId}_${Date.now().toString(36)}`,
      versionId,
      status: 'DONE',
      metrics: {
        totalReturn: Math.round(totalReturn * 10000) / 10000,
        annualReturn: Math.round(annualReturn * 10000) / 10000,
        sharpe: Math.round(sharpe * 100) / 100,
        maxDrawdown: Math.round(maxDd * 10000) / 10000,
        winRate: trades ? Math.round((wins / trades) * 10000) / 10000 : 0,
        trades,
        sampleIn: splitIdx,
        sampleOut: days - splitIdx
      },
      equityCurve: equity,
      summary: `样本内 ${splitIdx} 天 / 样本外 ${days - splitIdx} 天；交易 ${trades} 次，胜率 ${
        trades ? Math.round((wins / trades) * 100) : 0
      }%。`
    }
    ctx.store.write('backtest', result.backtestId, result, ctx.userId)
    return result
  },

  'risk.list_events': async () => {
    const events: RiskEvent[] = [
      {
        id: 'rk_1',
        symbol: 'BTC/USDT',
        action: 'REJECT_ORDER',
        level: 'WARN',
        message: '单笔下单金额超过策略风控阈值 80%',
        ts: new Date().toISOString()
      },
      {
        id: 'rk_2',
        symbol: 'ETH/USDT',
        action: 'POSITION_LIMIT',
        level: 'DANGER',
        message: '组合净敞口逼近账户上限',
        ts: new Date().toISOString()
      }
    ]
    return events
  },

  'deploy.get_positions': async () => {
    const positions: Position[] = [
      {
        symbol: 'BTC/USDT',
        side: 'LONG',
        qty: 0.35,
        avgPrice: 61200,
        marketPrice: 63180,
        pnl: (63180 - 61200) * 0.35
      }
    ]
    return positions
  },

  'market.list': async (args) => {
    const sort = String(args.sort ?? 'sharpe')
    const listings: MarketListing[] = [
      {
        id: 'lst_1',
        title: 'RSI 超买卖 BTC 网格',
        author: 'QuantKen',
        strategy: 'RSI 择时 + 网格对冲',
        priceMonthly: 29,
        sharpe: 1.82,
        maxDrawdown: 0.18,
        rating: 4.7,
        subscribers: 1240
      },
      {
        id: 'lst_2',
        title: 'MACD 趋势跟踪 ETH',
        author: 'Luna',
        strategy: 'MACD 金叉死叉',
        priceMonthly: 19,
        sharpe: 1.45,
        maxDrawdown: 0.24,
        rating: 4.5,
        subscribers: 860
      },
      {
        id: 'lst_3',
        title: '多因子低波组合',
        author: 'AlphaLab',
        strategy: '低波动 + 动量',
        priceMonthly: 49,
        sharpe: 2.05,
        maxDrawdown: 0.12,
        rating: 4.9,
        subscribers: 2100
      }
    ]
    listings.sort((a, b) => (a as any)[sort] - (b as any)[sort])
    return listings
  },

  'market.a_share_quote': async (args) => {
    const codes = String(args.thscodes ?? '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    return codes.map((code) => {
      const rnd = mulberry32(hashSeed(code))
      const price = 5 + rnd() * 50
      const prev = price * (1 - (rnd() - 0.5) * 0.1)
      return {
        thscode: code,
        name: code,
        price: round2(price),
        change: round2(price - prev),
        changePct: round2(((price - prev) / prev) * 100),
        ts: new Date().toISOString()
      }
    })
  },

  'trade.place_order': async (args, ctx) => {
    const order = {
      id: `ord_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 6)}`,
      symbol: String(args.symbol),
      side: String(args.side),
      qty: Number(args.qty),
      price: args.price != null ? Number(args.price) : undefined,
      orderType: String(args.orderType ?? 'LIMIT'),
      timeInForce: String(args.timeInForce ?? 'GTC'),
      status: 'NEW',
      createdAt: new Date().toISOString(),
      clientOrderId: String(args.clientOrderId ?? `cli_${Date.now().toString(36)}`)
    }
    ctx.store.write('order', order.id, order, ctx.userId)
    return order
  },

  'trade.get_orders': async (args, ctx) => {
    const all = ctx.store.list<Record<string, unknown>>('order', ctx.userId)
    const filtered = args.status ? all.filter((o) => o.status === String(args.status)) : all
    return filtered.sort((a, b) => String(b.createdAt ?? '').localeCompare(String(a.createdAt ?? '')))
  },

  'trade.cancel_order': async (args, ctx) => {
    const id = String(args.id)
    const o = ctx.store.read<Record<string, unknown>>('order', id, ctx.userId)
    if (!o) throw new Error(`ORDER_NOT_FOUND:${id}`)
    o.status = 'CANCELED'
    ctx.store.write('order', id, o, ctx.userId)
    return { id, status: 'CANCELED' }
  }
}

export async function dispatchTool(
  tool: string,
  args: Record<string, unknown>,
  ctx: ToolContext
): Promise<unknown> {
  return toolRegistry.callLocal(tool, args, ctx)
}

export function getToolDef(name: string): McpToolDef | undefined {
  return TOOL_DEFS.find((t) => t.name === name)
}

// 把本地执行器登记进统一工具表（backendTools 会为同名工具补上网关执行器）。
toolRegistry.registerMany(
  TOOL_DEFS.map((def) => ({
    def,
    local: TOOLS[def.name]
  }))
)
