import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { generateRoutes } from './dynamic'
import { isPersonalRoute } from '@/config/menuScope'
import {
  STANDALONE_LOCKED_ACTIVITIES,
  STANDALONE_LOCKED_PATHS,
  isOnlineOnlyPath
} from '@/config/capabilities'
import { DISABLE_ALL_LOCKS } from '@/config/locks'
import { isTauri } from '@/composables/useTauri'
import { QUANT_PAGE_TITLES, legacyAgentRedirect } from './modules/quant'

/**
 * 菜单拉取失败时的提示去重标记。
 * 只提示一次，避免每次导航都弹；登录成功（menuLoaded 变 true）后自然失效。
 */
let menuErrorNotified = false

/**
 * 量化模块静态兜底路由。
 *
 * 背景：桌面端这些页面已经随包下发（`views/quant/**` 全在仓库里），但路由只在
 * `/system/menu/user` 返回了对应菜单节点时才动态注册。后端菜单树一薄（比如只回
 * 「量化交易 > 策略研发 > 回测任务」3 个节点），侧栏/活动栏指向的
 * `/quant/strategy`、`/quant/instance`、`/quant/report` 就全落进 catch-all →
 * 用户看到「页面不存在」或一片空白。
 *
 * 所以这里按「页面存在就注册」兜底；权限仍由接口侧鉴权，前端注册路由不等于放行数据。
 * 标题用页面自己的中文名，避免菜单没下发时标题栏显示英文路径。
 */
const QUANT_VIEW_MODULES = import.meta.glob('../views/quant/**/index.vue')


/** 已经有手写静态路由的路径，兜底注册时跳过，避免同一 path 注册两遍 */
const HANDWRITTEN_QUANT_PATHS = new Set(['quant/research', 'quant/report', 'quant/report/list'])

const quantFallbackRoutes: RouteRecordRaw[] = Object.keys(QUANT_VIEW_MODULES)
  .map((modulePath) => modulePath.replace('../views/', '').replace('/index.vue', ''))
  .filter((rel) => !HANDWRITTEN_QUANT_PATHS.has(rel))
  .map((rel) => ({
    path: rel,
    component: QUANT_VIEW_MODULES[`../views/${rel}/index.vue`],
    meta: { title: QUANT_PAGE_TITLES[rel] || rel }
  }))

/**
 * 开发态设计预览路由：画廊只用于视觉验收，不进菜单、不进生产包。
 * 用 import.meta.env.DEV 而不是运行时判断，保证 build 后连组件 chunk 都不会生成。
 */
const DEV_DESIGN_ROUTE_NAME = import.meta.env.DEV ? 'DesignButtonGallery' : ''
const DEV_DESIGN_GALLERY_NAME = import.meta.env.DEV ? 'DesignGallery' : ''
const DEV_DESIGN_ROUTE_NAMES = new Set([DEV_DESIGN_ROUTE_NAME, DEV_DESIGN_GALLERY_NAME])

/** 只读演示路由名：纯展示页，任何时候都直达，不被首次模式选择或登录墙拦住 */
const READONLY_DEMO_ROUTE_NAME = 'ReadonlyDemo'

const devOnlyRoutes: RouteRecordRaw[] = import.meta.env.DEV
  ? [
      {
        path: '/design/buttons',
        name: DEV_DESIGN_ROUTE_NAME,
        component: () => import('@/design/ButtonGallery.vue'),
        meta: { title: '按钮画廊（开发）', noAuth: true, standaloneOk: true }
      },
      {
        path: '/design',
        name: DEV_DESIGN_GALLERY_NAME,
        component: () => import('@/design/DesignGallery.vue'),
        meta: { title: '组件画廊（开发）', noAuth: true, standaloneOk: true }
      }
    ]
  : []

