import { beforeEach, describe, expect, it, vi } from 'vitest'

const tauri = vi.hoisted(() => ({ invoke: vi.fn(), isTauri: { value: false } }))
vi.mock('./useTauri', () => ({
  invoke: tauri.invoke,
  isTauri: () => tauri.isTauri.value,
}))

import { useTray } from './useTray'

describe('useTray 非 Tauri 降级', () => {
  beforeEach(() => {
    tauri.invoke.mockReset()
    tauri.isTauri.value = false
  })

  it('托盘状态/托盘通知/状态广播非 Tauri 直接空操作，不调内核', async () => {
    const tray = useTray()
    await tray.updateTrayStatus(true)
    await tray.sendTrayNotification('t', 'b')
    await tray.emitTrayStatus(true, false, false, '1.0')
    expect(tauri.invoke).not.toHaveBeenCalled()
  })

  it('成交/报警提醒组装文案后走通知通道', async () => {
    const notifications: string[] = []
    vi.stubGlobal('Notification', class {
      static permission = 'granted'
      constructor(title: string, opts?: { body?: string }) { notifications.push(`${title}: ${opts?.body ?? ''}`) }
    })
    const tray = useTray()
    await tray.notifyTrade('600519.SH', '买入', 1520.5)
    await tray.notifyAlarm('波动过大')
    expect(notifications).toContain('成交提醒: 600519.SH 买入 @ 1520.5')
    expect(notifications).toContain('行情报警: 波动过大')
    vi.unstubAllGlobals()
  })
})

describe('useTray Tauri 转发', () => {
  beforeEach(() => {
    tauri.invoke.mockReset().mockResolvedValue(null)
    tauri.isTauri.value = true
  })

  it('托盘状态与状态广播透传参数到内核', async () => {
    const tray = useTray()
    await tray.updateTrayStatus(false)
    expect(tauri.invoke).toHaveBeenCalledWith('update_tray_status', { connected: false })

    await tray.emitTrayStatus(false, true, true, '2.0.0')
    expect(tauri.invoke).toHaveBeenCalledWith('emit_tray_status', {
      realtimeConnected: false, offline: true, updateAvailable: true, updateVersion: '2.0.0',
    })
  })
})
