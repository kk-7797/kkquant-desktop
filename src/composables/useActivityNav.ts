import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useAppStore } from '@/stores/app'
import { useUserStore } from '@/stores/user'
import { useUiModeStore } from '@/stores/ui-mode'
import { useTradingModeStore } from '@/stores/trading-mode'
import type { TradingMode } from '@/types/trading-mode'
import { ACTIVITY_CONFIGS, ACTIVITY_MAP, PERSONAL_ACTIVITY_CONFIGS, SIMPLE_ACTIVITY_IDS } from '@/config/activities'
import type { ActivityConfig } from '@/config/activities'
import { QUANT_ROOT_ID } from '@/config/business'
import type { SysMenu } from '@/router/dynamic'
import { resolveMenuPaths, filterImplementedMenus } from '@/router/dynamic'
import { isTauri } from '@/composables/useTauri'

function findNodeById(menus: SysMenu[], menuId: number): SysMenu | undefined {
  for (const m of menus) {
    if (m.menuId === menuId) return m
    if (m.children?.length) {
      const hit = findNodeById(m.children, menuId)
      if (hit) return hit
    }
  }
  return undefined
}

interface MenuLocateResult {
  menu: SysMenu
  groupId: number | null
}

function findMenuByPath(menus: SysMenu[], path: string, groupId: number | null = null): MenuLocateResult | undefined {
  for (const m of menus) {
    const nextGroupId = m.parentId === QUANT_ROOT_ID ? m.menuId : groupId
    if (m.path === path) return { menu: m, groupId: nextGroupId }
    if (m.children?.length) {
      const hit = findMenuByPath(m.children, path, nextGroupId)
      if (hit) return hit
    }
  }
  return undefined
}

function findActivityIdByGroupId(groupId: number): string | undefined {
  const cfg = ACTIVITY_CONFIGS.find((c) => c.menuGroupId === groupId)
  return cfg?.id
}

const SIM_DEFAULT_ROUTE = '/quant/sim-trading/instance'

/**
 * 交易活动默认落地页随运行模式变化：默认 SIM（与个人设置 quant.trading_mode 一致），
 * 仅当显式选择 LIVE 时进入实盘实例页。模式只影响入口，不影响后端校验强度。
 * 个人端（Agent 形态）不走这条分流：个人活动直接返回其 defaultRoute。
 */
function resolveActivityRoute(config: ActivityConfig, mode: TradingMode, personal: boolean): string {
  if (personal || config.id !== 'trading') return config.defaultRoute
  return mode === 'LIVE' ? config.defaultRoute : SIM_DEFAULT_ROUTE
}

