export interface ShortcutModule {
  id: string
  label: string
  shortcut: string
  route: string
}

export const SHORTCUT_MODULES: ShortcutModule[] = [
  { id: 'home', label: '首页', shortcut: 'Alt+1', route: '/home' },
  { id: 'research', label: '投研', shortcut: 'Alt+2', route: '/quant/research' },
  { id: 'strategy', label: '策略', shortcut: 'Alt+3', route: '/quant/strategy' },
  { id: 'instance', label: '实盘', shortcut: 'Alt+4', route: '/quant/instance' },
  { id: 'sim', label: '模拟', shortcut: 'Alt+5', route: '/quant/sim-trading/instance' },
  { id: 'report', label: '报告', shortcut: 'Alt+6', route: '/quant/report' },
  { id: 'notice', label: '通知', shortcut: 'Alt+7', route: '/notice' },
  { id: 'settings', label: '设置', shortcut: 'Alt+8', route: '/account/settings' }
]

export const SHORTCUT_MAP: Record<string, ShortcutModule> = SHORTCUT_MODULES.reduce(
  (map, m) => ({ ...map, [m.id]: m }),
  {} as Record<string, ShortcutModule>
)