const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('@/views/Login.vue'),
    meta: { title: '登录', noAuth: true }
  },
  {
    // 进入页（PA-02 第一屏前选择）：单机模式 / 在线模式；不强制登录墙
    path: '/login-entry',
    name: 'LoginEntry',
    component: () => import('@/views/LoginEntry.vue'),
    meta: { title: '进入', noAuth: true }
  },
  {
    // 新手引导（docs/demo/新手友好重构/01-向导式首屏）：全屏降噪，不套主壳，
    // 走完三步才进 /standalone 看板。放在 Layout 之外是刻意的——第一屏只讲一件事。
    path: '/start',
    name: 'OnboardingWizard',
    component: () => import('@/views/beginner/OnboardingWizard.vue'),
    meta: { title: '开始使用', noAuth: true, standaloneOk: true }
  },
  {
    // 只读 Web 演示：纯展示样例回测与样例风控，放在 Layout 之外全屏降噪。
    // noAuth + standaloneOk：不接任何真实数据，也不引入任何写入口，两种模式都能直接看。
    path: '/demo',
    name: 'ReadonlyDemo',
    component: () => import('@/views/demo/index.vue'),
    meta: { title: '只读演示', noAuth: true, standaloneOk: true }
  },
  {
    // 单机模式首页：不绑定账号，本地引擎 + 本机库，零出网。
    //
    // **套在主壳里**（2026-11-16 真机反馈）：早前它是独立全屏页，于是单机模式看不到
    // 左侧六区导航，用户第一反应是"单机模式的菜单和在线模式不一样"。菜单结构本来就
    // 应该是同一套（差别在数据落在哪、哪些入口灰显），所以这里用 Layout 作父路由，
    // 让单机模式和在线模式共用同一套导航 / 标题栏 / 状态条；页面内容仍是本机版。
    path: '/standalone',
    component: () => import('@/views/Layout.vue'),
    children: [
      {
        // 渐进披露看板（demo 03）：未走过向导时自己跳 /start
        path: '',
        name: 'StandaloneHome',
        component: () => import('@/views/beginner/BeginnerBoard.vue'),
        meta: { title: '单机模式', noAuth: true, standaloneOk: true }
      },
      {
        // 对话优先工作台（demo 02）
        path: 'chat-desk',
        name: 'StandaloneChatDesk',
        component: () => import('@/views/beginner/ChatDesk.vue'),
        meta: { title: '对话优先工作台', noAuth: true, standaloneOk: true }
      },
      {
        // 核心链路（demo 04）
        path: 'core-flow',
        name: 'StandaloneCoreFlow',
        component: () => import('@/views/beginner/CoreFlow.vue'),
        meta: { title: '核心链路', noAuth: true, standaloneOk: true }
      },
      {
        // 旧的单机首页留一个入口，出问题时能回到"经典版"对照
        path: 'classic',
        name: 'StandaloneClassic',
        component: () => import('@/views/StandaloneHome.vue'),
        meta: { title: '单机模式（经典）', noAuth: true, standaloneOk: true }
      }
    ]
  },
  {
    // 旧地址兼容（D5：保留一版）。旧书签 / 深链不 404；下一版删除此条。
    path: '/guest',
    redirect: '/standalone'
  },
  {
    path: '/',
    name: 'Layout',
    component: () => import('@/views/Layout.vue'),
    redirect: '/workbench',
    children: [
      {
        // Agent 形态工作台：个人客户端的默认落地页（对话驱动）
        path: 'workbench',
        name: 'Workbench',
        component: () => import('@/views/agent/Workbench.vue'),
        meta: { title: '工作台' }
      },
      {
        // 个人端策略开发：代码编辑 + 沙箱校验 + 版本 + 本地回测（与后台策略管理页并存）
        path: 'agent/strategy',
        name: 'AgentStrategyDev',
        component: () => import('@/views/agent/StrategyDev.vue'),
        meta: { title: '策略开发', personalOnly: true }
      },
      {
        // 个人端深度分析：Agent Team 多角色辩论（与后台 AI 助手页并存）
        path: 'agent/analysis',
        name: 'AgentAnalysis',
        component: () => import('@/views/agent/AnalysisView.vue'),
        meta: { title: '深度分析', personalOnly: true }
      },
      {
        // 个人端策略监控：盯运行中的策略（状态 / 持仓 / 事件 / 异常），不再承担策略库浏览
        path: 'agent/monitor',
        name: 'AgentStrategyMonitor',
        component: () => import('@/views/agent/StrategyMonitor.vue'),
        meta: { title: '策略监控', personalOnly: true }
      },
      {
        // 旧地址兼容：原来的「我的策略」页已改成策略监控，书签/深链不要 404
        path: 'agent/my-strategies',
        redirect: '/agent/monitor'
      },
      {
        // 个人端回测：demo 导航第三项，独立落地页（此前只有策略页内嵌回测）
        path: 'agent/backtest',
        name: 'AgentBacktest',
        component: () => import('@/views/agent/BacktestView.vue'),
        meta: { title: '回测', personalOnly: true }
      },
      {
        // 个人端模拟盘：demo 导航第四项，本地纸面账本 + 可转实盘门槛
        path: 'agent/paper',
        name: 'AgentPaper',
        component: () => import('@/views/agent/PaperView.vue'),
        meta: { title: '模拟盘', personalOnly: true }
      },
      {
        // 个人端策略运行：单机模式闭环（运行策略 = 模拟/实盘，通道白名单 fqgate/guling）
        path: 'agent/runs',
        name: 'AgentRuns',
        component: () => import('@/views/agent/RunsView.vue'),
        meta: { title: '策略运行', personalOnly: true }
      },
      {
        // 个人端风控强平：系统级兜底平仓与手动一键强平（兑换门槛已取消）
        path: 'agent/risk',
        name: 'AgentRisk',
        component: () => import('@/views/agent/RiskControlView.vue'),
        meta: { title: '风控强平', personalOnly: true }
      },
      {
        // 个人端台账（W3-1）：按日/状态/标的筛选 + T+5 结算列，可下钻详情
        path: 'agent/ledger',
        name: 'AgentLedger',
        component: () => import('@/views/agent/LedgerView.vue'),
        meta: { title: '台账', personalOnly: true }
      },
      {
        // 个人端告警中心（W4-1）：P0 打断 / P1 进中心 / P2 进简报
        path: 'agent/alerts',
        name: 'AgentAlerts',
        component: () => import('@/views/agent/AlertCenter.vue'),
        meta: { title: '告警', personalOnly: true }
      },
      {
        // 个人端账户管理：本机多账户（guling-trader slot）+ 切换 + 模拟盘资金
        path: 'agent/accounts',
        name: 'AgentAccounts',
        component: () => import('@/views/agent/AccountsView.vue'),
        meta: { title: '账户管理', personalOnly: true }
      },
      {
        // 个人端渠道管理：行情 FQGate + 交易通道就绪情况与阻断原因
        path: 'agent/channels',
        name: 'AgentChannels',
        component: () => import('@/views/agent/ChannelView.vue'),
        meta: { title: '渠道管理', personalOnly: true }
      },
      // ── 导航合并后的三个汇总页（2026-11-20：左侧菜单 13 项 → 7 项）────────────
      // 每个 hub 把原本并列的几个页面收进一个入口，页内用页签切换；页面本身不重写，
      // 旧路径（/agent/strategy、/agent/runs 等）全部保留，深链与书签继续可用。
      {
        path: 'agent/strategy-hub',
        name: 'AgentStrategyHub',
        component: () => import('@/views/agent/AgentHub.vue'),
        meta: {
          title: '策略',
          personalOnly: true,
          hubTabs: [
            { key: 'dev', label: '策略开发', load: () => import('@/views/agent/StrategyDev.vue') },
            { key: 'backtest', label: '回测', load: () => import('@/views/agent/BacktestView.vue') },
            { key: 'monitor', label: '策略监控', load: () => import('@/views/agent/StrategyMonitor.vue') },
            { key: 'market', label: '策略市场', load: () => import('@/views/quant/strategy-market/index.vue') },
            { key: 'analysis', label: '深度分析', load: () => import('@/views/agent/AnalysisView.vue') }
          ]
        }
      },
      {
        path: 'agent/trading-hub',
        name: 'AgentTradingHub',
        component: () => import('@/views/agent/AgentHub.vue'),
        meta: {
          title: '交易',
          personalOnly: true,
          hubTabs: [
            { key: 'paper', label: '模拟盘', liveLabel: '实盘', load: () => import('@/views/agent/TradingLedgerTab.vue') },
            { key: 'runs', label: '策略运行', load: () => import('@/views/agent/RunsView.vue') },
            { key: 'signals', label: '信号台账', load: () => import('@/views/agent/SignalLedgerView.vue') },
            { key: 'risk', label: '风控强平', load: () => import('@/views/agent/RiskControlView.vue') }
          ]
        }
      },
      {
        path: 'agent/account-hub',
        name: 'AgentAccountHub',
        component: () => import('@/views/agent/AgentHub.vue'),
        meta: {
          title: '账户',
          personalOnly: true,
          hubTabs: [
            { key: 'accounts', label: '账户管理', load: () => import('@/views/agent/AccountsView.vue') },
            { key: 'channels', label: '渠道管理', load: () => import('@/views/agent/ChannelView.vue') }
          ]
        }
      },
      {
        // 个人端设置：账号 / 模型与渠道健康 / 工具模式 / 外观（收款码「支持作者」也在这一页）
        // 模型运行监控大屏：深色科技风的实时态势页（策略—标的关系图谱 / 链路脉冲 /
        // 决策栈），数据全部来自本机引擎运行中实例与本机账本，不伪造收益数字。
        path: 'agent/runtime-screen',
        name: 'AgentRuntimeScreen',
        component: () => import('@/views/agent/RuntimeScreen.vue'),
        meta: { title: '运行大屏', personalOnly: true }
      },
      {
        path: 'agent/settings',
        name: 'AgentSettings',
        component: () => import('@/views/agent/Settings.vue'),
        meta: { title: '设置', personalOnly: true }
      },
      {
        // 打赏作者（收款码）：左侧导航最后一项，排在「设置」之后、底栏「通知」之前。
        // 兑换码解锁已取消，这一页只展示收款码，不影响任何功能。
        path: 'agent/donate',
        name: 'AgentDonate',
        component: () => import('@/views/agent/DonateView.vue'),
        meta: { title: '打赏作者', personalOnly: true }
      },
      {
        path: 'home',
        name: 'Home',
        component: () => import('@/views/Home.vue'),
        meta: { title: '首页' }
      },
      {
        path: 'ai-assistant',
        name: 'AiAssistant',
        component: () => import('@/views/quant/ai-assistant/index.vue'),
        meta: { title: 'AI 量化助手' }
      },
      {
        path: 'test/chat',
        name: 'TestChat',
        component: () => import('@/views/test/session/chat.vue'),
        meta: { title: 'AI 测试' }
      },
      {
        // 研究分析（投研模块入口，静态兜底，避免落到占位页）
        path: 'quant/research',
        name: 'QuantResearch',
        component: () => import('@/views/quant/research/index.vue'),
        meta: { title: '研究分析' }
      },
      {
        // 通知中心（顶层活动栏入口，静态兜底）
        path: 'notice',
        name: 'NoticeCenter',
        component: () => import('@/views/notice/index.vue'),
        meta: { title: '通知中心' }
      },
      {
        // 账户设置（我的模块入口，静态兜底）
        path: 'account/settings',
        name: 'AccountSettings',
        component: () => import('@/views/account/settings/index.vue'),
        meta: { title: '账户设置' }
      },
      {
        // 报表模块入口重定向到列表页（report 仅有 list/edit/detail，无 index）
        path: 'quant/report',
        redirect: '/quant/report/list'
      },
      {
        // 研报查看列表（report 目录下只有 list/edit/detail，入口页由 list 承担）
        path: 'quant/report/list',
        name: 'QuantReportList',
        component: () => import('@/views/quant/report/list.vue'),
        meta: { title: '研报查看' }
      },
      // 量化侧汇总页（P2-3.3）：与个人端三个 hub 同一套容器，页内页签切换。
      // 旧路径全部保留直连，hub 只是多一个「同类入口收在一起」的地址。
      {
        path: 'quant/strategy-hub',
        name: 'QuantStrategyHub',
        component: () => import('@/views/agent/AgentHub.vue'),
        meta: {
          title: '量化策略',
          hubTabs: [
            { key: 'dev', label: '开发工作台', load: () => import('@/views/quant/dev-studio/index.vue') },
            { key: 'strategy', label: '策略管理', load: () => import('@/views/quant/strategy/index.vue') },
            { key: 'backtest', label: '回测任务', load: () => import('@/views/quant/backtest/index.vue') },
            { key: 'compare', label: '回测对比', load: () => import('@/views/quant/compare/index.vue') },
            { key: 'factor', label: '因子研究', load: () => import('@/views/quant/factor/index.vue') }
          ]
        }
      },
      {
        path: 'quant/trading-hub',
        name: 'QuantTradingHub',
        component: () => import('@/views/agent/AgentHub.vue'),
        meta: {
          title: '量化交易',
          hubTabs: [
            { key: 'instance', label: '实盘实例', load: () => import('@/views/quant/instance/index.vue') },
            { key: 'sim', label: '模拟盘', load: () => import('@/views/quant/sim-trading/instance/index.vue') },
            { key: 'flow', label: '交易流水', load: () => import('@/views/quant/trade-flow/index.vue') }
          ]
        }
      },
      {
        path: 'quant/account-hub',
        name: 'QuantAccountHub',
        component: () => import('@/views/agent/AgentHub.vue'),
        meta: {
          title: '量化账户',
          hubTabs: [
            { key: 'broker', label: '券商账户', load: () => import('@/views/quant/broker/index.vue') },
            { key: 'engine', label: '引擎运行', load: () => import('@/views/quant/engine/index.vue') },
            { key: 'packages', label: '数据套餐', load: () => import('@/views/quant/packages/index.vue') }
          ]
        }
      },
      // 量化模块静态兜底（见文件头 quantFallbackRoutes 说明）：页面在包里就得能直达
      ...quantFallbackRoutes
    ]
  },
  ...devOnlyRoutes,
  {
    path: '/:pathMatch(.*)*',
    name: 'NotFound',
    component: () => import('@/views/NotFound.vue'),
    meta: { title: '页面不存在' }
  }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

