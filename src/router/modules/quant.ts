/**
 * 量化模块路由常量（P0 基座对齐）
 *
 * 为什么单独拆一个模块：路径此前散落在 CoreFlow、菜单、hub 页签里，
 * 改一处漏三处。这里作为唯一事实源，`router/index.ts` 只做组装。
 *
 * 两条链路必须分开，不能混用：
 * - `QUANT_ROUTES`：在线/后台量化页，数据来自云端网关；
 * - `AGENT_ROUTES`：个人端/单机本地页，数据走本机引擎（零出网）。
 *
 * 生命周期跳转按会话模式分流：单机模式把用户送到云端页，页面会因零出网
 * 取不到数据而变成「点了没反应」，所以 `resolveLifecycleRoute` 必须带上模式。
 */

/** 在线/后台量化页路径（与 `QUANT_PAGE_TITLES` 的键一一对应） */
export const QUANT_ROUTES = {
  devStudio: '/quant/dev-studio',
  strategy: '/quant/strategy',
  backtest: '/quant/backtest',
  compare: '/quant/compare',
  eval: '/quant/eval',
  screener: '/quant/screener',
  stockPool: '/quant/stock-pool',
  compareTicker: '/quant/compare-ticker',
  prosperity: '/quant/prosperity',
  sentiment: '/quant/sentiment',
  instance: '/quant/instance',
  realtimeTest: '/quant/realtime-test',
  testTrade: '/quant/test-trade',
  job: '/quant/job',
  monitor: '/quant/monitor',
  engine: '/quant/engine',
  risk: '/quant/risk',
  riskRule: '/quant/risk-rule',
  portfolio: '/quant/portfolio',
  attribution: '/quant/attribution',
  reportTemplate: '/quant/report-template',
  reportApproval: '/quant/report-approval',
  broker: '/quant/broker',
  packages: '/quant/packages',
  tradeFlow: '/quant/trade-flow',
  aiAssistant: '/quant/ai-assistant',
  simTradingInstance: '/quant/sim-trading/instance',
  simTradingPosition: '/quant/sim-trading/position',
  simTradingPerformance: '/quant/sim-trading/performance',
  simTradingTradeRecord: '/quant/sim-trading/trade-record',
  strategyMarket: '/quant/strategy-market',
  dataCapabilities: '/quant/data-capabilities'
} as const

export type QuantRouteKey = keyof typeof QUANT_ROUTES

/**
 * 页面标题表：原来内联在 `router/index.ts`，挪到这里是为了让
 * 「路径常量」与「标题」互相校验（见 quant.spec.ts）。
 */
export const QUANT_PAGE_TITLES: Record<string, string> = {
  'quant/dev-studio': '量化开发工作台',
  'quant/strategy': '策略管理',
  'quant/backtest': '回测任务',
  'quant/compare': '回测对比',
  'quant/eval': '考核评分',
  'quant/screener': '标的筛选器',
  'quant/stock-pool': '股票池管理',
  'quant/compare-ticker': '深度对比',
  'quant/prosperity': '行业景气度',
  'quant/sentiment': '市场情绪日报',
  'quant/instance': '实盘实例',
  'quant/realtime-test': '实盘测试',
  'quant/test-trade': '链路测试',
  'quant/job': '量化执行计划',
  'quant/monitor': '引擎监控',
  'quant/engine': '引擎运行',
  'quant/risk': '风控中心',
  'quant/risk-rule': '风控规则配置',
  'quant/portfolio': '推荐组合管理',
  'quant/attribution': '绩效归因查看',
  'quant/report-template': '研报模板管理',
  'quant/report-approval': '审批操作',
  'quant/broker': '券商账户',
  'quant/packages': '数据套餐',
  'quant/trade-flow': '交易链路',
  'quant/ai-assistant': 'AI 量化助手',
  'quant/sim-trading/instance': '模拟盘实例',
  'quant/sim-trading/position': '模拟盘持仓',
  'quant/sim-trading/performance': '模拟盘业绩',
  'quant/sim-trading/trade-record': '模拟盘成交',
  'quant/strategy-market': '策略市场',
  'quant/data-capabilities': '数据能力'
}

