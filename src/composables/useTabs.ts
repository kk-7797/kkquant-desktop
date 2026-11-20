import { useAppStore, type TabItem } from '@/stores/app'
import { useRouter } from 'vue-router'

export function useTabs() {
  const app = useAppStore()
  const router = useRouter()

  function openTab(route: { path: string; meta?: { title?: string; icon?: string }; name?: string }) {
    const path = route.path
    const title = route.meta?.title || (typeof route.name === 'string' ? route.name : path)
    const icon = route.meta?.icon
    const closable = path !== '/home'

    if (app.tabs.some((t) => t.path === path)) {
      app.setActiveTab(path)
    } else {
      app.addTab({ path, title, icon, closable })
      app.setActiveTab(path)
    }
  }

  function closeTab(path: string): string | null {
    if (path === '/home') return null
    const idx = app.tabs.findIndex((t) => t.path === path)
    if (idx === -1) return null

    app.removeTab(path)

    if (app.tabs.length === 0) {
      const homeTab: TabItem = { path: '/home', title: '首页', closable: false }
      app.addTab(homeTab)
      app.setActiveTab('/home')
      return '/home'
    }

    if (app.activeTabPath === path) {
      const nextIdx = idx < app.tabs.length ? idx : idx - 1
      const nextTab = app.tabs[nextIdx]
      app.setActiveTab(nextTab.path)
      return nextTab.path
    }

    return null
  }

  function activateTab(path: string) {
    app.setActiveTab(path)
  }

  function restoreTabs() {
    const validTabs = app.tabs.filter((tab) => {
      const route = router.getRoutes().find((r) => r.path === tab.path)
      return route !== undefined || tab.path === '/home'
    })

    if (validTabs.length === 0) {
      app.addTab({ path: '/home', title: '首页', closable: false })
      app.setActiveTab('/home')
      return
    }

    const currentTabs = app.tabs
    currentTabs.forEach((t) => app.removeTab(t.path))
    validTabs.forEach((t) => app.addTab(t))

    if (!validTabs.some((t) => t.path === app.activeTabPath)) {
      app.setActiveTab('/home')
    }
  }

  router.afterEach((to) => {
    openTab({
      path: to.path,
      meta: {
        title: to.meta.title as string | undefined,
        icon: to.meta.icon as string | undefined,
      },
      name: typeof to.name === 'string' ? to.name : undefined,
    })
  })

  return {
    openTab,
    closeTab,
    activateTab,
    restoreTabs,
  }
}