/**
 * 已注册的动态菜单路由名。
 * 登录/换账号/重新登录会再次 generateRoutes + addRoute，不摘掉旧名字就会同名覆盖，
 * 上一个会话的菜单路由也残留在路由表里（vue-router 还会连刷 "already been added" 警告）。
 */
let dynamicRouteNames: string[] = []

/** 仅供单测复位 */
export function resetDynamicRoutesForTest(): void {
  dynamicRouteNames.forEach((name) => {
    if (router.hasRoute(name)) router.removeRoute(name)
  })
  dynamicRouteNames = []
}

router.beforeEach(async (to, _from, next) => {
  const userStore = useUserStore()
  document.title = (to.meta.title as string) || 'KKQuant'
  // 模式选择页只在"从未选过模式"时拦（2026-11-17 口径）：本机存过 session_mode 就直接进
  // 上次那个模式，一进软件先答题的体感已经被当成打扰。主动切换模式走入口页/登录页。
  // 设计画廊是开发态工具页，不应被首次启动的模式选择挡住；
  // 下面的原始判断字符串被源码守卫用例盯着，所以这里单独提前放行。
  if (to.name && DEV_DESIGN_ROUTE_NAMES.has(String(to.name))) {
    next()
    return
  }
  // 只读演示与模式归属无关（页面上没有任何账号/引擎数据），提前放行。
  if (to.name === READONLY_DEMO_ROUTE_NAME) {
    next()
    return
  }
  if (userStore.modeChoicePending && to.path !== '/login-entry') {
    next('/login-entry')
    return
  }
  // 旧 agent 深链（/agent/ 前缀）在**在线模式**统一落到量化等价页；单机模式保持原样——
  // 那些个人页是本机唯一可用的链路，送到云端量化页会因零出网取不到数据。
  const legacyTarget = legacyAgentRedirect(to.path, userStore.isStandalone)
  if (legacyTarget) {
    next({ path: legacyTarget, query: to.query, hash: to.hash, replace: true })
    return
  }
  // 根路径按模式决定落点：路由表里 '/' 静态 redirect 到 /workbench，而单机模式没有工作台
  // 的云端内容，冷启动会停在"要登录才完整"的页面上，用户第一眼就是半空壳。
  // `to.redirectedFrom` 由 Vue Router 在 redirect 解析后带上，用来识别"这是从 '/' 来的"。
  // 注意必须排除 to.path === '/standalone'：redirect 之后的这一次导航里 redirectedFrom
  // 仍然指向 '/', 不排除就会自己跳自己（Vue Router 会报 Infinite redirect 并中止启动）。
  if (
    (to.path === '/' || to.redirectedFrom?.path === '/') &&
    to.path !== '/standalone' &&
    userStore.isStandalone
  ) {
    next('/standalone')
    return
  }
  // /standalone 是单机模式专属页：它挂着 noAuth（单机不绑账号，不能被登录墙拦），
  // 但 noAuth 会把在线用户也直接放行——在线态手敲这个路径会落进单机首页，
  // 而该页的 localChat/本机策略都按 STANDALONE 身份跑，与当前 ACCOUNT 归属不符。
  // 所以在 noAuth 放行前先按模式挡一道：只有单机模式能进，在线用户回主界面。
  // 用前缀匹配：/standalone/chat-desk、/standalone/core-flow 这些子页同样属于单机模式。
  if (to.path.startsWith('/standalone') && !userStore.isStandalone) {
    next(userStore.isLogin ? '/workbench' : '/login-entry')
    return
  }
  if (to.meta.noAuth) {
    next()
    return
  }
  // 在线登录硬门槛：策略市场领取/授权依赖账号身份，单机或未登录一律不放行。
  // 不复用 STANDALONE_LOCKED_PATHS：那张表受 DISABLE_ALL_LOCKS 控制，而这里的
  // 要求是产品硬约束，测试版也不能关掉。
  if (isOnlineOnlyPath(to.path) && userStore.isStandalone) {
    // D-06：单机模式下点开/刷新云端深链，旧实现丢到 /login-entry，用户会以为
    // 「模式被切走了」。模式没变，只是这个入口要在线：回单机首页 + 说明，
    // 与下面「其余非个人端路径回单机首页」的降级保持一致。
    ElMessage.info('策略市场需要在线模式并登录账号')
    next('/standalone')
    return
  }
  if (isOnlineOnlyPath(to.path) && !userStore.isLogin) {
    userStore.setRedirectPath(to.fullPath)
    next('/login')
    return
  }
  // 单机模式（2026-11-16 真机反馈）：不绑账号，所以 `!isLogin` 那条"统一送进入页"不能
  // 套在单机头上——否则单机模式点「策略开发/策略监控/回测」全被弹回入口页，菜单看得见
  // 却点不动。这里先放行个人端路由（页面数据本来就取本机引擎），再把需要账号/云端的
  // 入口（深度分析）挡在外面，其余非个人端路径回单机首页。
  if (userStore.isStandalone) {
    // 测试版关锁（config/locks.ts）：不再拦截单机模式的"需在线"深链，/agent/analysis 也能进
    const locked = DISABLE_ALL_LOCKS
      ? undefined
      : STANDALONE_LOCKED_PATHS.find(
          (p) => to.path === p.prefix || to.path.startsWith(`${p.prefix}/`)
        )
    if (locked) {
      const cap = STANDALONE_LOCKED_ACTIVITIES[locked.capKey]
      ElMessage.info(`「${cap.name}」需要在线模式：${cap.reason}`)
      next('/standalone')
      return
    }
    if (
      to.path === '/standalone' ||
      to.path.startsWith('/standalone/') ||
      isPersonalRoute(to.path)
    ) {
      next()
      return
    }
    next('/standalone')
    return
  }
  if (!userStore.isLogin) {
    // PA-02 起第一屏是"模式选择"页，不再强制登录墙。
    // 统一送到进入页：在线模式下 token 失效时，登录页从外面看就是"点开就要登录、
    // 没有单机模式"（真机反馈）。送到进入页不等于"悄悄退回单机"——会话模式还是
    // ONLINE、归属头仍指向原账号，只是把选择权交回用户：继续在线（点那张卡才进
    // /login 重登）或明确选单机（在进入页上有代价确认）。
    if (to.path === '/') {
      next('/login-entry')
      return
    }
    if (!to.meta.noAuth) {
      userStore.setRedirectPath(to.fullPath)
    }
    next('/login-entry')
    return
  }
  // 个人端专属页：企业账号没有六区活动栏，直接放行会得到「个人页 + 后台侧栏」的混搭壳
  if ((to.meta as Record<string, unknown>).personalOnly && !userStore.isPersonalMode) {
    next('/workbench')
    return
  }
  // 反向约束：个人端不注册企业菜单，手敲 /system/user 这类路径一律回工作台，
  // 而不是落到 NotFound 或侥幸命中残留路由。
  if (userStore.isPersonalMode && !isPersonalRoute(to.path)) {
    next('/workbench')
    return
  }
  if (!userStore.menuLoaded) {
    // 失败重试一次：菜单/权限是进入应用的唯一前置，偶发 5xx（上游预热、容器重启）
    // 不该直接把人踢回登录页。
    let lastError: unknown = null
    for (let attempt = 0; attempt < 2; attempt++) {
      try {
        await userStore.fetchMenuAndPerms()
        lastError = null
        break
      } catch (e) {
        lastError = e
        if (attempt === 0) await new Promise((resolve) => setTimeout(resolve, 600))
      }
    }
    if (!lastError) {
      menuErrorNotified = false
      // 重登 / 换账号 / 退出后重进都会再走一遍这里：先摘掉上一轮注册的名字，
      // 否则 addRoute 会以同名覆盖并留下上一个账号的菜单路由（vue-router 还会刷重复命名警告）
      dynamicRouteNames.forEach((name) => {
        if (router.hasRoute(name)) router.removeRoute(name)
      })
      dynamicRouteNames = []
      const dyn = generateRoutes(userStore.menuTree)
      dyn.forEach((r) => {
        router.addRoute('Layout', r)
        if (r.name) dynamicRouteNames.push(String(r.name))
      })
      // 不能用 next({ ...to })：整页加载时 to 在动态路由添加前已被解析为
      // NotFound（携带 name），而 vue-router 对 name 优先于 path，会导致
      // 刷新/深链接永远落在 404。必须仅按 path 重定向，重新触发解析。
      next({ path: to.fullPath, query: to.query, hash: to.hash, replace: true })
      return
    }
    const status = (lastError as { response?: { status?: number } })?.response?.status
    const code = (lastError as { code?: number | string })?.code
    const authFailed = status === 401 || code === 401
    // 5xx 说明服务端在处理「读当前会话权限」时抛了异常。桌面端 token 是持久化的：
    // 服务端会话里 token 还认得出人、但权限/租户这些附加数据已经丢了（Redis 重建、
    // 容器重启都会这样）。此时 token 已不可用，继续「按最小权限进入」只会让每个
    // 接口 400、页面全是错误横幅，必须回到登录页换一个新会话。
    const serverDegraded =
      (typeof status === 'number' && status >= 500) || (typeof code === 'number' && code >= 500)
    if (authFailed || serverDegraded || !userStore.token) {
      // 同样只清凭证：会话失效后模式仍是"在线"，守卫会把人送到 /login 而不是
      // 悄悄降级成单机模式（降级会让本机归属头消失、数据落到 GUEST 行）
      userStore.expireLogin()
      if (!menuErrorNotified) {
        menuErrorNotified = true
        ElMessage.warning('登录态已失效，请重新登录')
      }
      next('/login')
      return
    }
    if (!menuErrorNotified) {
      menuErrorNotified = true
      ElMessage.error(
        `菜单/权限加载失败（${status ?? code ?? '网络异常'}），已按最小权限进入，部分功能可能不可用`
      )
    }
    // 降级进入：不重定向到 /login，也不死循环重试；菜单为空时 Layout 仍可用
    next()
    return
  }
  next()
})

