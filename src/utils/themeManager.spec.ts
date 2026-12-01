// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { themeManager } from './themeManager'

function mockMatchMedia(matches: boolean) {
  const mql = {
    matches,
    media: '(prefers-color-scheme: light)',
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn()
  }
  vi.stubGlobal('matchMedia', vi.fn().mockReturnValue(mql))
}

function flushMicrotasks() {
  return new Promise((r) => setTimeout(r, 0))
}

function resetDomTheme() {
  document.documentElement.classList.remove('light', 'dark', 'ink')
  document.documentElement.removeAttribute('data-theme')
  if (document.body) {
    document.body.classList.remove('light', 'dark', 'ink')
  }
}

describe('themeManager', () => {
  beforeEach(() => {
    vi.unstubAllGlobals()
    localStorage.clear()
    resetDomTheme()
    // reset singleton to a known theme, then drop the persisted value so
    // init() fallback tests observe an empty localStorage
    themeManager.setTheme('dark')
    localStorage.removeItem('theme')
    localStorage.removeItem('theme-mode')
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  describe('initial theme', () => {
    it('defaults to dark', () => {
      expect(themeManager.theme).toBe('dark')
    })
  })

  describe('init', () => {
    it('uses stored theme from localStorage', async () => {
      localStorage.setItem('theme', 'light')
      mockMatchMedia(false)
      themeManager.init()
      await flushMicrotasks()
      expect(themeManager.theme).toBe('light')
      expect(document.documentElement.getAttribute('data-theme')).toBe('light')
    })

    it('falls back to 黑金 ink when no stored theme', async () => {
      mockMatchMedia(true)
      themeManager.init()
      await flushMicrotasks()
      expect(themeManager.theme).toBe('ink')
      expect(document.documentElement.classList.contains('ink')).toBe(true)
      // Element Plus 暗色变量认 html.dark，ink 必须同时挂 dark
      expect(document.documentElement.classList.contains('dark')).toBe(true)
    })

    it('ink 主题下 Element Plus 暗色依赖的 dark class 仍然存在', async () => {
      themeManager.setTheme('ink')
      expect(document.documentElement.getAttribute('data-theme')).toBe('ink')
      expect(document.documentElement.classList.contains('dark')).toBe(true)
      expect(document.documentElement.classList.contains('ink')).toBe(true)
    })

    it('applies data-theme and class to documentElement', async () => {
      localStorage.setItem('theme', 'dark')
      mockMatchMedia(false)
      themeManager.init()
      await flushMicrotasks()
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
      expect(document.documentElement.classList.contains('dark')).toBe(true)
      expect(document.documentElement.classList.contains('light')).toBe(false)
    })

    it('syncs body class', async () => {
      localStorage.setItem('theme', 'light')
      mockMatchMedia(false)
      themeManager.init()
      await flushMicrotasks()
      expect(document.body.classList.contains('light')).toBe(true)
    })

    it('notifies listeners via microtask', async () => {
      mockMatchMedia(false)
      const cb = vi.fn()
      const off = themeManager.onChange(cb)
      themeManager.init()
      await flushMicrotasks()
      expect(cb).toHaveBeenCalledWith(themeManager.theme)
      off()
    })

    it('swallows listener errors', async () => {
      mockMatchMedia(false)
      const bad = vi.fn(() => { throw new Error('boom') })
      const off = themeManager.onChange(bad)
      themeManager.init()
      await flushMicrotasks()
      expect(bad).toHaveBeenCalled()
      off()
    })
  })

  describe('setTheme', () => {
    it('updates theme and persists', () => {
      themeManager.setTheme('light')
      expect(themeManager.theme).toBe('light')
      expect(localStorage.getItem('theme')).toBe('light')
    })

    it('applies classes synchronously', () => {
      themeManager.setTheme('dark')
      expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
      expect(document.documentElement.classList.contains('dark')).toBe(true)
    })

    it('notifies listeners synchronously', () => {
      const cb = vi.fn()
      const off = themeManager.onChange(cb)
      themeManager.setTheme('light')
      expect(cb).toHaveBeenCalledWith('light')
      off()
    })
  })

  describe('toggleTheme', () => {
    it('toggles dark to light', () => {
      themeManager.setTheme('dark')
      themeManager.toggleTheme()
      expect(themeManager.theme).toBe('light')
    })

    it('toggles light to dark', () => {
      themeManager.setTheme('light')
      themeManager.toggleTheme()
      expect(themeManager.theme).toBe('dark')
    })
  })

  describe('theme mode（三态）', () => {
    it('未设置过时 mode 为 ink（个人端默认黑金），不再跟随系统', async () => {
      mockMatchMedia(true)
      themeManager.init()
      await flushMicrotasks()
      expect(themeManager.mode).toBe('ink')
      expect(themeManager.theme).toBe('ink')
    })

    it('显式选过暗色后 mode 固定，且不再跟随系统', async () => {
      themeManager.setTheme('dark')
      expect(themeManager.mode).toBe('dark')
      expect(localStorage.getItem('theme-mode')).toBe('dark')
      mockMatchMedia(true)
      expect(themeManager.theme).toBe('dark')
    })

    it('选回跟随系统会清掉旧的手动值', () => {
      themeManager.setTheme('light')
      mockMatchMedia(false)
      themeManager.setMode('system')
      expect(themeManager.mode).toBe('system')
      expect(themeManager.theme).toBe('dark')
      expect(localStorage.getItem('theme-mode')).toBe('system')
      expect(localStorage.getItem('theme')).toBeNull()
    })

    it('在跟随系统状态下 toggle 会落到显式模式而不是无反应', () => {
      mockMatchMedia(true)
      themeManager.setMode('system')
      themeManager.toggleTheme()
      expect(themeManager.mode).toBe('dark')
      expect(themeManager.theme).toBe('dark')
    })

    it('init 读到旧版 theme 键时降级为显式模式', async () => {
      localStorage.setItem('theme', 'light')
      mockMatchMedia(false)
      themeManager.init()
      await flushMicrotasks()
      expect(themeManager.mode).toBe('light')
      expect(themeManager.theme).toBe('light')
    })
  })

  describe('onChange', () => {
    it('returns an unsubscribe function that stops further callbacks', () => {
      const cb = vi.fn()
      const off = themeManager.onChange(cb)
      expect(typeof off).toBe('function')
      themeManager.setTheme('dark')
      expect(cb).toHaveBeenCalledTimes(1)
      off()
      themeManager.setTheme('light')
      expect(cb).toHaveBeenCalledTimes(1)
    })
  })
})
