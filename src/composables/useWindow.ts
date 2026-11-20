import { invoke, isTauri } from './useTauri'

export interface WindowState {
  x: number
  y: number
  width: number
  height: number
  maximized: boolean
}

export function useWindow() {
  async function saveWindowState(state: WindowState): Promise<void> {
    if (!isTauri()) return
    await invoke('save_window_state', { state })
  }

  async function getWindowState(): Promise<WindowState | null> {
    if (!isTauri()) return null
    return await invoke<WindowState | null>('get_window_state')
  }

  async function checkWindowVisible(): Promise<boolean> {
    if (!isTauri()) return true
    return await invoke<boolean>('check_window_visible')
  }

  async function createPreviewWindow(url: string, title: string): Promise<void> {
    if (!isTauri()) {
      window.open(url, '_blank')
      return
    }
    await invoke('create_preview_window', { url, title })
  }

  async function minimize(): Promise<void> {
    if (!isTauri()) return
    const { getCurrentWindow } = await import('@tauri-apps/api/window')
    await getCurrentWindow().minimize()
  }

  async function maximize(): Promise<void> {
    if (!isTauri()) return
    const { getCurrentWindow } = await import('@tauri-apps/api/window')
    await getCurrentWindow().toggleMaximize()
  }

  async function close(): Promise<void> {
    if (!isTauri()) return
    const { getCurrentWindow } = await import('@tauri-apps/api/window')
    await getCurrentWindow().close()
  }

  async function hideToTray(): Promise<void> {
    if (!isTauri()) return
    const { getCurrentWindow } = await import('@tauri-apps/api/window')
    await getCurrentWindow().hide()
  }

  async function createDetachedWindow(route: string, title: string): Promise<void> {
    if (!isTauri()) {
      window.open(route, '_blank')
      return
    }
    const { WebviewWindow } = await import('@tauri-apps/api/webviewWindow')
    const label = `detached-${Date.now()}`
    const win = await new WebviewWindow(label, {
      url: route,
      title,
      width: 1200,
      height: 800,
      center: true,
    })
    win.once('tauri://created', () => { /* focus */ })
  }

  return {
    saveWindowState,
    getWindowState,
    checkWindowVisible,
    createPreviewWindow,
    createDetachedWindow,
    minimize,
    maximize,
    close,
    hideToTray
  }
}