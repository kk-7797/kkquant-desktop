/**
 * 只读 Web 演示页的样例数据。
 *
 * 硬约束（与产品哲学一致）：
 * - 这里只有写死的展示数据，不接真实行情、本机引擎、账本或任何交易接口；
 * - 不提供任何写操作函数（下单 / 发布策略 / 启动策略 / 开启实盘一律没有）；
 * - 数值刻意保持确定性，刷新页面不会发生任何变化，便于演示与截图对比。
 */

/** 页面通用的免责声明，所有区块都必须在它之下展示 */
export const DEMO_DISCLAIMER = '演示数据 · 非真实行情 · 不可下单'

/** 一个净值采样点：日期 + 策略净值 + 样例基准净值 */
export interface EquityPoint {
  date: string
  equity: number
  benchmark: number
}

/** 24 周样例净值，含正常回撤；起始 1.000，末值 1.271 */
const EQUITY_VALUES = [
  1.0, 1.018, 1.031, 1.026, 1.045, 1.062, 1.058, 1.081,
  1.095, 1.088, 1.112, 1.134, 1.121, 1.148, 1.163, 1.157,
  1.182, 1.204, 1.191, 1.218, 1.236, 1.229, 1.252, 1.271
] as const

/** 样例基准：同区间震荡上行，用来对比曲线，不对应任何真实指数 */
const BENCHMARK_VALUES = [
  1.0, 1.006, 0.995, 1.002, 1.011, 1.004, 0.998, 1.013,
  1.021, 1.016, 1.009, 1.024, 1.018, 1.031, 1.037, 1.029,
  1.041, 1.048, 1.039, 1.052, 1.061, 1.055, 1.066, 1.072
] as const

/**
 * 按固定起点每 7 天生成日期，不读系统时钟。
 * 时间轴严格递增；净值本身允许正常回撤（否则最大回撤指标没有意义）。
 */
function sampleDates(count: number): string[] {
  const start = Date.UTC(2025, 0, 3)
  const week = 7 * 24 * 60 * 60 * 1000
  return Array.from({ length: count }, (_, i) =>
    new Date(start + i * week).toISOString().slice(0, 10)
  )
}

/** 构造净值序列（函数形式便于测试与后续扩展） */
export function createEquitySeries(): EquityPoint[] {
  const dates = sampleDates(EQUITY_VALUES.length)
  return EQUITY_VALUES.map((equity, i) => ({
    date: dates[i],
    equity,
    benchmark: BENCHMARK_VALUES[i]
  }))
}

/** 页面直接渲染的确定性净值序列 */
export const equitySeries: EquityPoint[] = createEquitySeries()

/** 绩效卡片字段：标签 + 展示值 + 口径说明 */
export interface PerformanceMetric {
  label: string
  value: string
  hint: string
}

/** 从样例净值算最大回撤，保证卡片与曲线说的是同一份数据 */
function maxDrawdown(values: readonly number[]): number {
  let peak = values[0]
  let worst = 0
  for (const value of values) {
    if (value > peak) peak = value
    worst = Math.max(worst, (peak - value) / peak)
  }
  return worst * 100
}

/** 构造绩效卡片（全部来自样例，不含真实收益承诺） */
export function createPerformanceMetrics(): PerformanceMetric[] {
  const last = EQUITY_VALUES[EQUITY_VALUES.length - 1]
  const annualized = (Math.pow(last, 52 / EQUITY_VALUES.length) - 1) * 100
  return [
    { label: '累计收益', value: `${((last - 1) * 100).toFixed(1)}%`, hint: '样例净值末值相对初始值' },
    { label: '年化收益', value: `${annualized.toFixed(1)}%`, hint: '按 24 周样例简单折算' },
    {
      label: '最大回撤',
      value: `-${maxDrawdown(EQUITY_VALUES).toFixed(2)}%`,
      hint: '样例净值峰值到谷值'
    },
    { label: '夏普比率', value: '1.62', hint: '样例固定值，仅演示口径' },
    { label: '胜率', value: '61.5%', hint: '样例平仓盈利笔数占比' },
    { label: '交易次数', value: '26', hint: '样例回测内开平仓合计' }
  ]
}

