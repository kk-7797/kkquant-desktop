import { describe, it, expect, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'
import { useDesktopStore } from './desktop'
import type { WindowState, UpdateInfo } from './desktop'

describe('useDesktopStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  describe('initial state', () => {
    it('should have default window state', () => {
      const store = useDesktopStore()
      expect(store.windowState).toEqual({
        x: 0, y: 0, width: 1440, height: 900, maximized: false
      })
    })

    it('should start disconnected from realtime', () => {
      const store = useDesktopStore()
      expect(store.realtimeStatus).toBe('disconnected')
      expect(store.realtimeConnected).toBe(false)
    })

    it('should start online', () => {
      const store = useDesktopStore()
      expect(store.offline).toBe(false)
    })

    it('should have empty update info', () => {
      const store = useDesktopStore()
      expect(store.updateInfo).toEqual({
        available: false, version: '', notes: ''
      })
    })

    it('should have null lastConnectedTime initially', () => {
      const store = useDesktopStore()
      expect(store.lastConnectedTime).toBeNull()
    })

    it('should have empty disconnectReason initially', () => {
      const store = useDesktopStore()
      expect(store.disconnectReason).toBe('')
    })
  })

  describe('setWindowState', () => {
    it('should update window state', () => {
      const store = useDesktopStore()
      const newState: WindowState = {
        x: 100, y: 200, width: 1920, height: 1080, maximized: true
      }
      store.setWindowState(newState)
      expect(store.windowState).toEqual(newState)
    })
  })

  describe('setRealtimeStatus', () => {
    it('should set status to connected and update lastConnectedTime', () => {
      const store = useDesktopStore()
      const before = Date.now()
      store.setRealtimeStatus('connected')
      const after = Date.now()

      expect(store.realtimeStatus).toBe('connected')
      expect(store.realtimeConnected).toBe(true)
      expect(store.disconnectReason).toBe('')
      expect(store.lastConnectedTime).not.toBeNull()
      const ts = store.lastConnectedTime!.getTime()
      expect(ts).toBeGreaterThanOrEqual(before)
      expect(ts).toBeLessThanOrEqual(after)
    })

    it('should set status to disconnected with default reason', () => {
      const store = useDesktopStore()
      store.setRealtimeStatus('connected')
      store.setRealtimeStatus('disconnected')

      expect(store.realtimeStatus).toBe('disconnected')
      expect(store.realtimeConnected).toBe(false)
      expect(store.disconnectReason).toBe('连接断开')
    })

    it('should set status to disconnected with custom reason', () => {
      const store = useDesktopStore()
      store.setRealtimeStatus('disconnected', '服务器主动关闭')

      expect(store.realtimeStatus).toBe('disconnected')
      expect(store.disconnectReason).toBe('服务器主动关闭')
    })

    it('should set status to connecting without changing disconnectReason', () => {
      const store = useDesktopStore()
      store.setRealtimeStatus('disconnected', '网络抖动')
      store.setRealtimeStatus('connecting')

      expect(store.realtimeStatus).toBe('connecting')
      expect(store.realtimeConnected).toBe(false)
      expect(store.disconnectReason).toBe('网络抖动')
    })
  })

  describe('enterOfflineMode / exitOfflineMode', () => {
    it('should set offline to true on enterOfflineMode', () => {
      const store = useDesktopStore()
      store.enterOfflineMode()
      expect(store.offline).toBe(true)
    })

    it('should set offline to false and update lastOnlineTime on exitOfflineMode', () => {
      const store = useDesktopStore()
      store.enterOfflineMode()
      expect(store.offline).toBe(true)

      const before = Date.now()
      store.exitOfflineMode()
      const after = Date.now()

      expect(store.offline).toBe(false)
      expect(store.lastOnlineTime).not.toBeNull()
      const ts = store.lastOnlineTime!.getTime()
      expect(ts).toBeGreaterThanOrEqual(before)
      expect(ts).toBeLessThanOrEqual(after)
    })
  })

  describe('setUpdateInfo', () => {
    it('should update update info', () => {
      const store = useDesktopStore()
      const info: UpdateInfo = {
        available: true,
        version: '1.2.0',
        notes: '修复若干问题',
        downloadProgress: 50
      }
      store.setUpdateInfo(info)
      expect(store.updateInfo).toEqual(info)
    })

    it('should update update info without downloadProgress', () => {
      const store = useDesktopStore()
      const info: UpdateInfo = {
        available: true,
        version: '1.2.0',
        notes: '新版本可用'
      }
      store.setUpdateInfo(info)
      expect(store.updateInfo.available).toBe(true)
      expect(store.updateInfo.version).toBe('1.2.0')
      expect(store.updateInfo.downloadProgress).toBeUndefined()
    })
  })
})