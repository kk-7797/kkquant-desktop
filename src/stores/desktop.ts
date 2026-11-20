import { defineStore } from 'pinia'
import { ref, computed } from 'vue'

export interface WindowState {
  x: number
  y: number
  width: number
  height: number
  maximized: boolean
}

export type RealtimeStatus = 'connected' | 'disconnected' | 'connecting'

export interface UpdateInfo {
  available: boolean
  version: string
  notes: string
  downloadProgress?: number
}

export const useDesktopStore = defineStore('desktop', () => {
  const windowState = ref<WindowState>({
    x: 0, y: 0, width: 1440, height: 900, maximized: false
  })

  const realtimeStatus = ref<RealtimeStatus>('disconnected')
  const realtimeInstanceId = ref<string | null>(null)
  const lastConnectedTime = ref<Date | null>(null)
  const disconnectReason = ref<string>('')

  const offline = ref(false)
  const lastOnlineTime = ref<Date | null>(null)

  const updateInfo = ref<UpdateInfo>({
    available: false, version: '', notes: ''
  })

  const hasShownTrayHint = ref(false)

  const realtimeConnected = computed(() => realtimeStatus.value === 'connected')

  function setWindowState(state: WindowState) {
    windowState.value = state
  }

  function setRealtimeStatus(status: RealtimeStatus, reason?: string) {
    realtimeStatus.value = status
    if (status === 'connected') {
      lastConnectedTime.value = new Date()
      disconnectReason.value = ''
    } else if (status === 'disconnected') {
      disconnectReason.value = reason || '连接断开'
    }
  }

  function enterOfflineMode() {
    offline.value = true
  }

  function exitOfflineMode() {
    offline.value = false
    lastOnlineTime.value = new Date()
  }

  function setUpdateInfo(info: UpdateInfo) {
    updateInfo.value = info
  }

  function markTrayHintShown() {
    hasShownTrayHint.value = true
  }

  return {
    windowState,
    realtimeStatus,
    realtimeInstanceId,
    lastConnectedTime,
    disconnectReason,
    offline,
    lastOnlineTime,
    updateInfo,
    realtimeConnected,
    setWindowState,
    setRealtimeStatus,
    enterOfflineMode,
    exitOfflineMode,
    setUpdateInfo,
    hasShownTrayHint,
    markTrayHintShown
  }
})