/** 页面直接渲染的绩效卡片 */
export const performanceMetrics: PerformanceMetric[] = createPerformanceMetrics()

/** 样例成交明细：历史回测记录，只用于展示，不是可执行的委托 */
export interface TradeRecord {
  date: string
  symbol: string
  name: string
  action: '开仓' | '平仓'
  price: number
  quantity: number
  pnl: number
}

export const tradeRecords: TradeRecord[] = [
  { date: '2025-01-06', symbol: '510300', name: '沪深300ETF（样例）', action: '开仓', price: 3.842, quantity: 12000, pnl: 0 },
  { date: '2025-01-17', symbol: '510300', name: '沪深300ETF（样例）', action: '平仓', price: 3.918, quantity: 12000, pnl: 912 },
  { date: '2025-02-07', symbol: '512500', name: '中证500ETF（样例）', action: '开仓', price: 5.126, quantity: 9000, pnl: 0 },
  { date: '2025-02-21', symbol: '512500', name: '中证500ETF（样例）', action: '平仓', price: 5.043, quantity: 9000, pnl: -747 },
  { date: '2025-03-14', symbol: '159915', name: '创业板ETF（样例）', action: '开仓', price: 2.184, quantity: 18000, pnl: 0 },
  { date: '2025-04-04', symbol: '159915', name: '创业板ETF（样例）', action: '平仓', price: 2.296, quantity: 18000, pnl: 2016 }
]

/** 风控闸门样例状态；演示页不连接任何真实通道 */
export type GateState = '正常' | '关注' | '停用'

export interface RiskGate {
  name: string
  state: GateState
  detail: string
}

export const riskGates: RiskGate[] = [
  { name: '行情源闸门', state: '正常', detail: '样例：数据质量校验通过，不发起真实请求' },
  { name: '策略沙箱闸门', state: '正常', detail: '样例：策略先过沙箱再进入回测' },
  { name: '风控总闸', state: '正常', detail: '样例：规则集已加载，仅用于状态展示' },
  { name: '交易通道闸门', state: '停用', detail: '演示页不连接交易通道，保持停用' }
]

/** 双门槛（信任门槛 + 模拟门槛）：只展示判定口径，不申请、不开启任何权限 */
export interface ThresholdItem {
  name: string
  summary: string
  lines: string[]
  note: string
}

export const dualThresholds: ThresholdItem[] = [
  {
    name: '信任门槛',
    summary: '样例：三项同时达标才进入可申请',
    lines: ['运行时长 18 / 14 天', '建议样本 32 / 20', '回测胜率 61.5% / 目标 55%'],
    note: '演示数值，仅说明口径；本页不申请任何权限'
  },
  {
    name: '模拟门槛',
    summary: '样例：模拟交易日达到下限',
    lines: ['模拟交易日 24 / 20 天', '结算样本 32 笔', '未达标原因：无'],
    note: '演示数值；本页不读取本机账本，也不开启任何真实交易'
  }
]

/** 风控规则样例：阈值 + 样例命中结果，全部只读 */
export interface RiskRule {
  name: string
  threshold: string
  sampleResult: string
  triggered: boolean
}

export const riskRules: RiskRule[] = [
  { name: '单标的仓位上限', threshold: '≤ 20%', sampleResult: '样例持仓 12.8%', triggered: false },
  { name: '组合总仓位上限', threshold: '≤ 80%', sampleResult: '样例持仓 61.4%', triggered: false },
  { name: '单日回撤熔断', threshold: '≥ 3%', sampleResult: '样例当日 0.9%', triggered: false },
  { name: '个股止损线', threshold: '≤ -8%', sampleResult: '样例最大回撤 5.2%', triggered: false },
  { name: '连续亏损暂停', threshold: '≥ 3 笔', sampleResult: '样例连续 1 笔', triggered: false }
]
