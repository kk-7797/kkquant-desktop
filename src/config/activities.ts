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
  /**
   * 额外归属该活动的路径（个人端合并页签后使用）：
   * 例如「交易」入口指向 /agent/trading-hub，但用户从工作台卡片深链跳到 /agent/runs 时，
   * 左侧导航仍要高亮「交易」。匹配按最长路径优先，与 defaultRoute 同一套规则。
   */
  alsoRoutes?: string[]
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
 * 个人端（Agent 形态）活动栏：2026-11-20 起并列 7 项（含底栏固定的「通知」）。
 *
 * 此前是 13 项，纵向太长、窗口一矮就要滚。现在按「工作台 / 策略 / 交易 / 复盘 / 账户 / 设置
 * + 通知」压缩：策略类的（策略开发、回测、策略监控、深度分析）收进「策略」页，
 * 交易类的（模拟盘、策略运行、风控强平）收进「交易」页，账户类的（账户管理、渠道管理）
 * 收进「账户」页，页内用页签切换。原路径都保留，`alsoRoutes` 负责让深链仍然高亮对的入口。
 */
export const PERSONAL_ACTIVITY_CONFIGS: ActivityConfig[] = [
  { id: 'workbench', label: '工作台', icon: 'HomeFilled', order: 1, shortcut: 'Alt+1', defaultRoute: '/workbench' },
  {
    id: 'strategy',
    label: '策略',
    icon: 'Document',
    order: 2,
    shortcut: 'Alt+2',
    defaultRoute: '/agent/strategy-hub',
    alsoRoutes: ['/agent/strategy', '/agent/backtest', '/agent/monitor', '/agent/analysis']
  },
  {
    id: 'trading',
    label: '交易',
    icon: 'Monitor',
    order: 3,
    shortcut: 'Alt+3',
    defaultRoute: '/agent/trading-hub',
    alsoRoutes: ['/agent/paper', '/agent/runs', '/agent/risk']
  },
  // 台账（W3-1）：每条建议的去向与 T+5 结算；此前"复盘"只有工作台卡片，没有落地的页
  { id: 'ledger', label: '复盘', icon: 'TrendCharts', order: 4, shortcut: 'Alt+4', defaultRoute: '/agent/ledger' },
  {
    id: 'accounts',
    label: '账户',
    icon: 'CreditCard',
    order: 5,
    shortcut: 'Alt+5',
    defaultRoute: '/agent/account-hub',
    alsoRoutes: ['/agent/accounts', '/agent/channels']
  },
  // 模型运行监控大屏：深色科技风实时态势（策略—标的关系图谱 / 链路脉冲 / 决策栈）。
  // 放在「交易」之后：用户跑起策略后第一反应是看它现在怎么样，紧挨交易入口最顺手。
  { id: 'runtime', label: '运行大屏', icon: 'Monitor', order: 6, shortcut: 'Alt+6', defaultRoute: '/agent/runtime-screen' },
  // 设置页含「支持作者」收款码入口（外观、模型、渠道健康等也在这里）
  { id: 'account', label: '设置', icon: 'User', order: 7, shortcut: 'Alt+7', defaultRoute: '/agent/settings' },
  // 打赏作者：必须保留的独立入口（用户口径 2026-11-20），放在「设置」之后、底栏「通知」与信任等级卡之前。
  // 与 FQGate 的做法一致：非业务类入口单列一项，不塞进设置里让人找不到。
  { id: 'donate', label: '打赏作者', icon: 'Coin', order: 8, shortcut: 'Alt+8', defaultRoute: '/agent/donate' },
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
