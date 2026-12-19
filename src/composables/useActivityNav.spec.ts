import { describe, it, expect, vi, beforeEach } from 'vitest'
import { ref } from 'vue'
import { useActivityNav } from './useActivityNav'
import type { SysMenu } from '@/router/dynamic'

const mockPush = vi.fn().mockResolvedValue(undefined)
// 路由“当前路径”由测试改写：setActive 的兜底重载判断依赖它（真机事故见 useActivityNav.ts 注释）
const routerState = vi.hoisted(() => ({ path: '' }))
const mockSetActiveActivity = vi.fn()
let mockActiveActivity = 'workbench'
let mockMenuLoaded = false
let mockMenuTree: SysMenu[] = []

vi.mock('vue-router', () => ({
  useRouter: () => ({
    push: mockPush,
    currentRoute: {
      get value() {
        return { path: routerState.path }
      }
    }
  })
}))
vi.mock('@/stores/app', () => ({
  useAppStore: () => ({
    get activeActivity() { return mockActiveActivity },
    setActiveActivity: mockSetActiveActivity
  })
}))
vi.mock('@/stores/user', () => ({
  useUserStore: () => ({
    get menuLoaded() { return mockMenuLoaded },
    get menuTree() { return mockMenuTree }
  })
}))
// useActivityNav 依赖 ui-mode store：mock 隔离，避免加载真实 store 拉入 api/router 链
vi.mock('@/stores/ui-mode', () => ({
  useUiModeStore: () => ({
    mode: ref('STANDARD'),
    isStandard: ref(true),
    isPro: ref(false),
    setMode: vi.fn(),
    initUiMode: vi.fn(),
  })
}))
// useActivityNav 依赖 trading-mode store：mock 为默认 SIM，避免真实 store 拉入 secureStorage/api 链
vi.mock('@/stores/trading-mode', () => ({
  useTradingModeStore: () => ({
    mode: ref('SIM'),
    isLive: ref(false),
    isSim: ref(true),
    setMode: vi.fn(),
    initTradingMode: vi.fn(),
  })
}))

import { ACTIVITY_CONFIGS } from '@/config/activities'

const VIEW_OF: Record<string, string> = {
  '/quant/strategy': 'quant/strategy/index',
  '/quant/backtest': 'quant/backtest/index',
  '/quant/research': 'quant/research/index',
  'screener': 'quant/screener/index',
  '/quant/instance': 'quant/instance/index',
  '/quant/sim-trading/instance': 'quant/sim-trading/instance/index',
}

function mkMenu(menuId: number, parentId: number, path: string, menuName: string, children: SysMenu[] = []): SysMenu {
  return {
    menuId,
    parentId,
    path,
    menuName,
    menuType: children.length ? 'M' : 'C',
    visible: '0',
    component: children.length ? undefined : VIEW_OF[path],
    children,
  }
}

const QUANT_TREE: SysMenu[] = [
  mkMenu(1100, 0, '/quant', '量化交易', [
    mkMenu(1182, 1100, '#', '策略研发', [
      mkMenu(1102, 1182, '/quant/strategy', '策略管理'),
      mkMenu(1103, 1182, '/quant/backtest', '回测任务'),
    ]),
    mkMenu(1183, 1100, '#', '研究分析', [
      mkMenu(1119, 1183, '/quant/research', '投研工作台'),
      mkMenu(1310, 1183, 'screener', '标的筛选器'),
    ]),
    mkMenu(1184, 1100, '#', '交易运行', [
      mkMenu(1105, 1184, '/quant/instance', '实盘实例'),
      mkMenu(1280, 1184, '/quant/sim-trading/instance', '模拟实例管理'),
    ]),
  ]),
]