/**
 * 个人端 / 单机本地页。
 *
 * 这些页面已经存在且数据全部走 `src/api/modules/local*`，是单机模式下
 * 唯一能真正跑通的链路，所以不能因为「统一到 quant」就把它们删掉或重定向走。
 */
export const AGENT_ROUTES = {
  workbench: '/workbench',
  strategy: '/agent/strategy',
  backtest: '/agent/backtest',
  paper: '/agent/paper',
  runs: '/agent/runs',
  monitor: '/agent/monitor',
  risk: '/agent/risk',
  ledger: '/agent/ledger',
  alerts: '/agent/alerts',
  accounts: '/agent/accounts',
  channels: '/agent/channels',
  settings: '/agent/settings'
} as const

/** 单机模式专属页 */
export const STANDALONE_ROUTES = {
  home: '/standalone',
  coreFlow: '/standalone/core-flow',
  chatDesk: '/standalone/chat-desk',
  wizard: '/start',
  classic: '/standalone/classic'
} as const

/** 生命周期五步的键，顺序即 CoreFlow 的展示顺序 */
export type LifecycleStepKey = 'env' | 'strategy' | 'backtest' | 'account' | 'run'

/**
 * 五步在各模式下的落地页。
 *
 * 在线走云端量化页；单机走本机页——两边的接口不是同一套，混用等于让
 * 用户点进去看一片「加载失败」。
 */
const LIFECYCLE_ROUTE_MAP: Record<LifecycleStepKey, { online: string; standalone: string }> = {
  env: { online: QUANT_ROUTES.engine, standalone: AGENT_ROUTES.settings },
  strategy: { online: QUANT_ROUTES.devStudio, standalone: AGENT_ROUTES.strategy },
  backtest: { online: QUANT_ROUTES.backtest, standalone: AGENT_ROUTES.backtest },
  account: { online: QUANT_ROUTES.simTradingInstance, standalone: AGENT_ROUTES.paper },
  run: { online: QUANT_ROUTES.instance, standalone: AGENT_ROUTES.runs }
}

/** 按会话模式解析生命周期跳转目标 */
export function resolveLifecycleRoute(key: LifecycleStepKey, standalone: boolean): string {
  const target = LIFECYCLE_ROUTE_MAP[key]
  return standalone ? target.standalone : target.online
}

/**
 * 旧 `/agent/*` 深链的在线模式等价页。
 *
 * 只放行**个人端确实可见**的量化页（`PERSONAL_ROUTE_PREFIXES` 仅登记了
 * `/quant/backtest` 与 `/quant/strategy-market`）：把 `/agent/strategy` 之类
 * 重定向到 `/quant/dev-studio` 会被路由守卫弹回工作台，反而更糟。
 *
 * 保留清单（无等价页或属于企业后台，一律保持原样）：
 * `/agent/strategy`（个人端研发页）、`/agent/paper`（本机模拟盘）、
 * `/agent/runs`（策略运行）、`/agent/risk`（风控强平）、`/agent/accounts`（账户管理）、
 * `/agent/monitor`、`/agent/ledger`、`/agent/alerts`、`/agent/channels`、
 * `/agent/settings`、`/agent/analysis` 与三个 hub。
 */
export const LEGACY_AGENT_REDIRECTS: Record<string, string> = {
  '/agent/backtest': QUANT_ROUTES.backtest
}

/** 解析旧路径的在线模式重定向；返回 null 表示保持原样 */
export function legacyAgentRedirect(path: string, standalone: boolean): string | null {
  if (standalone || !path) return null
  const pure = path.split('?')[0].split('#')[0]
  return LEGACY_AGENT_REDIRECTS[pure] ?? null
}