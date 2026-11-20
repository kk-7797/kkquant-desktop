import { ref, onMounted, onUnmounted } from 'vue'
import { useDesktopStore } from '@/stores/desktop'

export function useOffline() {
  const desktopStore = useDesktopStore()
  const isOffline = ref(desktopStore.offline)
  const checkInterval = ref(5000)
  let timer: ReturnType<typeof setInterval> | null = null

  function enterOfflineMode() {
    if (!isOffline.value) {
      isOffline.value = true
      desktopStore.enterOfflineMode()
    }
  }

  function exitOfflineMode() {
    if (isOffline.value) {
      isOffline.value = false
      desktopStore.exitOfflineMode()
    }
  }

  function checkConnectivity() {
    if (navigator.onLine) {
      exitOfflineMode()
    } else {
      enterOfflineMode()
    }
  }

  function startMonitoring(intervalMs = 5000) {
    checkInterval.value = intervalMs
    checkConnectivity()
    timer = setInterval(checkConnectivity, intervalMs)
    window.addEventListener('online', exitOfflineMode)
    window.addEventListener('offline', enterOfflineMode)
  }

  function stopMonitoring() {
    if (timer) {
      clearInterval(timer)
      timer = null
    }
    window.removeEventListener('online', exitOfflineMode)
    window.removeEventListener('offline', enterOfflineMode)
  }

  onMounted(() => startMonitoring())
  onUnmounted(() => stopMonitoring())

  return {
    isOffline,
    enterOfflineMode,
    exitOfflineMode,
    startMonitoring,
    stopMonitoring
  }
}