/**
 * 受限容器（远程桌面 / 内嵌 webview / 某些企业浏览器）里 history.pushState 可能被拦掉：
 * 路由状态已切、内容也换了，但地址栏仍停在旧路径，刷新就退回上一页。
 * 这里在每次导航后核对一次真实 pathname，不一致则整页兜底一次。
 *
 * 但桌面打包态（Tauri custom-protocol）**必须禁用这条兜底**（真机事故 2026-11-16）：
 * WebView2 里地址栏不可见、history 由路由自己维护，判错的代价是 location.replace
 * 触发一次整页重载——重载会把内存里的"本次已选模式"标记清掉，守卫随即把这个刚
 * 启动的页面判成"还没选模式"，于是用户点一下左侧菜单就被弹回 /login-entry。
 * 判定再加一道：路由自己已经站在目标路径上时，绝不因为地址栏没跟上就重载。
 */
function needsHistoryFallback(targetPath: string): boolean {
  if (isTauri()) return false
  if (router.currentRoute.value.path === targetPath) return false
  let actual = location.pathname
  try {
    actual = decodeURIComponent(actual)
  } catch {
    /* 保持原值 */
  }
  return actual !== targetPath
}

router.afterEach((to) => {
  window.setTimeout(() => {
    if (to.meta.noAuth) return
    if (needsHistoryFallback(to.path)) location.replace(to.fullPath)
  }, 0)
})

export default router