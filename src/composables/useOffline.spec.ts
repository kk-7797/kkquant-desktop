import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { setActivePinia, createPinia } from 'pinia'
import { useOffline } from './useOffline'
import { useDesktopStore } from '@/stores/desktop'
import { useUserStore } from '@/stores/user'

function withNavigatorOnline(online: boolean, fn: () => void) {
  const original = navigator.onLine
  Object.defineProperty(navigator, 'onLine', {
    configurable: true,
    value: online
  })
  fn()
  Object.defineProperty(navigator, 'onLine', {
    configurable: true,
    value: original
  })
}

function mountUseOffline() {
  const wrapper = mount(defineComponent({
    setup() {
      const offline = useOffline()
      return () => h('div', { 'data-offline': offline.isOffline.value })
    }
  }))
  return wrapper
}

describe('useOffline', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.restoreAllMocks()
  })

  describe('initial state', () => {
    it('should reflect store offline state on mount', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        expect(wrapper.attributes('data-offline')).toBe('false')
      })
    })
  })

  describe('enterOfflineMode / exitOfflineMode', () => {
    it('should set isOffline to true on enterOfflineMode', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const { enterOfflineMode, isOffline } = useOffline()
        enterOfflineMode()
        expect(isOffline.value).toBe(true)
        wrapper.unmount()
      })
    })

    it('should not double-enter offline mode', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const store = useDesktopStore()
        const { enterOfflineMode, isOffline } = useOffline()
        enterOfflineMode()
        enterOfflineMode()
        expect(isOffline.value).toBe(true)
        expect(store.offline).toBe(true)
        wrapper.unmount()
      })
    })

    it('should set isOffline to false on exitOfflineMode', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const { enterOfflineMode, exitOfflineMode, isOffline } = useOffline()
        enterOfflineMode()
        exitOfflineMode()
        expect(isOffline.value).toBe(false)
        wrapper.unmount()
      })
    })

    it('should not double-exit offline mode', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const { exitOfflineMode, isOffline } = useOffline()
        exitOfflineMode()
        expect(isOffline.value).toBe(false)
        wrapper.unmount()
      })
    })
  })

  describe('checkConnectivity (via startMonitoring)', () => {
    it('should exit offline mode when navigator is online', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const store = useDesktopStore()
        store.enterOfflineMode()
        const { startMonitoring, isOffline } = useOffline()
        startMonitoring(5000)
        expect(isOffline.value).toBe(false)
        expect(store.offline).toBe(false)
        wrapper.unmount()
      })
    })

    it('在线模式：navigator 断网进入离线态', () => {
      withNavigatorOnline(false, () => {
        const wrapper = mountUseOffline()
        const user = useUserStore()
        user.sessionMode = 'ONLINE'
        const store = useDesktopStore()
        const { startMonitoring, isOffline } = useOffline()
        startMonitoring(5000)
        expect(isOffline.value).toBe(true)
        expect(store.offline).toBe(true)
        wrapper.unmount()
      })
    })

    it('单机模式不写离线态（本来就不连服务端，断网不算异常）', () => {
      withNavigatorOnline(false, () => {
        const wrapper = mountUseOffline()
        const store = useDesktopStore()
        store.enterOfflineMode()
        const { startMonitoring, isOffline } = useOffline()
        startMonitoring(5000)
        expect(isOffline.value).toBe(false)
        expect(store.offline).toBe(false)
        wrapper.unmount()
      })
    })

    it('在线模式下 navigator 说"有网"也不清掉网关不可达的离线态（交给真实请求判定）', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const user = useUserStore()
        user.sessionMode = 'ONLINE'
        const store = useDesktopStore()
        store.enterOfflineMode()
        const { startMonitoring, isOffline } = useOffline()
        startMonitoring(5000)
        expect(isOffline.value).toBe(true)
        expect(store.offline).toBe(true)
        wrapper.unmount()
      })
    })
  })

  describe('startMonitoring / stopMonitoring', () => {
    it('should set up interval and event listeners on startMonitoring', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const addSpy = vi.spyOn(window, 'addEventListener')
        const { startMonitoring } = useOffline()
        startMonitoring(3000)
        expect(addSpy).toHaveBeenCalledWith('online', expect.any(Function))
        expect(addSpy).toHaveBeenCalledWith('offline', expect.any(Function))
        wrapper.unmount()
      })
    })

    it('should clean up interval and event listeners on stopMonitoring', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const removeSpy = vi.spyOn(window, 'removeEventListener')
        const { startMonitoring, stopMonitoring } = useOffline()
        startMonitoring(3000)
        stopMonitoring()
        expect(removeSpy).toHaveBeenCalledWith('online', expect.any(Function))
        expect(removeSpy).toHaveBeenCalledWith('offline', expect.any(Function))
        wrapper.unmount()
      })
    })

    it('should periodically check connectivity', () => {
      withNavigatorOnline(true, () => {
        const wrapper = mountUseOffline()
        const user = useUserStore()
        user.sessionMode = 'ONLINE'
        const { startMonitoring, isOffline, exitOfflineMode } = useOffline()
        startMonitoring(5000)

        expect(isOffline.value).toBe(false)

        withNavigatorOnline(false, () => {
          vi.advanceTimersByTime(5000)
        })
        expect(isOffline.value).toBe(true)

        withNavigatorOnline(true, () => {
          // 在线模式网络恢复不会自动清除离线态（网关可能仍不可达）：
          // 由真实请求成功来清（api/base.ts 调 exitOfflineMode）
          exitOfflineMode()
          vi.advanceTimersByTime(5000)
        })
        expect(isOffline.value).toBe(false)

        wrapper.unmount()
      })
    })
  })

  describe('lifecycle', () => {
    it('should auto-start monitoring on mount and stop on unmount', () => {
      withNavigatorOnline(true, () => {
        const addSpy = vi.spyOn(window, 'addEventListener')
        const removeSpy = vi.spyOn(window, 'removeEventListener')
        const wrapper = mountUseOffline()
        expect(addSpy).toHaveBeenCalled()
        wrapper.unmount()
        expect(removeSpy).toHaveBeenCalled()
      })
    })
  })
})