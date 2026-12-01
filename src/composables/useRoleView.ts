/**
 * 角色视图（P2）
 *
 * 只做三件事：默认落地、推荐排序、折叠集合。**不改权限**——
 * 无权限的按钮仍由 `v-permission` / 后端鉴权控制，这里不参与。
 *
 * 角色无法判定时回退新手视图，宁可「多解释一句」也不把人直接丢进专业页。
 */
import { computed } from 'vue'
import { useUserStore } from '@/stores/user'
import { useUserCapabilityStore } from '@/stores/user-capability'
import { useUiModeStore } from '@/stores/ui-mode'
import { useTradingModeStore } from '@/stores/trading-mode'
import { AGENT_ROUTES, QUANT_ROUTES, STANDALONE_ROUTES } from '@/router/modules/quant'

export type UserRole = 'researcher' | 'trader' | 'ops' | 'novice'

export interface RoleView {
  role: UserRole
  label: string
  /** 无深链时的默认落地页（量化后台页，企业/云端账号口径） */
  defaultPath: string
  /**
   * 个人端等价落地页。
   *
   * 个人客户端的路由白名单只放行 `/quant/backtest` 与 `/quant/strategy-market`，
   * 直接落到 `defaultPath` 会被守卫弹回工作台；个人端接入默认落地时**必须**用这个。
   */
  personalDefaultPath: string
  /** 按角色调整的入口顺序（只影响排序） */
  recommended: string[]
  /** 新手视图折叠起来的专业入口（不影响可达性） */
  collapsed: string[]
}

const NOVICE_COLLAPSED = [
  QUANT_ROUTES.riskRule,
  QUANT_ROUTES.screener,
  QUANT_ROUTES.portfolio,
  QUANT_ROUTES.compare,
  QUANT_ROUTES.compareTicker,
  QUANT_ROUTES.reportTemplate,
  QUANT_ROUTES.reportApproval,
  QUANT_ROUTES.sentiment,
  QUANT_ROUTES.prosperity,
  QUANT_ROUTES.job,
  QUANT_ROUTES.testTrade,
  QUANT_ROUTES.realtimeTest
]

export const ROLE_VIEWS: Record<UserRole, RoleView> = {
  researcher: {
    role: 'researcher',
    label: '策略研究员',
    defaultPath: QUANT_ROUTES.devStudio,
    personalDefaultPath: AGENT_ROUTES.strategy,
    recommended: [
      QUANT_ROUTES.devStudio,
      QUANT_ROUTES.backtest,
      QUANT_ROUTES.strategy,
      QUANT_ROUTES.compare,
      QUANT_ROUTES.eval
    ],
    collapsed: []
  },
  trader: {
    role: 'trader',
    label: '交易员',
    defaultPath: QUANT_ROUTES.instance,
    personalDefaultPath: AGENT_ROUTES.runs,
    recommended: [
      QUANT_ROUTES.instance,
      QUANT_ROUTES.monitor,
      QUANT_ROUTES.risk,
      QUANT_ROUTES.simTradingInstance,
      QUANT_ROUTES.tradeFlow
    ],
    collapsed: []
  },
  ops: {
    role: 'ops',
    label: '运维人员',
    defaultPath: QUANT_ROUTES.monitor,
    personalDefaultPath: AGENT_ROUTES.monitor,
    recommended: [
      QUANT_ROUTES.monitor,
      QUANT_ROUTES.engine,
      QUANT_ROUTES.broker,
      QUANT_ROUTES.tradeFlow,
      QUANT_ROUTES.realtimeTest
    ],
    collapsed: []
  },
  novice: {
    role: 'novice',
    label: '新手',
    defaultPath: STANDALONE_ROUTES.home,
    personalDefaultPath: STANDALONE_ROUTES.home,
    recommended: [
      STANDALONE_ROUTES.coreFlow,
      STANDALONE_ROUTES.chatDesk,
      STANDALONE_ROUTES.home
    ],
    collapsed: NOVICE_COLLAPSED
  }
}

export interface UseRoleViewOptions {
  /** 显式指定角色（不持久化，仅当前会话内生效） */
  role?: UserRole
}

export function useRoleView(options: UseRoleViewOptions = {}) {
  const user = useUserStore()
  const capability = useUserCapabilityStore()
  const ui = useUiModeStore()
  const trading = useTradingModeStore()

  const role = computed<UserRole>(() => {
    if (options.role) return options.role
    if (user.isStandalone) return 'novice'
    if (capability.isProfessional) return 'researcher'
    if (trading.isLive) return 'trader'
    if (ui.isPro) return 'ops'
    return 'novice'
  })

  const view = computed<RoleView>(() => ROLE_VIEWS[role.value])

  /** 按推荐顺序排入口；不在推荐表里的保持原相对顺序排后面 */
  function sortEntries<T extends { path?: string }>(entries: T[]): T[] {
    const order = view.value.recommended
    const rank = new Map(order.map((path, index) => [path, index]))
    return [...entries].sort((a, b) => {
      const ra = rank.get(a.path ?? '')
      const rb = rank.get(b.path ?? '')
      if (ra == null && rb == null) return 0
      if (ra == null) return 1
      if (rb == null) return -1
      return ra - rb
    })
  }

  function isCollapsed(path: string): boolean {
    return view.value.collapsed.includes(path)
  }

  return {
    role,
    view,
    defaultPath: computed(() => view.value.defaultPath),
    /** 个人端落地用这个：`defaultPath` 在个人端会被权限守卫弹回 */
    personalDefaultPath: computed(() => view.value.personalDefaultPath),
    recommended: computed(() => view.value.recommended),
    collapsed: computed(() => view.value.collapsed),
    sortEntries,
    isCollapsed
  }
}