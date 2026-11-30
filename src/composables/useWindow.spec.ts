import { beforeEach, describe, expect, it, vi } from 'vitest'

const tauri = vi.hoisted(() => ({ invoke: vi.fn(), isTauri: { value: false } }))
vi.mock('./useTauri', () => ({
  invoke: tauri.invoke,
  isTauri: () => tauri.isTauri.value,
}))

import { useWindow } from './useWindow'

describe('useWindow 非 Tauri 降级', () => {
  let openMock: ReturnType<typeof vi.fn>

  beforeEach(() => {
    tauri.invoke.mockReset()
    tauri.isTauri.value = false
    openMock = vi.fn()
    ;(window as unknown as { open: typeof openMock }).open = openMock
  })

  it('getWindowState 非 Tauri 返回 null', async () => {
    const win = useWindow()
    expect(await win.getWindowState()).toBeNull()
  })

  it('checkWindowVisible 非 Tauri 视为可见', async () => {
    const win = useWindow()
    expect(await win.checkWindowVisible()).toBe(true)
  })

  it('预览窗与 detached 窗非 Tauri 走 window.open', async () => {
    const win = useWindow()
    await win.createPreviewWindow('https://x', '预览')
    expect(openMock).toHaveBeenCalledWith('https://x', '_blank')
    await win.createDetachedWindow('/detached', '独立窗')
    expect(openMock).toHaveBeenCalledWith('/detached', '_blank')
  })

  it('最小化/最大化/关闭/隐藏到托盘非 Tauri 直接空操作', async () => {
    const win = useWindow()
    await expect(win.minimize()).resolves.toBeUndefined()
    await expect(win.maximize()).resolves.toBeUndefined()
    await expect(win.close()).resolves.toBeUndefined()
    await expect(win.hideToTray()).resolves.toBeUndefined()
    expect(tauri.invoke).not.toHaveBeenCalled()
  })
})