describe('useActivityNav', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockActiveActivity = 'workbench'
    mockMenuLoaded = false
    mockMenuTree = []
  })

  it('should expose activeActivity from app store', () => {
    mockActiveActivity = 'trading'
    const { activeActivity } = useActivityNav()
    expect(activeActivity.value).toBe('trading')
  })

  it('should expose activities as ACTIVITY_CONFIGS', () => {
    const { activities } = useActivityNav()
    expect(activities).toBe(ACTIVITY_CONFIGS)
    expect(activities).toHaveLength(8)
  })

  it('should expose 5 core activities in STANDARD mode (FR-A4)', () => {
    const { visibleActivities } = useActivityNav()
    expect(visibleActivities.value).toHaveLength(5)
    const ids = visibleActivities.value.map((a) => a.id)
    expect(ids).toEqual(expect.arrayContaining([
      'workbench', 'strategy', 'trading', 'notice', 'account',
    ]))
    expect(ids).not.toContain('research')
    expect(ids).not.toContain('report')
    expect(ids).not.toContain('test')
    expect(ids).not.toContain('analysis')
  })

  describe('currentSubMenus', () => {
    it('should return empty when menu not loaded', () => {
      mockMenuLoaded = false
      const { currentSubMenus } = useActivityNav()
      expect(currentSubMenus.value).toEqual([])
    })

    it('should return empty when activity has no menuGroupId (workbench)', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'workbench'
      mockMenuTree = QUANT_TREE
      const { currentSubMenus } = useActivityNav()
      expect(currentSubMenus.value).toEqual([])
    })

    it('should return only the matched group children (research → 1183)', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'research'
      mockMenuTree = QUANT_TREE
      const { currentSubMenus } = useActivityNav()
      expect(currentSubMenus.value.map((m) => m.menuId)).toEqual([1119, 1310])
    })

    it('把子菜单的相对 path 补成祖先前缀（screener → /quant/screener）', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'research'
      mockMenuTree = QUANT_TREE
      const { currentSubMenus } = useActivityNav()
      const screener = currentSubMenus.value.find((m) => m.menuId === 1310)
      // 不补前缀时侧栏会跳到 /screener（catch-all → 页面不存在），补完与路由注册一致
      expect(screener?.path).toBe('/quant/screener')
      const researchMenu = currentSubMenus.value.find((m) => m.menuId === 1119)
      expect(researchMenu?.path).toBe('/quant/research')
    })

    it('should return only the matched group children (strategy → 1182)', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'strategy'
      mockMenuTree = QUANT_TREE
      const { currentSubMenus } = useActivityNav()
      expect(currentSubMenus.value.map((m) => m.menuId)).toEqual([1102, 1103])
    })

    it('should return empty when group menuId not found in tree', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'research'
      mockMenuTree = [mkMenu(1, 0, '/other', '其他', [mkMenu(2, 1, '/other/x', 'X')])]
      const { currentSubMenus } = useActivityNav()
      expect(currentSubMenus.value).toEqual([])
    })

    it('桌面端没有视图组件的菜单不进侧栏，空目录一并隐藏', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'research'
      mockMenuTree = [mkMenu(1100, 0, '/quant', '量化交易', [
        mkMenu(1183, 1100, '#', '研究分析', [
          mkMenu(1119, 1183, '/quant/research', '投研工作台'),
          mkMenu(115360, 1183, 'limitup-lab', '首板涨停研究'),
          mkMenu(115218, 1183, 'forum', '策略论坛'),
        ]),
      ])]
      const { currentSubMenus } = useActivityNav()
      expect(currentSubMenus.value.map((m) => m.menuId)).toEqual([1119])
    })

    it('子菜单全部无视图时目录也不显示', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'research'
      mockMenuTree = [mkMenu(1100, 0, '/quant', '量化交易', [
        mkMenu(1183, 1100, '#', '研究分析', [
          mkMenu(1190, 1183, '#', '未建设子目录', [
            mkMenu(115218, 1190, 'forum', '策略论坛'),
          ]),
        ]),
      ])]
      const { currentSubMenus } = useActivityNav()
      expect(currentSubMenus.value).toEqual([])
    })
  })

  describe('setActive', () => {
    it('should update app store and push default route', async () => {
      const { setActive } = useActivityNav()
      setActive('research')
      expect(mockSetActiveActivity).toHaveBeenCalledWith('research')
      expect(mockPush).toHaveBeenCalledWith('/quant/research')
    })

    it('路由已到位时绝不 location.replace（否则整页重载会丢掉“本次已选模式”）', async () => {
      const replaceCalls: string[] = []
      vi.stubGlobal('location', {
        origin: 'http://localhost',
        pathname: '/login-entry',
        replace: (u: string) => {
          replaceCalls.push(u)
        }
      })
      const { setActive } = useActivityNav()
      mockPush.mockImplementationOnce(async (t: string) => {
        routerState.path = t
      })
      setActive('research')
      await new Promise((r) => setTimeout(r, 400))
      expect(mockPush).toHaveBeenCalledWith('/quant/research')
      expect(replaceCalls).toEqual([])
      vi.unstubAllGlobals()
    })

    it('路由确实没到位时才兜底整页重载', async () => {
      const replaceCalls: string[] = []
      vi.stubGlobal('location', {
        origin: 'http://localhost',
        pathname: '/login-entry',
        replace: (u: string) => {
          replaceCalls.push(u)
        }
      })
      routerState.path = ''
      const { setActive } = useActivityNav()
      mockPush.mockImplementationOnce(async () => undefined)
      setActive('research')
      await new Promise((r) => setTimeout(r, 400))
      expect(replaceCalls).toEqual(['/quant/research'])
      vi.unstubAllGlobals()
    })

    it('should not push when activity id unknown', () => {
      const { setActive } = useActivityNav()
      setActive('nonexistent')
      expect(mockSetActiveActivity).toHaveBeenCalledWith('nonexistent')
      expect(mockPush).not.toHaveBeenCalled()
    })
  })

  describe('syncFromRoute', () => {
    it('should derive activity from route via group id (strategy page → strategy)', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'trading'
      mockMenuTree = QUANT_TREE
      const { syncFromRoute } = useActivityNav()
      syncFromRoute('/quant/strategy')
      expect(mockSetActiveActivity).toHaveBeenCalledWith('strategy')
    })

    it('should derive activity for nested sim-trading route (trading)', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'workbench'
      mockMenuTree = QUANT_TREE
      const { syncFromRoute } = useActivityNav()
      syncFromRoute('/quant/sim-trading/instance')
      expect(mockSetActiveActivity).toHaveBeenCalledWith('trading')
    })

    it('should not call setActiveActivity when already on that activity', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'strategy'
      mockMenuTree = QUANT_TREE
      const { syncFromRoute } = useActivityNav()
      syncFromRoute('/quant/strategy')
      expect(mockSetActiveActivity).not.toHaveBeenCalled()
    })

    it('should not call setActiveActivity when route matches no menu', () => {
      mockMenuLoaded = true
      mockActiveActivity = 'strategy'
      mockMenuTree = QUANT_TREE
      const { syncFromRoute } = useActivityNav()
      syncFromRoute('/home')
      expect(mockSetActiveActivity).not.toHaveBeenCalled()
    })

    it('should fall back to default route when menu not loaded', () => {
      // 菜单未加载时不再直接返回：仍按 ACTIVITY_CONFIGS.defaultRoute 归属活动，
      // 否则首屏在菜单请求返回前无法高亮当前活动。
      mockMenuLoaded = false
      const { syncFromRoute } = useActivityNav()
      syncFromRoute('/quant/strategy')
      expect(mockSetActiveActivity).toHaveBeenCalledWith('strategy')
    })
  })
})

