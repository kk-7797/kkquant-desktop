import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useAppStore } from './app'

vi.mock('@/utils/themeManager', () => ({
  themeManager: {
    theme: 'light' as 'light' | 'dark',
    setTheme: vi.fn(),
    onChange: vi.fn()
  }
}))

import { themeManager } from '@/utils/themeManager'

describe('useAppStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    localStorage.clear()
    vi.clearAllMocks()
  })

  describe('initial state', () => {
    it('should default to light theme', () => {
      const store = useAppStore()
      expect(store.theme).toBe('light')
    })

    it('should default to expanded sidebar', () => {
      const store = useAppStore()
      expect(store.sidebarCollapsed).toBe(false)
    })

    it('should read sidebar state from localStorage', () => {
      localStorage.setItem('sidebar-collapsed', 'true')
      const store = useAppStore()
      expect(store.sidebarCollapsed).toBe(true)
    })
  })

  describe('setTheme', () => {
    it('should call themeManager.setTheme', () => {
      const store = useAppStore()
      store.setTheme('dark')
      expect(themeManager.setTheme).toHaveBeenCalledWith('dark')
    })
  })

  describe('toggleTheme', () => {
    it('should toggle from light to dark', () => {
      const store = useAppStore()
      store.toggleTheme()
      expect(themeManager.setTheme).toHaveBeenCalledWith('dark')
    })
  })

  describe('toggleSidebar', () => {
    it('should toggle sidebarCollapsed', () => {
      const store = useAppStore()
      expect(store.sidebarCollapsed).toBe(false)
      store.toggleSidebar()
      expect(store.sidebarCollapsed).toBe(true)
      store.toggleSidebar()
      expect(store.sidebarCollapsed).toBe(false)
    })

    it('should persist to localStorage', async () => {
      const store = useAppStore()
      store.toggleSidebar()
      await new Promise((r) => setTimeout(r, 0))
      expect(localStorage.getItem('sidebar-collapsed')).toBe('true')
    })
  })
})