import { isTauri } from './useTauri'
import { SHORTCUT_MODULES, SHORTCUT_MAP } from '@/config/shortcuts'

export function useGlobalShortcut(
  onSwitchRoute: (route: string) => void
) {
  async function register() {
    if (!isTauri()) return

    try {
      const { register } = await import('@tauri-apps/plugin-global-shortcut')
      for (const mod of SHORTCUT_MODULES) {
        await register(mod.shortcut, () => onSwitchRoute(mod.route))
      }
    } catch (err) {
      console.warn('[GlobalShortcut] 注册失败', err)
    }
  }

  let webHandler: ((e: KeyboardEvent) => void) | null = null
  function registerWebFallback() {
    webHandler = (e: KeyboardEvent) => {
      if (e.altKey && e.key >= '1' && e.key <= '8') {
        const idx = parseInt(e.key) - 1
        const mod = SHORTCUT_MODULES[idx]
        if (mod) {
          e.preventDefault()
          onSwitchRoute(mod.route)
        }
      }
    }
    window.addEventListener('keydown', webHandler)
  }

  async function init() {
    if (isTauri()) {
      await register()
    } else {
      registerWebFallback()
    }
  }

  // 注销：移除 Web 端 keydown 监听并解除 Tauri 全局快捷键，避免内存泄漏/重复注册
  async function destroy() {
    if (webHandler) {
      window.removeEventListener('keydown', webHandler)
      webHandler = null
    }
    if (isTauri()) {
      try {
        const { unregisterAll } = await import('@tauri-apps/plugin-global-shortcut')
        await unregisterAll()
      } catch (err) {
        console.warn('[GlobalShortcut] 注销失败', err)
      }
    }
  }

  return { init, register, registerWebFallback, destroy, SHORTCUT_MAP }
}