export function useActivityNav() {
  const app = useAppStore()
  const userStore = useUserStore()
  const router = useRouter()

  const activeActivity = computed(() => app.activeActivity)

  const activities = ACTIVITY_CONFIGS

  // 简洁模式（STANDARD）仅展示 5 个核心入口，专业模式展示全部 8 个（FR-A4）
  const uiModeStore = useUiModeStore()
  const tradingModeStore = useTradingModeStore()
  // 个人端（Agent 形态）固定六项，企业端仍走菜单驱动的活动集合
  const visibleActivities = computed<ActivityConfig[]>(() => {
    if (userStore.isPersonalMode) return PERSONAL_ACTIVITY_CONFIGS
    return uiModeStore.isStandard
      ? SIMPLE_ACTIVITY_IDS.map((id) => ACTIVITY_MAP[id]).filter((c): c is ActivityConfig => Boolean(c))
      : ACTIVITY_CONFIGS
  })

  // 菜单树里的相对 path 先统一解析成绝对路径：侧栏点击与路由注册必须用同一套结果，
  // 否则点 `screener` 会走 `/screener`（catch-all → 「页面不存在」），而路由其实注册在
  // `/quant/screener`。原始对象不动，解析结果另存一份。
  const resolvedMenuTree = computed<SysMenu[]>(() => resolveMenuPaths(userStore.menuTree))

  const currentSubMenus = computed<SysMenu[]>(() => {
    // Agent 形态不渲染后端菜单侧栏：个人端由工作台卡片 + 策略智能体承担入口
    if (userStore.isPersonalMode) return []
    if (!userStore.menuLoaded) return []
    const config = ACTIVITY_MAP[app.activeActivity]
    if (!config?.menuGroupId) return []
    const group = findNodeById(resolvedMenuTree.value, config.menuGroupId)
    // 桌面端没有对应视图组件的菜单不再出现在侧栏（点了只会进占位页）
    return filterImplementedMenus(group?.children ?? [])
  })

  function setActive(id: string) {
    app.setActiveActivity(id)
    // 个人端六项与企业的 id 同名但目标不同：个人端优先取个人配置，避免串回后台表格页
    const config = userStore.isPersonalMode
      ? PERSONAL_ACTIVITY_CONFIGS.find((c) => c.id === id) ?? ACTIVITY_MAP[id]
      : ACTIVITY_MAP[id]
    if (config) {
      const target = resolveActivityRoute(config, tradingModeStore.mode, userStore.isPersonalMode)
      router.push(target).catch(() => {})
      // 受限容器里 history 可能不落盘（内容已切、地址栏还停在旧路径），这里兜底一次。
      //
      // **桌面打包态一律不兜底**（真机事故 2026-11-16）：`router.push` 要等异步路由/组件
      // 加载完才提交，而这里最早只能等到下一个宏任务，打包态里几乎必然判成"没生效"，
      // 于是每点一次左侧菜单就 location.replace 整页重载一次——既闪屏，又清掉内存态
      // （含"本次已选模式"），守卫随即把新页面判成"还没选模式"，弹回 /login-entry。
      // Tauri 的 WebView2 地址栏用户看不到，history 由路由自己维护，没有兜底的必要。
      if (isTauri()) return
      setTimeout(() => {
        if (router.currentRoute?.value?.path === target) return
        const expect = new URL(target, location.origin).pathname
        if (location.pathname !== expect) location.replace(target)
      }, 250)
    }
  }

  function syncFromRoute(path: string) {
    // 单机首页（/standalone）在导航上归到「工作台」：它和在线模式的 /workbench 是同一个
    // 位置的两套内容（本机版 / 在线版），高亮跟着走，不然单机模式进页面时导航无高亮。
    if (path === '/standalone' || path.startsWith('/standalone/')) {
      if (app.activeActivity !== 'workbench') app.setActiveActivity('workbench')
      return
    }
    // 个人端：六项活动与页面多对一（合并页签后一个入口覆盖多条路径，见 alsoRoutes），
    // 不走后端菜单树（那边没有 /agent/* 菜单节点）
    if (userStore.isPersonalMode) {
      const candidates = PERSONAL_ACTIVITY_CONFIGS.flatMap((c) => [
        { id: c.id, route: c.defaultRoute },
        ...(c.alsoRoutes ?? []).map((r) => ({ id: c.id, route: r })),
      ])
      const hit = candidates
        .sort((a, b) => b.route.length - a.route.length)
        .find((c) => path === c.route || path.startsWith(`${c.route}/`))
      if (hit && hit.id !== app.activeActivity) app.setActiveActivity(hit.id)
      return
    }
    // 企业端：优先按后端菜单树归属分组；/workbench、/agent/* 这类没有菜单节点的页按默认路由兜底
    if (userStore.menuLoaded) {
      const located = findMenuByPath(resolvedMenuTree.value, path)
      if (located?.groupId) {
        const activityId = findActivityIdByGroupId(located.groupId)
        if (activityId && activityId !== app.activeActivity) {
          app.setActiveActivity(activityId)
        }
        return
      }
    }
    const fallback = [...ACTIVITY_CONFIGS]
      .sort((a, b) => b.defaultRoute.length - a.defaultRoute.length)
      .find((c) => path === c.defaultRoute || path.startsWith(`${c.defaultRoute}/`))
    if (fallback && fallback.id !== app.activeActivity) app.setActiveActivity(fallback.id)
  }

  return {
    activeActivity,
    activities,
    visibleActivities,
    currentSubMenus,
    setActive,
    syncFromRoute,
  }
}
