import { beforeEach, describe, expect, it, vi } from 'vitest'

const state = vi.hoisted(() => ({
  standalone: false,
  professional: false,
  live: false,
  pro: false
}))

vi.mock('@/stores/user', () => ({
  useUserStore: () => ({
    get isStandalone() {
      return state.standalone
    }
  })
}))

vi.mock('@/stores/user-capability', () => ({
  useUserCapabilityStore: () => ({
    get isProfessional() {
      return state.professional
    }
  })
}))

vi.mock('@/stores/trading-mode', () => ({
  useTradingModeStore: () => ({
    get isLive() {
      return state.live
    }
  })
}))

vi.mock('@/stores/ui-mode', () => ({
  useUiModeStore: () => ({
    get isPro() {
      return state.pro
    }
  })
}))

const { useRoleView } = await import('./useRoleView')

beforeEach(() => {
  state.standalone = false
  state.professional = false
  state.live = false
  state.pro = false
})

describe('角色视图推断', () => {
  it('单机模式一律新手视图', () => {
    state.standalone = true
    state.professional = true
    const r = useRoleView()
    expect(r.role.value).toBe('novice')
    expect(r.defaultPath.value).toBe('/standalone')
  })

  it('专业能力标签 → 研究员，落到开发工作台', () => {
    state.professional = true
    const r = useRoleView()
    expect(r.role.value).toBe('researcher')
    expect(r.defaultPath.value).toBe('/quant/dev-studio')
  })

  it('实盘模式 → 交易员，落到实盘实例', () => {
    state.live = true
    const r = useRoleView()
    expect(r.role.value).toBe('trader')
    expect(r.defaultPath.value).toBe('/quant/instance')
  })

  it('专业界面模式 → 运维，落到引擎监控', () => {
    state.pro = true
    const r = useRoleView()
    expect(r.role.value).toBe('ops')
    expect(r.defaultPath.value).toBe('/quant/monitor')
  })

  it('全都判不出来时回退新手视图', () => {
    const r = useRoleView()
    expect(r.role.value).toBe('novice')
  })

  it('显式指定角色优先', () => {
    const r = useRoleView({ role: 'trader' })
    expect(r.role.value).toBe('trader')
    expect(r.defaultPath.value).toBe('/quant/instance')
  })

  it('个人端落地页必须落在个人端可达范围（避免被守卫弹回）', () => {
    for (const role of ['researcher', 'trader', 'ops', 'novice'] as const) {
      const r = useRoleView({ role })
      const path = r.personalDefaultPath.value
      expect(
        path === '/workbench' || path.startsWith('/agent/') || path.startsWith('/standalone')
      ).toBe(true)
    }
  })
})

describe('排序与折叠', () => {
  it('按推荐顺序排序，未列出的保持原顺序排后面', () => {
    state.professional = true
    const r = useRoleView()
    const sorted = r.sortEntries([
      { path: '/quant/eval' },
      { path: '/other' },
      { path: '/quant/dev-studio' },
      { path: '/quant/backtest' }
    ])
    expect(sorted.map((x) => x.path)).toEqual([
      '/quant/dev-studio',
      '/quant/backtest',
      '/quant/eval',
      '/other'
    ])
  })

  it('新手折叠专业入口，但不影响是否可达', () => {
    const novice = useRoleView()
    expect(novice.isCollapsed('/quant/risk-rule')).toBe(true)
    expect(novice.isCollapsed('/quant/dev-studio')).toBe(false)
  })

  it('研究员不折叠任何入口', () => {
    state.professional = true
    const r = useRoleView()
    expect(r.collapsed.value).toHaveLength(0)
    expect(r.isCollapsed('/quant/risk-rule')).toBe(false)
  })

  it('新手视图不推荐实盘强平入口', () => {
    const r = useRoleView()
    expect(r.recommended.value).not.toContain('/quant/risk')
    expect(r.recommended.value).not.toContain('/quant/instance')
  })
})