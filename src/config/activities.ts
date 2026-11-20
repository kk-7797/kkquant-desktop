export interface ActivityItem {
  id: string
  label: string
  icon: string
  order: number
  shortcut: string
  badgeVisible?: boolean
}

export interface ActivityConfig extends ActivityItem {
  defaultRoute: string
  /**
   * 后端 sys_menu 中该 activity 对应的二级分组目录 menuId。
   * 顶层 /quant(menuId=1100) 下有 4 个可见二级 M 目录：1182 策略研发 / 1183 研究分析 /
   * 1184 交易运行 / 1185 报告绩效。原 1186 模拟交易已并入 1184（运行时按个人设置
   * quant.trading_mode 过滤子页面），不再单独映射 activity。
   * Sidebar 只渲染该分组下的子菜单，避免多个 activity 共享同一棵量化菜单树导致功能重复暴露。
   * workbench/notice/account 无后端分组，留空。
   */
  menuGroupId?: number
}

export const ACTIVITY_CONFIGS: ActivityConfig[] = [
  // Agent 形态：工作台是个人客户端默认落地页（对话驱动），/home 作为量化看板保留
  { id: 'workbench', label: '工作台', icon: 'HomeFilled', order: 1, shortcut: 'Alt+1', defaultRoute: '/workbench' },
  { id: 'research',  label: '投研',   icon: 'Search',      order: 2, shortcut: 'Alt+2', defaultRoute: '/quant/research',          menuGroupId: 1183 },
  { id: 'strategy',  label: '策略',   icon: 'Document',    order: 3, shortcut: 'Alt+3', defaultRoute: '/quant/strategy',          menuGroupId: 1182 },
  // 交易活动统一入口：实盘默认 /quant/instance，模拟默认 /quant/sim-trading/instance（见 useActivityNav）
  { id: 'trading',   label: '交易',   icon: 'Monitor',     order: 4, shortcut: 'Alt+4', defaultRoute: '/quant/instance',          menuGroupId: 1184 },
  { id: 'test',      label: 'AI测试', icon: 'MagicStick',  order: 6, shortcut: 'Alt+6', defaultRoute: '/test/chat' },
  { id: 'report',    label: '报表',   icon: 'TrendCharts', order: 7, shortcut: 'Alt+7', defaultRoute: '/quant/report',            menuGroupId: 1185 },
  { id: 'notice',    label: '通知',   icon: 'Bell',        order: 8, shortcut: 'Alt+8', defaultRoute: '/notice' },
  { id: 'account',   label: '我的',   icon: 'User',        order: 9, shortcut: 'Alt+9', defaultRoute: '/account/settings' },
]

/**
 * 个人端（Agent 形态）活动栏：固定六项、全部指向已有量化页面，
 * 不复用企业后台的 menuGroupId，因此不渲染后端菜单侧栏。
 */
export const PERSONAL_ACTIVITY_CONFIGS: ActivityConfig[] = [
  { id: 'workbench', label: '工作台', icon: 'HomeFilled', order: 1, shortcut: 'Alt+1', defaultRoute: '/workbench' },
  { id: 'strategy', label: '策略开发', icon: 'Document', order: 2, shortcut: 'Alt+2', defaultRoute: '/agent/strategy' },
  // 链路顺序：写策略 → 跑回测 → 启动运行 → 盯监控；监控页只盯运行中的策略状态/持仓/事件
  { id: 'backtest-lab', label: '回测', icon: 'DataLine', order: 3, shortcut: 'Alt+8', defaultRoute: '/agent/backtest' },
  { id: 'backtest', label: '策略监控', icon: 'Monitor', order: 4, shortcut: 'Alt+3', defaultRoute: '/agent/monitor' },
  { id: 'paper', label: '模拟盘', icon: 'Wallet', order: 5, shortcut: 'Alt+9', defaultRoute: '/agent/paper' },
  // 策略运行（单机闭环）：已保存策略 → 模拟/实盘运行，通道白名单 fqgate / guling-trader
  { id: 'runs', label: '策略运行', icon: 'VideoPlay', order: 6, shortcut: 'Alt+0', defaultRoute: '/agent/runs' },
  // 风控强平：打赏解锁后启用系统级兜底平仓与手动一键强平
  { id: 'risk', label: '风控强平', icon: 'Warning', order: 6.5, shortcut: 'Alt+4', defaultRoute: '/agent/risk' },
  // 台账（W3-1）：每条建议的去向与 T+5 结算；此前"复盘"只有工作台卡片，没有落地的页
  { id: 'ledger', label: '复盘', icon: 'TrendCharts', order: 7, shortcut: 'Alt+5', defaultRoute: '/agent/ledger' },
  { id: 'research', label: '深度分析', icon: 'Search', order: 8, shortcut: 'Alt+6', defaultRoute: '/agent/analysis' },
  // 账户 / 渠道：单机闭环里"钱从哪来、单从哪发"的两个必要入口，不能塞进设置页里找
  { id: 'accounts', label: '账户管理', icon: 'CreditCard', order: 8.5, shortcut: 'Alt+A', defaultRoute: '/agent/accounts' },
  { id: 'channels', label: '渠道管理', icon: 'Connection', order: 8.6, shortcut: 'Alt+C', defaultRoute: '/agent/channels' },
  { id: 'account', label: '设置', icon: 'User', order: 9, shortcut: 'Alt+7', defaultRoute: '/agent/settings' },
]

export const ACTIVITY_MAP: Record<string, ActivityConfig> = [
  // 同名 id 以企业配置为准（企业活动栏的标签/快捷键语义不变），个人端仅补充 backtest 等专属项
  ...PERSONAL_ACTIVITY_CONFIGS,
  ...ACTIVITY_CONFIGS,
].reduce(
  (map, config) => ({ ...map, [config.id]: config }),
  {} as Record<string, ActivityConfig>
)

/** 简洁模式（STANDARD）下 ActivityBar 展示的核心入口；专业模式展示全部 */
export const SIMPLE_ACTIVITY_IDS: string[] = [
  'workbench', 'strategy', 'trading', 'notice', 'account',
]
