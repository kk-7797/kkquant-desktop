/**
 * 新手术语解释词表（UI 重构方案 P2：术语气泡）
 *
 * 用途：为新手用户提供悬浮即现的术语解释，降低量化/交易领域的学习门槛。
 * 用法：
 *   import { getTerm } from '@/data/glossary'
 *   getTerm('sharpe')?.definition
 * 或在模板中直接用 <TermBubble term="sharpe">夏普</TermBubble>。
 */

export interface TermDef {
  /** 术语展示名（可作为内联文本） */
  label: string
  /** 悬浮解释文案 */
  definition: string
}

export const GLOSSARY: Record<string, TermDef> = {
  // ===== 导航入口（ActivityBar） =====
  workbench: { label: '工作台', definition: '聚合你的策略、持仓与关键指标的驾驶舱首页。' },
  research: { label: '投研', definition: '研究与分析：因子挖掘、回测与策略想法验证。' },
  strategy: { label: '策略', definition: '策略的研发、编写、回测与版本管理。' },
  trading: { label: '交易', definition: '实盘运行：连接券商账户、下单执行与实时风控。' },
  analysis: { label: '分析', definition: '模拟交易与组合绩效分析（不接入真实资金）。' },
  test: { label: 'AI测试', definition: '用大模型对策略做自动化回测、压力测试与体检。' },
  report: { label: '报表', definition: '绩效报表与归因分析，用于复盘策略表现。' },
  notice: { label: '通知', definition: '系统消息、成交回报与风险告警的汇总。' },
  account: { label: '我的', definition: '账户设置、风险偏好与个人资料。' },

  // ===== 量化/交易常用术语 =====
  margin_ratio: {
    label: '保证金率',
    definition: '账户权益中可用于抵御亏损的保证金占比，过低会触发强制平仓。',
  },
  max_drawdown: {
    label: '最大回撤',
    definition: '净值从历史最高点到之后最低点的最大跌幅，衡量极端亏损幅度。',
  },
  sharpe: {
    label: '夏普比率',
    definition: '每承担一单位总波动所获得的超额收益，越高代表风险调整后收益越好。',
  },
  net_value: {
    label: '净值',
    definition: '账户或策略的单位价值，1.000 为初始基准，反映累计盈亏。',
  },
  alpha: {
    label: 'Alpha',
    definition: '策略相对市场基准的超额收益，衡量主动管理能力。',
  },
  beta: {
    label: 'Beta',
    definition: '策略收益对市场的敏感度，1 表示与市场同涨同跌。',
  },
  win_rate: {
    label: '胜率',
    definition: '盈利交易次数占总平仓次数的比例。',
  },
  annualized: {
    label: '年化收益',
    definition: '将某段期间收益率折算为按年计的收益率。',
  },
  signal: {
    label: '信号',
    definition: '策略根据模型生成的买卖指示（如买入/卖出某标的）。',
  },
  factor: {
    label: '因子',
    definition: '能解释资产收益的可量化特征（如估值、动量、质量）。',
  },
  slippage: {
    label: '滑点',
    definition: '预期下单价格与实际成交价格之间的偏差。',
  },
  stop_profit_loss: {
    label: '止盈止损',
    definition: '达到目标盈利或亏损阈值时自动平仓的风控规则。',
  },

  // ===== 生命周期关键术语（P0-1.6：简易视图必须能白话解释） =====
  backtest: {
    label: '回测',
    definition: '用历史行情重放策略，检验它过去会怎么买卖。回测好看不代表未来赚钱。',
  },
  paper_trading: {
    label: '模拟盘',
    definition: '用虚拟资金按真实行情记账，不碰真钱；用来验证策略能不能稳定执行。',
  },
  live_trading: {
    label: '实盘',
    definition: '用券商账户里的真实资金下单。开启前必须过模拟门槛并二次确认。',
  },
  trade_signal: {
    label: '交易信号',
    definition: '策略算出来的买卖建议。信号出现不等于已下单，需要你确认或按规则放行。',
  },
  order: {
    label: '委托',
    definition: '你提交给券商的买卖请求，可能成交、部分成交或被拒绝。',
  },
  fill: {
    label: '成交',
    definition: '委托真正在市场上撮合成功的部分，带成交价、数量与费用。',
  },
  risk_gate: {
    label: '风控闸门',
    definition: '下单前的一道检查：超额度、超集中度或行情异常时先拦住，而不是事后补救。',
  },
  force_close: {
    label: '强平',
    definition: '触发风控阈值后由系统强制平掉持仓；执行前会要求二次确认并留审计记录。',
  },
  pending_settlement: {
    label: '待结算',
    definition: '成交已发生但还没完成结算（如 T+1 可用），此时收益仍可能变动。',
  },
  fail_closed: {
    label: 'fail-closed',
    definition: '校验拿不到结果时就当「不通过」处理，宁可不下单，也不带着未知风险放行。',
  },
}

export function getTerm(key: string): TermDef | undefined {
  return GLOSSARY[key]
}
