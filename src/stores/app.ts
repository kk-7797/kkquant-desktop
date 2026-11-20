import { defineStore } from 'pinia'
import { ref, watch } from 'vue'
import { themeManager } from '@/utils/themeManager'

export type Theme = 'light' | 'dark' | 'ink'
export type ThemeMode = 'light' | 'dark' | 'ink' | 'system'

export interface TabItem {
  path: string
  title: string
  icon?: string
  closable: boolean
}

const DEFAULT_TABS: TabItem[] = [
  { path: '/home', title: '首页', closable: false }
]

function parseTabs(): TabItem[] {
  try {
    const raw = localStorage.getItem('tabs-list')
    if (!raw) return DEFAULT_TABS
    const parsed = JSON.parse(raw) as TabItem[]
    if (!Array.isArray(parsed) || parsed.length === 0) return DEFAULT_TABS
    return parsed
  } catch {
    return DEFAULT_TABS
  }
}

export const useAppStore = defineStore('app', () => {
  const theme = ref<Theme>(themeManager.theme)
  // 三态：跟随系统 / 显式暗 / 显式亮；设置页展示的是 mode，不是解析后的 theme
  const themeMode = ref<ThemeMode>(themeManager.mode)
  const sidebarCollapsed = ref<boolean>(localStorage.getItem('sidebar-collapsed') === 'true')
  const activeActivity = ref<string>(localStorage.getItem('active-activity') || 'workbench')
  const tabs = ref<TabItem[]>(parseTabs())
  const activeTabPath = ref<string>(localStorage.getItem('active-tab') || '/home')

  function setTheme(next: Theme) {
    themeManager.setTheme(next)
    theme.value = next
    themeMode.value = themeManager.mode
  }

  function setThemeMode(next: ThemeMode) {
    themeManager.setMode(next)
    theme.value = themeManager.theme
    themeMode.value = next
  }

  function toggleTheme() {
    setTheme(theme.value === 'light' ? 'dark' : 'light')
  }

  function toggleSidebar() {
    sidebarCollapsed.value = !sidebarCollapsed.value
  }

  function setActiveActivity(id: string) {
    activeActivity.value = id
  }

  function addTab(tab: TabItem) {
    if (!tabs.value.some((t) => t.path === tab.path)) {
      tabs.value.push(tab)
    }
  }

  function removeTab(path: string) {
    tabs.value = tabs.value.filter((t) => t.path !== path)
  }

  function setActiveTab(path: string) {
    activeTabPath.value = path
  }

  watch(sidebarCollapsed, (val) => {
    localStorage.setItem('sidebar-collapsed', String(val))
  })

  watch(activeActivity, (val) => {
    localStorage.setItem('active-activity', val)
  })

  watch(tabs, (val) => {
    localStorage.setItem('tabs-list', JSON.stringify(val))
  }, { deep: true })

  watch(activeTabPath, (val) => {
    localStorage.setItem('active-tab', val)
  })

  themeManager.onChange((t) => {
    theme.value = t
  })

  return {
    theme,
    themeMode,
    sidebarCollapsed,
    activeActivity,
    tabs,
    activeTabPath,
    setTheme,
    setThemeMode,
    toggleTheme,
    toggleSidebar,
    setActiveActivity,
    addTab,
    removeTab,
    setActiveTab,
  }
})
