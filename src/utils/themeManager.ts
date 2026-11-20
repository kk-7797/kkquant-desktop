/**
 * 主题：四态（跟随系统 / 亮色 / 暗色 / 个人端「黑金」ink）
 *
 * 为什么不是两态：只有暗/亮时，用户手动点一次就永久写死了本地存储，
 * 系统切换深色时应用不跟随，也没地方退回"自动"。
 * 口径：未设置过 → 个人端默认 ink（与 docs/demo 原型同源）；手动选过 → 以手动为准；
 * 选"跟随系统"→ 清掉手动值并监听系统变化。
 * ink 同时挂 html.dark 与 html.ink：Element Plus 的暗色 css 认 html.dark，只挂 ink 会出现白底组件。
 */
export type Theme = 'light' | 'dark' | 'ink'
export type ThemeMode = Theme | 'system'

const MODE_KEY = 'theme-mode'
/** 旧版本只存 'theme'，保留读写以兼容已安装用户的偏好 */
const LEGACY_KEY = 'theme'

function isTheme(v: unknown): v is Theme {
  return v === 'light' || v === 'dark' || v === 'ink'
}

class ThemeManager {
  private currentTheme: Theme = 'dark'
  private currentMode: ThemeMode = 'system'
  private listeners: Set<(theme: Theme) => void> = new Set()
  private mql: MediaQueryList | null = null
  private mediaHandler: ((e: MediaQueryListEvent) => void) | null = null

  get theme(): Theme {
    return this.currentTheme
  }

  get mode(): ThemeMode {
    return this.currentMode
  }

  init(): void {
    const storedMode = localStorage.getItem(MODE_KEY)
    const legacy = localStorage.getItem(LEGACY_KEY)
    if (storedMode === 'system' || isTheme(storedMode)) {
      this.currentMode = storedMode
    } else if (isTheme(legacy)) {
      this.currentMode = legacy
    } else {
      // 个人端默认黑金：demo 原型就是这套配色，首次启动不该先给一屏白底
      this.currentMode = 'ink'
    }
    this.currentTheme = this.resolve(this.currentMode)
    this.applyTheme()
    this.watchSystem()
    // 延迟通知监听器, 确保 init 在同步设置后回调触发
    queueMicrotask(() => this.emit())
  }

  /** 兼容旧调用：显式设置主题等于退出"跟随系统" */
  setTheme(theme: Theme): void {
    this.setMode(theme)
  }

  setMode(mode: ThemeMode): void {
    this.currentMode = mode
    this.currentTheme = this.resolve(mode)
    localStorage.setItem(MODE_KEY, mode)
    if (mode === 'system') {
      localStorage.removeItem(LEGACY_KEY)
    } else {
      localStorage.setItem(LEGACY_KEY, mode)
    }
    this.applyTheme()
    this.watchSystem()
    this.emit()
  }

  toggleTheme(): void {
    // 跟随系统时按"当前实际效果"取反，落到显式模式，避免点了没反应
    this.setMode(this.currentTheme === 'light' ? 'dark' : 'light')
  }

  onChange(callback: (theme: Theme) => void): () => void {
    this.listeners.add(callback)
    return () => this.listeners.delete(callback)
  }

  private resolve(mode: ThemeMode): Theme {
    if (mode !== 'system') return mode
    return this.systemPrefersLight() ? 'light' : 'dark'
  }

  private systemPrefersLight(): boolean {
    return Boolean(window.matchMedia?.('(prefers-color-scheme: light)').matches)
  }

  /** 只在跟随系统时响应系统切换；显式模式不受影响 */
  private watchSystem(): void {
    if (!window.matchMedia || this.mql) return
    this.mql = window.matchMedia('(prefers-color-scheme: light)')
    this.mediaHandler = () => {
      if (this.currentMode !== 'system') return
      this.currentTheme = this.resolve('system')
      this.applyTheme()
      this.emit()
    }
    if (typeof this.mql.addEventListener === 'function') {
      this.mql.addEventListener('change', this.mediaHandler)
    } else {
      this.mql.addListener?.(this.mediaHandler)
    }
  }

  private applyTheme(): void {
    const html = document.documentElement
    html.setAttribute('data-theme', this.currentTheme)
    // Always strip all classes first to avoid the 'light dark' dual-class race condition
    html.classList.remove('light', 'dark', 'ink')
    if (this.currentTheme === 'light') {
      html.classList.add('light')
    } else {
      // dark 与 ink 都要挂：Element Plus 暗色变量只认 .dark
      html.classList.add('dark')
      if (this.currentTheme === 'ink') html.classList.add('ink')
    }
    if (document.body) {
      document.body.classList.remove('light', 'dark', 'ink')
      document.body.classList.add(this.currentTheme === 'light' ? 'light' : 'dark')
      if (this.currentTheme === 'ink') document.body.classList.add('ink')
    }
  }

  private emit(): void {
    this.listeners.forEach((fn) => {
      try {
        fn(this.currentTheme)
      } catch {
        /* listener error ignored */
      }
    })
  }
}

export const themeManager = new ThemeManager()
